"""Связи комплектов с компонентами и проверка графа комплектов."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.domain.normalization import parse_decimal_amount
from app.schemas.enums import ComponentRelationType


class BundleGraphError(ValueError):
    """Граф комплектов содержит самоссылку или цикл."""

    def __init__(self, message: str, path: list[str]) -> None:
        super().__init__(message)
        self.path = path


@dataclass(slots=True)
class ComponentLinkResult:
    """Результат построения связей: валидные связи и проблемные элементы."""

    links: list[dict[str, Any]] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)


def build_component_links(parent_key: str, components: Iterable[dict[str, Any]]) -> ComponentLinkResult:
    """Строит связи комплект→компонент; некорректные элементы попадают в `issues`, а не пропадают."""
    result = ComponentLinkResult()
    seen: set[tuple[str, str]] = set()
    for item in components:
        child = item.get("component_key")
        if not child:
            result.issues.append({"type": "MISSING_COMPONENT_KEY", "item": item})
            continue
        relation = _parse_relation(item.get("relation_type"))
        if relation is None:
            result.issues.append({"type": "UNKNOWN_RELATION_TYPE", "item": item})
            continue
        quantity = _parse_quantity(item.get("quantity"))
        if quantity is None:
            result.issues.append({"type": "INVALID_QUANTITY", "item": item})
            continue
        identity = (child, relation.value)
        if identity in seen:
            result.issues.append({"type": "DUPLICATE_LINK", "item": item})
            continue
        seen.add(identity)
        result.links.append(
            {
                "parent": parent_key,
                "component": child,
                "relation_type": relation.value,
                "quantity": quantity,
            }
        )
    return result


def _parse_relation(raw: Any) -> ComponentRelationType | None:
    """Разбирает тип связи; пустое значение трактуется как INCLUDED_COMPONENT."""
    if raw in (None, ""):
        return ComponentRelationType.INCLUDED_COMPONENT
    try:
        return ComponentRelationType(str(raw).strip().upper())
    except ValueError:
        return None


def _parse_quantity(raw: Any) -> Decimal | None:
    """Количество по умолчанию 1; нулевое и невалидное отвергаются."""
    if raw in (None, ""):
        return Decimal(1)
    amount = parse_decimal_amount(raw)
    return amount if amount is not None and amount > 0 else None


def validate_bundle_graph(links: Iterable[dict[str, Any]]) -> list[str]:
    """Проверяет граф на самоссылки и циклы; возвращает топологический порядок (родители раньше)."""
    graph: dict[str, list[str]] = {}
    for link in links:
        parent, child = link["parent"], link["component"]
        if parent == child:
            raise BundleGraphError(f"Самоссылка в комплекте: {parent}", [parent, parent])
        graph.setdefault(parent, []).append(child)
        graph.setdefault(child, [])
    order: list[str] = []
    state: dict[str, int] = {}  # 1 — в обработке, 2 — завершён
    for root in graph:
        if state.get(root) == 2:
            continue
        stack: list[tuple[str, int]] = [(root, 0)]
        path: list[str] = []
        while stack:
            node, idx = stack.pop()
            if idx == 0:
                state[node] = 1
                path.append(node)
            children = graph[node]
            if idx < len(children):
                stack.append((node, idx + 1))
                child = children[idx]
                if state.get(child) == 1:
                    cycle = path[path.index(child) :] + [child]
                    raise BundleGraphError("Цикл в графе комплектов: " + " -> ".join(cycle), cycle)
                if state.get(child) != 2:
                    stack.append((child, 0))
            else:
                state[node] = 2
                path.pop()
                order.append(node)
    order.reverse()
    return order
