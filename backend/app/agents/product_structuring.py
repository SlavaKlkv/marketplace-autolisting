"""Product Structuring Agent: товары, варианты и комплекты из строк таблицы (детерминированно)."""

from typing import Any
from uuid import UUID

from app.agents.contracts import ProductStructuringResult
from app.domain.components import BundleGraphError, build_component_links, validate_bundle_graph
from app.domain.grouping import detect_conflicts, group_table_rows_into_products
from app.schemas.domain import ProductComponentContract, ProductContract, ProductVariantContract
from app.schemas.enums import ProductEntityRole


def _product_source_metadata(group: dict[str, Any]) -> dict[str, Any]:
    """Метаданные происхождения товара: индексы строк и страницы PDF, если известны."""
    meta: dict[str, Any] = {"row_indexes": list(group.get("row_indexes") or [])}
    pages: set[int] = set()
    for page in group.get("source_pages") or []:
        try:
            pages.add(int(page))
        except TypeError, ValueError:
            continue
    if pages:
        meta["source_pages"] = sorted(pages)
    return meta


class ProductStructuringAgent:
    """Группирует строки, определяет роли сущностей и собирает граф комплектов без схлопывания конфликтов."""

    def run(
        self,
        processing_job_id: UUID,
        rows: list[dict[str, Any]],
        components: list[dict[str, Any]] | None = None,
    ) -> ProductStructuringResult:
        """`components` — элементы `{parent_key, component_key, relation_type, quantity}`."""
        groups = group_table_rows_into_products(rows)
        result = ProductStructuringResult(unresolved_conflicts=detect_conflicts(groups))
        links = self._collect_links(groups, components or [], result)
        parents = {link["parent"] for link in links}
        ids: dict[str, UUID] = {}
        for group in groups:
            product = self._build_product(processing_job_id, group, is_bundle=group["key"] in parents)
            ids[group["key"]] = product.id
            result.products.append(product)
            for variant in group["variants"]:
                result.variants.append(self._build_variant(product.id, variant))
                result.unresolved_conflicts.extend(
                    {"type": issue["type"], "product": group["key"], "raw": issue.get("raw")}
                    for issue in variant["issues"]
                )
        for link in links:
            result.components.append(
                ProductComponentContract(
                    parent_product_id=ids[link["parent"]],
                    component_product_id=ids[link["component"]],
                    relation_type=link["relation_type"],
                    quantity=link["quantity"],
                )
            )
        return result

    @staticmethod
    def _collect_links(
        groups: list[dict[str, Any]], components: list[dict[str, Any]], result: ProductStructuringResult
    ) -> list[dict[str, Any]]:
        """Строит связи, отбрасывая неизвестные ключи; при цикле/самоссылке связи не выдаются."""
        known = {g["key"] for g in groups}
        by_parent: dict[str, list[dict[str, Any]]] = {}
        for item in components:
            parent = str(item.get("parent_key"))
            if parent not in known or item.get("component_key") not in known:
                result.unresolved_conflicts.append({"type": "UNKNOWN_COMPONENT_KEY", "item": item})
                continue
            by_parent.setdefault(parent, []).append(item)
        links: list[dict[str, Any]] = []
        for parent, items in by_parent.items():
            built = build_component_links(parent, items)
            result.unresolved_conflicts.extend(built.issues)
            links.extend(built.links)
        try:
            validate_bundle_graph(links)
        except BundleGraphError as exc:
            result.unresolved_conflicts.append({"type": "BUNDLE_GRAPH_INVALID", "path": exc.path, "message": str(exc)})
            return []
        return links

    @staticmethod
    def _build_product(job_id: UUID, group: dict[str, Any], *, is_bundle: bool) -> ProductContract:
        """Роль: BUNDLE для родителей комплектов, MODEL при нескольких разных вариантах, иначе продаваемый товар."""
        variants = group["variants"]
        distinct_codes = {v["source_product_code"] for v in variants if v.get("source_product_code")}
        is_duplicate_single = len(variants) > 1 and len(distinct_codes) <= 1
        single = variants[0] if (len(variants) == 1 or is_duplicate_single) else None
        if is_bundle:
            role = ProductEntityRole.BUNDLE
        elif single is None:
            role = ProductEntityRole.MODEL
        else:
            role = ProductEntityRole.STANDALONE_SELLABLE
        sellable = role != ProductEntityRole.MODEL and single is not None
        merged_attrs: dict[str, Any] = {}
        for variant in variants:
            for attr_key, attr_val in (variant.get("attributes") or {}).items():
                if attr_key not in merged_attrs and attr_val is not None and str(attr_val).strip():
                    merged_attrs[attr_key] = attr_val
        first_code = next((v["source_product_code"] for v in variants if v.get("source_product_code")), None)
        # model_code группы — запасной коммерческий идентификатор (PPTX/VLM без отдельного SKU).
        if first_code is None and group.get("model_code"):
            first_code = str(group["model_code"]).strip() or None
        first_gtin = next((v["gtin"] for v in variants if v.get("gtin")), None)
        first_price_variant = next((v for v in variants if v.get("price_amount") is not None), None)
        first_currency = (
            first_price_variant["price_currency"]
            if first_price_variant is not None and first_price_variant.get("price_currency")
            else next((v["price_currency"] for v in variants if v.get("price_currency")), None)
        )
        return ProductContract(
            processing_job_id=job_id,
            entity_role=role,
            manufacturer_model_code=group["model_code"],
            brand_name=next((v["attributes"].get("brand") for v in variants if v["attributes"].get("brand")), None),
            title_raw=group["title_raw"],
            title_normalized=group["title_normalized"] or None,
            source_product_code=first_code if sellable else None,
            gtin=first_gtin if sellable else None,
            source_price_amount=first_price_variant["price_amount"] if sellable and first_price_variant else None,
            source_price_currency=first_currency if sellable else None,
            attributes=merged_attrs,
            source_metadata_raw=_product_source_metadata(group),
        )

    @staticmethod
    def _build_variant(product_id: UUID, variant: dict[str, Any]) -> ProductVariantContract:
        """Преобразует вариант группировки в контракт."""
        return ProductVariantContract(
            product_id=product_id,
            source_product_code=variant["source_product_code"],
            gtin=variant["gtin"],
            title_raw=variant["title_raw"],
            source_price_amount=variant["price_amount"],
            source_price_currency=variant["price_currency"],
            price_qualifier=variant["price_qualifier"],
            price_basis=variant["price_basis"],
            attributes=variant["attributes"],
        )
