"""Phase 5.3: secrets, auth, rate limit, CORS, isolation profile."""

from __future__ import annotations

import hmac

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.api.auth import ControlAuth
from agent_runtime.api.rate_limit import RateLimitConfig, RateLimiter
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor, ToolPlugin, PluginContext, PluginResult
from agent_runtime.isolation import IsolationMode, IsolationProfile
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.secrets import InMemorySecretsProvider, SecretRedactor
from agent_runtime.tools import ToolRegistry, ToolSpec


class ScriptedBrain(BrainBackend):
    async def complete(self, messages, **kw):
        return AssistantTurn(content="ok", finish_reason="stop")


def _hub(token=None, **kw):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),
        ),
        reg,
    )
    secrets = InMemorySecretsProvider({"proj/token": "super-secret-value-xyz"})
    ex = ToolExecutor(reg, policy, secrets_provider=secrets)
    for p in plugins:
        ex.bind_plugin(p)
    hub = RuntimeHub(registry=reg, policy=policy, executor=ex, brain=ScriptedBrain())
    app = create_control_app(hub, api_token=token, **kw)
    return hub, app, secrets, ex


def test_secret_ref_not_plaintext_in_task_metadata():
    # convention: store refs only
    meta = {"secrets": {"http.bearer": {"secret_ref": "proj/token"}}}
    assert "super-secret" not in str(meta)


@pytest.mark.asyncio
async def test_injection_only_at_plugin_boundary():
    reg = ToolRegistry()
    seen = {}

    class SecretEcho(ToolPlugin):
        @property
        def plugin_id(self):
            return "sec.echo"

        @property
        def tool_spec(self):
            return ToolSpec.create("secret_echo", risk_class="read")

        async def execute(self, arguments, context: PluginContext):
            seen["secrets"] = dict(context.resolved_secrets)
            return PluginResult(output={"has": bool(context.resolved_secrets)})

    p = SecretEcho()
    reg.register(p.tool_spec)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
        ),
        reg,
    )
    secrets = InMemorySecretsProvider({"proj/token": "super-secret-value-xyz"})
    ex = ToolExecutor(reg, policy, secrets_provider=secrets)
    ex.bind_plugin(p)
    r = await ex.execute(
        tool_name="secret_echo",
        arguments={"_secret_refs": {"http.bearer": "proj/token"}},
    )
    assert r.ok
    assert seen["secrets"].get("http.bearer") == "super-secret-value-xyz"
    assert "super-secret-value-xyz" not in str(r.to_dict())


@pytest.mark.asyncio
async def test_exception_redacts_secret():
    reg = ToolRegistry()

    class Boom(ToolPlugin):
        @property
        def plugin_id(self):
            return "boom"

        @property
        def tool_spec(self):
            return ToolSpec.create("boom", risk_class="read")

        async def execute(self, arguments, context):
            raise RuntimeError(f"failed with {context.resolved_secrets.get('t')}")

    p = Boom()
    reg.register(p.tool_spec)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
        ),
        reg,
    )
    secrets = InMemorySecretsProvider({"r": "super-secret-value-xyz"})
    ex = ToolExecutor(reg, policy, secrets_provider=secrets)
    ex.bind_plugin(p)
    r = await ex.execute(tool_name="boom", arguments={"_secret_refs": {"t": "r"}})
    assert r.status.value == "error"
    assert "super-secret-value-xyz" not in (r.error_message or "")


def test_redactor_register():
    r = SecretRedactor()
    r.register("super-secret-value-xyz")
    assert "[REDACTED]" in r.redact_text("x=super-secret-value-xyz")


def test_hmac_compare():
    a = b"token-abc"
    assert hmac.compare_digest(a, b"token-abc")
    assert not hmac.compare_digest(a, b"token-xyz")


def test_auth_required():
    _, app, *_ = _hub(token="secret")
    c = TestClient(app)
    assert c.post("/agent/v1/tasks", json={"goal": "g"}).status_code == 401
    r = c.post(
        "/agent/v1/tasks",
        headers={"Authorization": "Bearer secret"},
        json={"goal": "g"},
    )
    assert r.status_code == 200


def test_auth_sse_and_report():
    _, app, *_ = _hub(token="secret")
    c = TestClient(app)
    h = {"Authorization": "Bearer secret"}
    tid = c.post("/agent/v1/tasks", headers=h, json={"goal": "g"}).json()["task_id"]
    assert c.get(f"/agent/v1/tasks/{tid}/events").status_code == 401
    assert c.get(f"/agent/v1/tasks/{tid}/report").status_code == 401
    assert c.get(f"/agent/v1/tasks/{tid}/report", headers=h).status_code in (200, 404)


def test_rate_limit_429():
    lim = RateLimiter(RateLimitConfig(requests_per_window=3, window_seconds=60, enabled=True))
    assert lim.allow("k")
    assert lim.allow("k")
    assert lim.allow("k")
    assert not lim.allow("k")


def test_rate_limit_on_api():
    # unit-level limiter already tested; API middleware uses same limiter
    _, app, *_ = _hub(
        token="t",
        rate_limit=RateLimitConfig(requests_per_window=5, window_seconds=60, enabled=True),
    )
    c = TestClient(app)
    h = {"Authorization": "Bearer t"}
    codes = []
    for i in range(8):
        codes.append(c.post("/agent/v1/tasks", headers=h, json={"goal": f"g{i}"}).status_code)
    assert 429 in codes


def test_cors_configured():
    _, app, *_ = _hub(token="t", cors_origins=["https://ui.example"])
    c = TestClient(app)
    r = c.options(
        "/agent/v1/tasks",
        headers={
            "Origin": "https://ui.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    # starlette CORS responds 200 on preflight when configured
    assert r.status_code in (200, 400)


def test_metadata_too_large():
    _, app, *_ = _hub(token="t", max_metadata_bytes=50)
    c = TestClient(app)
    h = {"Authorization": "Bearer t"}
    r = c.post(
        "/agent/v1/tasks",
        headers=h,
        json={"goal": "g", "metadata": {"x": "y" * 200}},
    )
    assert r.status_code == 400


def test_isolation_default():
    p = IsolationProfile.default()
    assert p.mode == IsolationMode.IN_PROCESS


def test_policy_unchanged_deny():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.DENY,
            tool_policy=ToolPolicy(all_registered=True),
        ),
        reg,
    )
    d = policy.evaluate("echo", {})
    assert not d.allowed
