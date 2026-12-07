"""Тесты детерминированного оркестратора."""

from typing import Any

import pytest

from app.agents.contracts import AgentRunLimits, AgentToolSpec
from app.agents.orchestrator import AgentOrchestrator, LimitExceeded, ToolNotAllowed


def _orchestrator(allow: list[str] | None = None) -> tuple[AgentOrchestrator, list[str]]:
    calls: list[str] = []
    orchestrator = AgentOrchestrator(allow if allow is not None else ["extract", "llm", "boom"])

    def extract(**kwargs: Any) -> dict[str, Any]:
        calls.append("extract")
        return {"rows": kwargs.get("n", 1)}

    def llm(*, rows: Any = None) -> str:
        calls.append("llm")
        return f"summary:{rows}"

    def boom() -> None:
        calls.append("boom")
        raise RuntimeError("fail")

    orchestrator.register(AgentToolSpec(name="extract"), extract)
    orchestrator.register(AgentToolSpec(name="llm", kind="model"), llm)
    orchestrator.register(AgentToolSpec(name="boom"), boom)
    orchestrator.register(AgentToolSpec(name="secret"), lambda: calls.append("secret"))
    return orchestrator, calls


def test_runs_plan_in_order_with_refs() -> None:
    orchestrator, calls = _orchestrator()
    report = orchestrator.run(
        [
            {"tool": "extract", "args": {"n": 3}, "save_as": "data"},
            {"tool": "llm", "args": {"rows": {"$ref": "data"}}},
            {"tool": "extract"},
        ]
    )
    assert calls == ["extract", "llm", "extract"]
    assert report.completed and report.steps == 3 and report.tool_calls == 2 and report.model_calls == 1
    assert report.results["data"] == {"rows": 3}
    assert report.results["step_1"] == "summary:{'rows': 3}"
    assert [t["ok"] for t in report.trace] == [True, True, True]


def test_allowlist_violation_detected_before_execution() -> None:
    orchestrator, calls = _orchestrator(["extract"])
    with pytest.raises(ToolNotAllowed) as info:
        orchestrator.run([{"tool": "extract"}, {"tool": "secret"}])
    assert info.value.tool == "secret" and calls == []


def test_registered_but_not_allowlisted_and_unregistered() -> None:
    orchestrator, _ = _orchestrator(["extract", "ghost"])
    with pytest.raises(ToolNotAllowed):
        orchestrator.run([{"tool": "secret"}])
    with pytest.raises(ToolNotAllowed):
        orchestrator.run([{"tool": "ghost"}])
    with pytest.raises(ToolNotAllowed):
        orchestrator.run([{}])


@pytest.mark.parametrize(
    ("plan", "limits", "name", "executed"),
    [
        ([{"tool": "extract"}] * 3, AgentRunLimits(max_steps=2), "max_steps", 2),
        ([{"tool": "extract"}] * 3, AgentRunLimits(max_tool_calls=1), "max_tool_calls", 1),
        ([{"tool": "llm"}] * 2, AgentRunLimits(max_model_calls=1), "max_model_calls", 1),
        ([{"tool": "llm"}], AgentRunLimits(max_model_calls=0), "max_model_calls", 0),
    ],
)
def test_limits_raise_with_partial_report(
    plan: list[dict[str, Any]], limits: AgentRunLimits, name: str, executed: int
) -> None:
    orchestrator, calls = _orchestrator()
    with pytest.raises(LimitExceeded) as info:
        orchestrator.run(plan, limits)
    assert info.value.limit_name == name
    assert info.value.report.steps == executed and len(calls) == executed
    assert not info.value.report.completed


def test_limits_at_boundary_pass() -> None:
    orchestrator, _ = _orchestrator()
    report = orchestrator.run(
        [{"tool": "extract"}, {"tool": "llm"}], AgentRunLimits(max_steps=2, max_model_calls=1, max_tool_calls=1)
    )
    assert report.completed


def test_tool_error_stops_run_and_is_reported() -> None:
    orchestrator, calls = _orchestrator()
    report = orchestrator.run([{"tool": "extract"}, {"tool": "boom"}, {"tool": "extract"}])
    assert not report.completed and calls == ["extract", "boom"]
    assert report.errors[0]["tool"] == "boom" and report.errors[0]["error"] == "RuntimeError"
    assert report.trace[-1] == {"step": 1, "tool": "boom", "ok": False}


def test_missing_ref_is_reported_as_error() -> None:
    orchestrator, _ = _orchestrator()
    report = orchestrator.run([{"tool": "llm", "args": {"rows": {"$ref": "nope"}}}])
    assert report.errors[0]["error"] == "KeyError" and not report.completed
