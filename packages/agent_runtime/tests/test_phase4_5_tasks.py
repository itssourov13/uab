"""Phase 4.5: task state machine and store."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from agent_runtime.tasks import (
    InMemoryTaskStore,
    SqliteTaskStore,
    Task,
    TaskBudgets,
    TaskStatus,
    TaskTransitionError,
)


@pytest.fixture
def mem() -> InMemoryTaskStore:
    return InMemoryTaskStore()


@pytest.fixture
def db(tmp_path: Path) -> SqliteTaskStore:
    return SqliteTaskStore(tmp_path / "tasks.db")


def test_create_and_get(mem):
    t = Task(goal="do thing", session_id="s1")
    mem.create(t)
    got = mem.get(t.id)
    assert got is not None
    assert got.goal == "do thing"
    assert got.status == TaskStatus.CREATED
    assert got.session_id == "s1"


def test_duplicate_create(mem):
    t = Task(goal="x", id="task_fixed")
    mem.create(t)
    with pytest.raises(ValueError):
        mem.create(Task(goal="y", id="task_fixed"))


def test_valid_transitions(mem):
    t = mem.create(Task(goal="g"))
    mem.transition(t.id, TaskStatus.RUNNING)
    assert mem.get(t.id).status == TaskStatus.RUNNING
    mem.transition(t.id, TaskStatus.PAUSED)
    mem.transition(t.id, TaskStatus.RUNNING)
    mem.transition(t.id, TaskStatus.SUCCEEDED)
    assert mem.get(t.id).status == TaskStatus.SUCCEEDED


def test_invalid_transition(mem):
    t = mem.create(Task(goal="g"))
    with pytest.raises(TaskTransitionError):
        mem.transition(t.id, TaskStatus.SUCCEEDED)


def test_cancel_from_created(mem):
    t = mem.create(Task(goal="g"))
    mem.request_cancel(t.id)
    got = mem.get(t.id)
    assert got.status == TaskStatus.CANCELLED
    assert got.cancel_requested is True


def test_fail_and_timeout(mem):
    t = mem.create(Task(goal="g"))
    mem.transition(t.id, TaskStatus.RUNNING)
    mem.transition(t.id, TaskStatus.FAILED, error_code="x", error_message="boom")
    got = mem.get(t.id)
    assert got.status == TaskStatus.FAILED
    assert got.error_code == "x"

    t2 = mem.create(Task(goal="g2"))
    mem.transition(t2.id, TaskStatus.RUNNING)
    mem.transition(t2.id, TaskStatus.TIMED_OUT)
    assert mem.get(t2.id).status == TaskStatus.TIMED_OUT


def test_isolation_by_task_id(mem):
    a = mem.create(Task(goal="a", session_id="s1"))
    b = mem.create(Task(goal="b", session_id="s1"))
    mem.transition(a.id, TaskStatus.RUNNING)
    assert mem.get(b.id).status == TaskStatus.CREATED


def test_isolation_by_session_list(mem):
    mem.create(Task(goal="a", session_id="sA"))
    mem.create(Task(goal="b", session_id="sB"))
    only_a = mem.list(session_id="sA")
    assert len(only_a) == 1
    assert only_a[0].session_id == "sA"


def test_budgets_and_checkpoint_fields(mem):
    t = Task(
        goal="g",
        budgets=TaskBudgets(max_iterations=5, max_wall_time_s=60.0, max_tool_calls=10),
        checkpoint_ref="ckpt://future",
        report_ref=None,
        scope={"hosts": ["127.0.0.1"]},
        policy_profile="default",
    )
    mem.create(t)
    got = mem.get(t.id)
    assert got.budgets.max_iterations == 5
    assert got.checkpoint_ref == "ckpt://future"
    assert got.scope["hosts"] == ["127.0.0.1"]


def test_sqlite_persistence(tmp_path):
    path = tmp_path / "t.db"
    store = SqliteTaskStore(path)
    t = store.create(Task(goal="persist-me", session_id="s1"))
    store.transition(t.id, TaskStatus.RUNNING)

    store2 = SqliteTaskStore(path)
    got = store2.get(t.id)
    assert got is not None
    assert got.goal == "persist-me"
    assert got.status == TaskStatus.RUNNING


def test_sqlite_invalid_transition(db):
    t = db.create(Task(goal="g"))
    with pytest.raises(TaskTransitionError):
        db.transition(t.id, TaskStatus.FAILED)


def test_delete(mem):
    t = mem.create(Task(goal="g"))
    assert mem.delete(t.id) is True
    assert mem.get(t.id) is None


def test_concurrent_updates(mem):
    t = mem.create(Task(goal="g"))
    mem.transition(t.id, TaskStatus.RUNNING)
    errors: list[Exception] = []

    def bump():
        try:
            for _ in range(20):
                cur = mem.get(t.id)
                assert cur is not None
                cur.iteration_count += 1
                mem.update(cur)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=bump) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors
    final = mem.get(t.id)
    assert final is not None
    # RMW is not fully atomic across threads without external coordination;
    # store lock serializes each update, but lost updates possible on RMW.
    assert final.iteration_count >= 1
    assert final.iteration_count <= 80


def test_list_by_status(mem):
    a = mem.create(Task(goal="a"))
    mem.transition(a.id, TaskStatus.RUNNING)
    mem.create(Task(goal="b"))
    running = mem.list(status=TaskStatus.RUNNING)
    assert len(running) == 1
    assert running[0].goal == "a"
