"""Разрешение связей между блоками, в том числе между документами, без молчаливых схлопываний."""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.schemas.enums import BlockRelationType

# Явные подсказки связей в блоке: поле → тип связи; одиночные связи не могут иметь двух целей
_SINGLE_HINTS: dict[str, BlockRelationType] = {
    "parent_id": BlockRelationType.BELONGS_TO,
    "continues": BlockRelationType.CONTINUES,
    "caption_for": BlockRelationType.CAPTION_OF,
}
_CAPTIONABLE = frozenset({"image", "table", "figure"})


@dataclass(slots=True)
class RelationResolution:
    """Результат: подтверждённые связи и список конфликтов (конфликтные связи не выдаются)."""

    relations: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)


def _as_targets(value: Any) -> list[str]:
    """Приводит подсказку к списку уникальных непустых идентификаторов с сохранением порядка."""
    if value in (None, "", []):
        return []
    raw = value if isinstance(value, list | tuple | set) else [value]
    return list(dict.fromkeys(str(item) for item in raw if str(item)))


def resolve_relations(blocks: list[dict[str, Any]]) -> RelationResolution:
    """Строит связи по явным подсказкам и соседству подписей.

    Если у блока две разные цели для одиночной связи или подпись соседствует с двумя
    кандидатами — выдаётся конфликт, а связь не создаётся.
    """
    result = RelationResolution()
    index = {str(b["id"]): b for b in blocks}
    for block in blocks:
        source = str(block["id"])
        for hint, relation in _SINGLE_HINTS.items():
            targets = _as_targets(block.get(hint))
            if len(targets) > 1:
                result.conflicts.append(
                    {"type": "AMBIGUOUS_RELATION", "relation": relation.value, "source": source, "targets": targets}
                )
            elif targets:
                _emit(result, index, source, targets[0], relation)
        for target in _as_targets(block.get("refs")):
            _emit(result, index, source, target, BlockRelationType.REFERENCES)
    _resolve_caption_neighbours(result, blocks)
    return result


def _emit(
    result: RelationResolution,
    index: dict[str, dict[str, Any]],
    source: str,
    target: str,
    relation: BlockRelationType,
) -> None:
    """Добавляет связь, если цель существует, иначе фиксирует висячую ссылку."""
    if target == source:
        result.conflicts.append({"type": "SELF_RELATION", "relation": relation.value, "source": source})
    elif target not in index:
        result.conflicts.append(
            {"type": "DANGLING_REF", "relation": relation.value, "source": source, "target": target}
        )
    else:
        result.relations.append(
            {"source": source, "target": target, "relation_type": relation.value, "basis": "EXPLICIT"}
        )


def _resolve_caption_neighbours(result: RelationResolution, blocks: list[dict[str, Any]]) -> None:
    """Эвристика подписи: caption без явной связи привязывается к соседнему image/table на той же странице."""
    explicit = {r["source"] for r in result.relations if r["relation_type"] == BlockRelationType.CAPTION_OF}
    blocked = {c["source"] for c in result.conflicts if c.get("relation") == BlockRelationType.CAPTION_OF}
    for pos, block in enumerate(blocks):
        source = str(block["id"])
        if block.get("block_type") != "caption" or source in explicit or source in blocked:
            continue
        neighbours = [
            blocks[i]
            for i in (pos - 1, pos + 1)
            if 0 <= i < len(blocks)
            and blocks[i].get("block_type") in _CAPTIONABLE
            and blocks[i].get("document_id") == block.get("document_id")
            and blocks[i].get("page") == block.get("page")
        ]
        if len(neighbours) == 1:
            result.relations.append(
                {
                    "source": source,
                    "target": str(neighbours[0]["id"]),
                    "relation_type": BlockRelationType.CAPTION_OF.value,
                    "basis": "HEURISTIC",
                }
            )
        elif len(neighbours) > 1:
            result.conflicts.append(
                {
                    "type": "AMBIGUOUS_CAPTION",
                    "relation": BlockRelationType.CAPTION_OF.value,
                    "source": source,
                    "targets": [str(n["id"]) for n in neighbours],
                }
            )


def resolve_cross_document_refs(blocks: list[dict[str, Any]]) -> RelationResolution:
    """Сопоставляет `cites` блока с `defines` блоков ДРУГИХ документов.

    Один кандидат → связь REFERENCES; несколько → конфликт AMBIGUOUS_CROSS_REF;
    ни одного → UNRESOLVED_CROSS_REF.
    """
    result = RelationResolution()
    definitions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for block in blocks:
        for code in _as_targets(block.get("defines")):
            definitions[code].append(block)
    for block in blocks:
        source = str(block["id"])
        for code in _as_targets(block.get("cites")):
            matches = [d for d in definitions.get(code, []) if d.get("document_id") != block.get("document_id")]
            if not matches:
                result.conflicts.append({"type": "UNRESOLVED_CROSS_REF", "source": source, "code": code})
            elif len(matches) > 1:
                result.conflicts.append(
                    {
                        "type": "AMBIGUOUS_CROSS_REF",
                        "source": source,
                        "code": code,
                        "targets": [str(m["id"]) for m in matches],
                    }
                )
            else:
                result.relations.append(
                    {
                        "source": source,
                        "target": str(matches[0]["id"]),
                        "relation_type": BlockRelationType.REFERENCES.value,
                        "basis": "CROSS_DOCUMENT",
                        "code": code,
                    }
                )
    return result
