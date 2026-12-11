"""Product Structuring Agent: товары, варианты и комплекты из строк таблицы (детерминированно)."""

from typing import Any
from uuid import UUID

from app.agents.contracts import ProductStructuringResult
from app.domain.components import BundleGraphError, build_component_links, validate_bundle_graph
from app.domain.grouping import detect_conflicts, group_table_rows_into_products
from app.schemas.domain import ProductComponentContract, ProductContract, ProductVariantContract
from app.schemas.enums import ProductEntityRole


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
        """Роль: BUNDLE для родителей комплектов, MODEL при нескольких вариантах, иначе продаваемый товар."""
        variants = group["variants"]
        single = variants[0] if len(variants) == 1 else None
        if is_bundle:
            role = ProductEntityRole.BUNDLE
        elif single is None:
            role = ProductEntityRole.MODEL
        else:
            role = ProductEntityRole.STANDALONE_SELLABLE
        sellable = role != ProductEntityRole.MODEL and single is not None
        return ProductContract(
            processing_job_id=job_id,
            entity_role=role,
            manufacturer_model_code=group["model_code"],
            brand_name=next((v["attributes"].get("brand") for v in variants if v["attributes"].get("brand")), None),
            title_raw=group["title_raw"],
            title_normalized=group["title_normalized"] or None,
            source_product_code=single["source_product_code"] if sellable and single else None,
            gtin=single["gtin"] if sellable and single else None,
            source_price_amount=single["price_amount"] if sellable and single else None,
            source_price_currency=single["price_currency"] if sellable and single else None,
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
