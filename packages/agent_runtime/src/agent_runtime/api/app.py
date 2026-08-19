"""Runtime Control API — /agent/v1 (Phase 4.13).

Control plane only. Does not bypass PolicyEngine or execute tools directly.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
import asyncio
import json as _json
import time as _time

from agent_runtime.api.auth import ControlAuth
from agent_runtime.api.rate_limit import RateLimitConfig, RateLimiter
from fastapi.middleware.cors import CORSMiddleware
from agent_runtime.api.runtime_hub import RuntimeHub
from agent_runtime.api.schemas import ApprovalDecision, TaskCreateRequest, TaskResponse
from agent_runtime.tasks.model import TaskBudgets


def _task_to_response(task, loop_state: Optional[str] = None) -> TaskResponse:
    return TaskResponse(
        task_id=task.id,
        status=task.status.value if hasattr(task.status, "value") else str(task.status),
        goal=task.goal,
        session_id=task.session_id,
        iteration_count=task.iteration_count,
        tool_call_count=task.tool_call_count,
        cancel_requested=task.cancel_requested,
        checkpoint_ref=task.checkpoint_ref,
        policy_profile=task.policy_profile,
        scope=dict(task.scope or {}),
        metadata=dict(task.metadata or {}),
        loop_state=loop_state,
    )


def create_control_app(
    hub: RuntimeHub,
    platform_store=None,
    rbac_engine=None,
    api_key_store=None,
    principal_map=None,
    *,
    api_token: Optional[str] = None,
    cors_origins: Optional[list[str]] = None,
    rate_limit: Optional[RateLimitConfig] = None,
    max_metadata_bytes: int = 16_384,
    require_auth_non_loopback: bool = True,
) -> FastAPI:
    def _resolve_api_key(raw: str):
        if api_key_store is None:
            return None
        rec = api_key_store.find_by_raw(raw)
        if rec is None:
            return None
        svc = api_key_store.get_service(rec.service_identity_id)
        # attach principal for request.state
        class _K:
            pass
        k = _K()
        k.id = rec.id
        k.permissions = list(rec.permissions)
        k.project_id = rec.project_id
        k.principal_id = svc.principal_id if svc else None
        k.service = svc
        return k

    auth = ControlAuth(
        api_token,
        require_auth_non_loopback=require_auth_non_loopback,
        principal_map=principal_map,
        api_key_resolver=_resolve_api_key if api_key_store else None,
    )
    limiter = RateLimiter(rate_limit or RateLimitConfig(enabled=True))
    app = FastAPI(
        title="UAB Agent Runtime Control API",
        version="0.1.0",
        description="Control plane for autonomous runtime. Cannot bypass PolicyEngine.",
    )
    origins = list(cors_origins) if cors_origins is not None else []
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
        )

    @app.middleware("http")
    async def _rate_limit_mw(request, call_next):
        # SSE gets a softer key namespace but still limited
        client = request.client.host if request.client else "unknown"
        key = f"{client}:{request.url.path}"
        if not limiter.allow(key):
            return JSONResponse(
                status_code=429,
                content={"error": {"code": "rate_limited", "message": "Too many requests"}},
            )
        return await call_next(request)

    dep = auth.dependency()

    def _require(request, permission: str, *, org_id=None, project_id=None):
        if rbac_engine is None:
            return
        from fastapi import Request as _R
        pid = getattr(request.state, "principal_id", None)
        if not pid:
            raise HTTPException(401, detail={"code": "authentication_failed", "message": "No principal"})
        # API key extra restriction
        key_perms = getattr(request.state, "api_key_permissions", None)
        if key_perms is not None and permission not in key_perms:
            raise HTTPException(403, detail={"code": "authorization_denied", "message": "API key lacks permission"})
        key_proj = getattr(request.state, "api_key_project_id", None)
        if key_proj and project_id and key_proj != project_id:
            raise HTTPException(403, detail={"code": "authorization_denied", "message": "API key project scope"})
        decision = rbac_engine.authorize(
            principal_id=pid, permission=permission, org_id=org_id, project_id=project_id
        )
        if not decision.allowed:
            # not_found for cross-project to reduce IDOR leakage when project missing
            code = 404 if decision.reason in ("project_not_found", "org_mismatch") else 403
            raise HTTPException(
                code,
                detail={"code": "authorization_denied" if code == 403 else "not_found", "message": decision.reason},
            )

    @app.get("/agent/v1/health")
    async def health():
        return {"status": "ok", "service": "agent-runtime-control"}

    @app.post("/agent/v1/tasks", dependencies=[Depends(dep)])
    async def create_task(body: TaskCreateRequest):
        import json as _json
        meta_size = len(_json.dumps(body.metadata or {}))
        if meta_size > max_metadata_bytes:
            raise HTTPException(
                400,
                detail={"code": "invalid_request", "message": "metadata too large"},
            )
        if not (body.goal or "").strip():
            raise HTTPException(
                400,
                detail={"code": "invalid_request", "message": "goal required"},
            )
        if len(body.goal) > 20_000:
            raise HTTPException(
                400,
                detail={"code": "invalid_request", "message": "goal too large"},
            )
        budgets = TaskBudgets(
            max_iterations=body.budgets.max_iterations,
            max_tool_calls=body.budgets.max_tool_calls,
            max_wall_time_s=body.budgets.max_wall_time_s,
        )
        task = hub.create_task(
            goal=body.goal,
            scope=body.scope,
            policy_profile=body.policy_profile,
            model=body.model,
            session_id=body.session_id,
            budgets=budgets,
            metadata=body.metadata,
        )
        return _task_to_response(task)

    @app.get("/agent/v1/tasks", dependencies=[Depends(dep)])
    async def list_tasks():
        tasks = hub.list_tasks()
        return [_task_to_response(t, hub.states.get(t.id, None) and hub.states[t.id].loop_state) for t in tasks]

    @app.get("/agent/v1/tasks/{task_id}", dependencies=[Depends(dep)])
    async def get_task(task_id: str):
        task = hub.get_task(task_id)
        if not task:
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        st = hub.states.get(task_id)
        return _task_to_response(task, st.loop_state if st else None)

    @app.post("/agent/v1/tasks/{task_id}/start", dependencies=[Depends(dep)])
    async def start_task(task_id: str, request: Request):
        task = hub.get_task(task_id)
        if not task:
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        if getattr(task, "project_id", None):
            _require(request, "task:start", org_id=getattr(task, "org_id", None), project_id=task.project_id)
        try:
            task = await hub.start_task(task_id)
        except ValueError as e:
            raise HTTPException(409, detail={"code": "invalid_state", "message": str(e)})
        st = hub.states.get(task_id)
        return _task_to_response(task, st.loop_state if st else None)

    @app.post("/agent/v1/tasks/{task_id}/pause", dependencies=[Depends(dep)])
    async def pause_task(task_id: str):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        task = hub.pause_task(task_id)
        return _task_to_response(task, "PAUSED")

    @app.post("/agent/v1/tasks/{task_id}/resume", dependencies=[Depends(dep)])
    async def resume_task(task_id: str):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        try:
            task = await hub.resume_task(task_id)
        except ValueError as e:
            raise HTTPException(409, detail={"code": str(e), "message": str(e)})
        st = hub.states.get(task_id)
        return _task_to_response(task, st.loop_state if st else None)

    @app.post("/agent/v1/tasks/{task_id}/cancel", dependencies=[Depends(dep)])
    async def cancel_task(task_id: str):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        task = hub.cancel_task(task_id)
        return _task_to_response(task, "CANCELLED")

    @app.get("/agent/v1/tasks/{task_id}/approvals", dependencies=[Depends(dep)])
    async def list_approvals(task_id: str):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        return hub.list_approvals(task_id)

    @app.post("/agent/v1/tasks/{task_id}/approvals/{approval_id}", dependencies=[Depends(dep)])
    async def resolve_approval(task_id: str, approval_id: str, body: ApprovalDecision):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        ok = hub.resolve_approval(task_id, approval_id, body.decision)
        if not ok:
            raise HTTPException(
                404, detail={"code": "approval_not_found", "message": "approval not found"}
            )
        return {"ok": True, "approval_id": approval_id, "decision": body.decision}

    @app.get("/agent/v1/tasks/{task_id}/report", dependencies=[Depends(dep)])
    async def get_report(task_id: str, format: str = Query(default="json")):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        content = hub.get_report(task_id, fmt=format)
        if content is None:
            raise HTTPException(404, detail={"code": "not_found", "message": "report not available"})
        if format == "markdown":
            return PlainTextResponse(content, media_type="text/markdown")
        return JSONResponse(content=json_loads_safe(content))


    @app.get("/agent/v1/tasks/{task_id}/events", dependencies=[Depends(dep)])
    async def stream_events(
        task_id: str,
        after: int = Query(default=0),
        last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    ):
        if not hub.get_task(task_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "task not found"})
        audit = getattr(hub, "audit_store", None)
        if audit is None:
            from agent_runtime.audit.store import InMemoryAuditStore
            audit = InMemoryAuditStore()

        if after < 0:
            raise HTTPException(400, detail={"code": "invalid_request", "message": "invalid cursor"})
        cursor = after
        if last_event_id:
            try:
                cursor = max(cursor, int(last_event_id))
            except ValueError:
                pass

        async def gen():
            nonlocal cursor
            idle = 0
            while True:
                events = audit.list(task_id, after_sequence=cursor, limit=100)
                for ev in events:
                    cursor = ev.sequence
                    payload = _json.dumps(ev.to_dict(), ensure_ascii=False)
                    yield f"id: {ev.sequence}\nevent: {ev.type}\ndata: {payload}\n\n"
                    if ev.type in ("task_completed", "task_failed", "task_cancelled", "task_timed_out"):
                        term = _json.dumps({"sequence": ev.sequence})
                        yield f"event: terminal\ndata: {term}\n\n"
                        return
                idle += 1
                yield f": keepalive {int(_time.time())}\n\n"
                task = hub.get_task(task_id)
                if task is not None and task.status.value in (
                    "succeeded", "failed", "cancelled", "timed_out"
                ):
                    more = audit.list(task_id, after_sequence=cursor, limit=100)
                    for ev in more:
                        cursor = ev.sequence
                        payload = _json.dumps(ev.to_dict(), ensure_ascii=False)
                        yield f"id: {ev.sequence}\nevent: {ev.type}\ndata: {payload}\n\n"
                    term = _json.dumps({"status": task.status.value})
                    yield f"event: terminal\ndata: {term}\n\n"
                    return
                await asyncio.sleep(0.5)
                if idle > 600:
                    return

        return StreamingResponse(gen(), media_type="text/event-stream")


    # --- Phase 7.1 platform (no RBAC yet) ---
    @app.post("/agent/v1/orgs", dependencies=[Depends(dep)])
    async def create_org(body: dict):
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        from agent_runtime.platform.models import Organization
        name = (body.get("name") or "").strip()
        if not name:
            raise HTTPException(400, detail={"code": "invalid_request", "message": "name required"})
        org = platform_store.create_org(Organization(name=name))
        return org.to_dict()

    @app.get("/agent/v1/orgs", dependencies=[Depends(dep)])
    async def list_orgs():
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        return [o.to_dict() for o in platform_store.list_orgs()]

    @app.get("/agent/v1/orgs/{org_id}", dependencies=[Depends(dep)])
    async def get_org(org_id: str):
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        org = platform_store.get_org(org_id)
        if not org:
            raise HTTPException(404, detail={"code": "not_found", "message": "org not found"})
        return org.to_dict()

    @app.post("/agent/v1/orgs/{org_id}/projects", dependencies=[Depends(dep)])
    async def create_project(org_id: str, body: dict, request: Request):
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        if not platform_store.get_org(org_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "org not found"})
        _require(request, "project:create", org_id=org_id)
        from agent_runtime.platform.models import Project
        name = (body.get("name") or "").strip()
        if not name:
            raise HTTPException(400, detail={"code": "invalid_request", "message": "name required"})
        proj = platform_store.create_project(Project(org_id=org_id, name=name))
        return proj.to_dict()

    @app.get("/agent/v1/orgs/{org_id}/projects", dependencies=[Depends(dep)])
    async def list_projects(org_id: str):
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        if not platform_store.get_org(org_id):
            raise HTTPException(404, detail={"code": "not_found", "message": "org not found"})
        return [p.to_dict() for p in platform_store.list_projects(org_id)]

    @app.get("/agent/v1/projects/{project_id}", dependencies=[Depends(dep)])
    async def get_project(project_id: str, request: Request, org_id: str | None = Query(default=None)):
        if platform_store is None:
            raise HTTPException(501, detail={"code": "not_implemented", "message": "platform store not configured"})
        proj = platform_store.get_project(project_id, org_id=org_id)
        if not proj:
            raise HTTPException(404, detail={"code": "not_found", "message": "project not found"})
        _require(request, "project:read", org_id=proj.org_id, project_id=project_id)
        return proj.to_dict()


    return app


def json_loads_safe(text: str) -> Any:
    import json

    return json.loads(text)
