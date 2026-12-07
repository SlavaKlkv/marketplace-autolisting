"""Парсер PPTX: слайды, текстовые фигуры и таблицы."""

from __future__ import annotations

from io import BytesIO

from app.errors import AppError, ErrorCategory, UploadErrorCode
from app.parsers.limits import ParserResourceLimits, ensure_size_within_limit
from app.parsers.registry import ParsedBlock
from app.parsers.zip_guard import open_safe_zip


class PptxParser:
    """Извлекает блоки презентации через python-pptx."""

    supported_mime_types = ("application/vnd.openxmlformats-officedocument.presentationml.presentation",)

    def __init__(self, limits: ParserResourceLimits) -> None:
        self._limits = limits

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        """Разбирает PPTX по слайдам с изоляцией ошибок слайда."""
        ensure_size_within_limit(content, self._limits)
        archive = open_safe_zip(content, self._limits)
        archive.close()

        try:
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE_TYPE
        except ImportError as exc:  # pragma: no cover
            raise AppError(
                code="PARSER_DEPENDENCY_MISSING",
                message="Пакет python-pptx не установлен.",
                category=ErrorCategory.INFRASTRUCTURE,
                http_status=500,
                retryable=False,
            ) from exc

        try:
            presentation = Presentation(BytesIO(content))
        except Exception as exc:  # noqa: BLE001
            raise AppError(
                code=UploadErrorCode.INVALID_FILE.value,
                message="Не удалось разобрать PPTX.",
                category=ErrorCategory.UPLOAD_VALIDATION,
                http_status=400,
                retryable=False,
            ) from exc

        blocks: list[ParsedBlock] = []
        for slide_index, slide in enumerate(presentation.slides):
            locator_prefix = f"{source_name}:slide={slide_index + 1}"
            try:
                notes_text = ""
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
                    notes_text = slide.notes_slide.notes_text_frame.text.strip()
                if notes_text:
                    blocks.append(
                        ParsedBlock(
                            block_family="text",
                            block_type="notes",
                            source_locator=f"{locator_prefix}:notes",
                            raw_content=notes_text,
                            metadata={
                                "mime_type": mime_type,
                                "extraction_route": "DETERMINISTIC",
                            },
                        )
                    )

                for shape_index, shape in enumerate(slide.shapes):
                    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                        child_shapes = getattr(shape, "shapes", ())
                        blocks.append(
                            ParsedBlock(
                                block_family="structure",
                                block_type="group_shape",
                                source_locator=f"{locator_prefix}:group={shape_index}",
                                raw_content="",
                                metadata={
                                    "mime_type": mime_type,
                                    "child_count": str(len(list(child_shapes))),
                                    "extraction_route": "DETERMINISTIC",
                                },
                            )
                        )
                        continue
                    if shape.has_text_frame:
                        text_frame = getattr(shape, "text_frame", None)
                        text = text_frame.text.strip() if text_frame is not None else ""
                        if text:
                            blocks.append(
                                ParsedBlock(
                                    block_family="text",
                                    block_type="shape_text",
                                    source_locator=f"{locator_prefix}:shape={shape_index}",
                                    raw_content=text,
                                    metadata={
                                        "mime_type": mime_type,
                                        "extraction_route": "DETERMINISTIC",
                                    },
                                )
                            )
                    if shape.has_table:
                        table = getattr(shape, "table", None)
                        if table is None:
                            continue
                        for row_index, row in enumerate(table.rows):
                            for col_index, cell in enumerate(row.cells):
                                cell_text = cell.text.strip()
                                if not cell_text:
                                    continue
                                blocks.append(
                                    ParsedBlock(
                                        block_family="table",
                                        block_type="header_cell" if row_index == 0 else "cell",
                                        source_locator=(
                                            f"{locator_prefix}:table_shape={shape_index}"
                                            f":row={row_index}:col={col_index}"
                                        ),
                                        raw_content=cell_text,
                                        metadata={
                                            "mime_type": mime_type,
                                            "is_header_row": "true" if row_index == 0 else "false",
                                            "extraction_route": "DETERMINISTIC",
                                        },
                                    )
                                )
                    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                        width = getattr(shape, "width", None)
                        height = getattr(shape, "height", None)
                        blocks.append(
                            ParsedBlock(
                                block_family="media",
                                block_type="image",
                                source_locator=f"{locator_prefix}:picture={shape_index}",
                                raw_content="",
                                metadata={
                                    "mime_type": mime_type,
                                    "width_emu": str(width) if width is not None else "",
                                    "height_emu": str(height) if height is not None else "",
                                    "extraction_route": "OCR_LAYOUT",
                                },
                            )
                        )
            except Exception as slide_exc:  # noqa: BLE001
                blocks.append(
                    ParsedBlock(
                        block_family="page",
                        block_type="slide_error",
                        source_locator=locator_prefix,
                        raw_content="",
                        metadata={"error": str(slide_exc)[:500], "isolated": "true"},
                    )
                )
        return blocks
