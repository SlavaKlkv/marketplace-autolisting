"""Детерминированный оркестратор агентов: фиксированный план, allowlist инструментов и жёсткие лимиты."""

from collections.abc import Callable, Iterable
from typing import Any

from app.agents.contracts import AgentRunLimits, AgentRunReport, AgentToolSpec

ToolFn = Callable[..., Any]


class LimitExceeded(RuntimeError):
    """Превышен лимит шагов, вызовов модели или инструментов; `report` содержит частичный итог."""

    def __init__(self, limit_name: str, report: AgentRunReport) -> None:
        super().__init__(f"Превышен лимит {limit_name}")
        self.limit_name = limit_name
        self.report = report


class ToolNotAllowed(PermissionError):
    """Инструмент отсутствует в allowlist запуска или не зарегистрирован."""

    def __init__(self, tool: str) -> None:
        super().__init__(f"Инструмент '{tool}' не разрешён")
        self.tool = tool


class AgentOrchestrator:
    """Выполняет план шаг за шагом без решений модели о порядке; план проверяется до запуска."""

    def __init__(self, allowlist: Iterable[str]) -> None:
        self._allowlist = frozenset(allowlist)
        self._registry: dict[str, tuple[AgentToolSpec, ToolFn]] = {}

    def register(self, spec: AgentToolSpec, fn: ToolFn) -> None:
        """Регистрирует инструмент; запуск возможен только если имя есть и в allowlist."""
        self._registry[spec.name] = (spec, fn)

    def run(self, plan: list[dict[str, Any]], limits: AgentRunLimits | None = None) -> AgentRunReport:
        """Выполняет план `[{tool, args, save_as}]`.

        Нарушение allowlist обнаруживается до первого шага; превышение лимитов бросает
        `LimitExceeded`; исключение инструмента останавливает запуск и попадает в `errors`.
        """
        limits = limits or AgentRunLimits()
        for step in plan:
            tool = str(step.get("tool", ""))
            if tool not in self._allowlist or tool not in self._registry:
                raise ToolNotAllowed(tool)
        report = AgentRunReport()
        for position, step in enumerate(plan):
            spec, fn = self._registry[step["tool"]]
            self._reserve(report, spec, limits)
            try:
                args = self._resolve_args(step.get("args") or {}, report.results)
                value = fn(**args)
            except Exception as exc:  # noqa: BLE001 — любая ошибка инструмента останавливает запуск
                report.errors.append(
                    {"step": position, "tool": spec.name, "error": type(exc).__name__, "message": str(exc)}
                )
                report.trace.append({"step": position, "tool": spec.name, "ok": False})
                return report
            report.trace.append({"step": position, "tool": spec.name, "ok": True})
            report.results[step.get("save_as") or f"step_{position}"] = value
        report.completed = True
        return report

    @staticmethod
    def _reserve(report: AgentRunReport, spec: AgentToolSpec, limits: AgentRunLimits) -> None:
        """Резервирует шаг и вызов нужного типа; при превышении лимита — `LimitExceeded`."""
        if report.steps + 1 > limits.max_steps:
            raise LimitExceeded("max_steps", report)
        if spec.kind == "model":
            if report.model_calls + 1 > limits.max_model_calls:
                raise LimitExceeded("max_model_calls", report)
            report.model_calls += 1
        else:
            if report.tool_calls + 1 > limits.max_tool_calls:
                raise LimitExceeded("max_tool_calls", report)
            report.tool_calls += 1
        report.steps += 1

    @staticmethod
    def _resolve_args(args: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
        """Подставляет `{"$ref": имя}` значениями результатов предыдущих шагов."""
        resolved: dict[str, Any] = {}
        for name, value in args.items():
            if isinstance(value, dict) and set(value) == {"$ref"}:
                resolved[name] = results[value["$ref"]]
            else:
                resolved[name] = value
        return resolved
