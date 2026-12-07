"""Клиенты Taxonomy, Metadata и Account API eBay (Sandbox)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.marketplace.base import MarketplaceApiError
from app.marketplace.ebay.http import EbayHttp
from app.marketplace.ebay.readiness import AspectSpec

SELLING_POLICY_PROGRAM = "SELLING_POLICY_MANAGEMENT"


class CategorySuggestion(BaseModel):
    """Подсказка категории по тексту (Taxonomy `get_category_suggestions`)."""

    category_id: str
    name: str
    ancestors: list[str] = Field(default_factory=list)


class LeafCategory(BaseModel):
    """Листовая категория поддерева с путём от корня."""

    category_id: str
    name: str
    path: list[str] = Field(default_factory=list)


class PolicySet(BaseModel):
    """Business Policies продавца для конкретного marketplace."""

    fulfillment: dict[str, str] = Field(default_factory=dict)
    payment: dict[str, str] = Field(default_factory=dict)
    returns: dict[str, str] = Field(default_factory=dict)


class TaxonomyApi:
    """Commerce Taxonomy API: дерево категорий, leaf categories и aspects (application token)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http
        self._tree_ids: dict[str, str] = {}

    def default_tree_id(self, marketplace_id: str | None = None) -> str:
        """`getDefaultCategoryTreeId` с кешем по marketplace."""
        marketplace = marketplace_id or self._http.marketplace_id
        if marketplace not in self._tree_ids:
            payload = self._http.get_json(
                "/commerce/taxonomy/v1/get_default_category_tree_id",
                bucket="taxonomy",
                token="application",
                params={"marketplace_id": marketplace},
            )
            tree_id = str(payload.get("categoryTreeId", ""))
            if not tree_id:
                raise MarketplaceApiError(message="Taxonomy не вернул categoryTreeId.", status_code=502)
            self._tree_ids[marketplace] = tree_id
        return self._tree_ids[marketplace]

    def category_suggestions(self, query: str, marketplace_id: str | None = None) -> list[CategorySuggestion]:
        """`getCategorySuggestions`: кандидаты категорий (выбор листа подтверждает пользователь)."""
        tree = self.default_tree_id(marketplace_id)
        payload = self._http.get_json(
            f"/commerce/taxonomy/v1/category_tree/{tree}/get_category_suggestions",
            bucket="taxonomy",
            token="application",
            params={"q": query},
        )
        result: list[CategorySuggestion] = []
        for item in payload.get("categorySuggestions", []):
            category = item.get("category", {})
            result.append(
                CategorySuggestion(
                    category_id=str(category.get("categoryId", "")),
                    name=str(category.get("categoryName", "")),
                    ancestors=[str(a.get("categoryName", "")) for a in item.get("categoryTreeNodeAncestors", [])],
                )
            )
        return [item for item in result if item.category_id]

    def leaf_categories(self, category_id: str, marketplace_id: str | None = None) -> list[LeafCategory]:
        """`getCategorySubtree`: все листовые категории поддерева (публиковать можно только в leaf)."""
        tree = self.default_tree_id(marketplace_id)
        payload = self._http.get_json(
            f"/commerce/taxonomy/v1/category_tree/{tree}/get_category_subtree",
            bucket="taxonomy",
            token="application",
            params={"category_id": category_id},
        )
        leaves: list[LeafCategory] = []

        def walk(node: dict[str, Any], path: list[str]) -> None:
            category = node.get("category", {})
            name = str(category.get("categoryName", ""))
            current = [*path, name]
            children = node.get("childCategoryTreeNodes") or []
            if node.get("leafCategoryTreeNode") or not children:
                leaves.append(LeafCategory(category_id=str(category.get("categoryId", "")), name=name, path=current))
            for child in children:
                walk(child, current)

        root = payload.get("categorySubtreeNode")
        if isinstance(root, dict):
            walk(root, [])
        return leaves

    def item_aspects(self, category_id: str, marketplace_id: str | None = None) -> list[AspectSpec]:
        """`getItemAspectsForCategory`: required/recommended aspects и допустимые значения."""
        tree = self.default_tree_id(marketplace_id)
        payload = self._http.get_json(
            f"/commerce/taxonomy/v1/category_tree/{tree}/get_item_aspects_for_category",
            bucket="taxonomy",
            token="application",
            params={"category_id": category_id},
        )
        specs: list[AspectSpec] = []
        for aspect in payload.get("aspects", []):
            constraint = aspect.get("aspectConstraint", {})
            specs.append(
                AspectSpec(
                    name=str(aspect.get("localizedAspectName", "")),
                    required=bool(constraint.get("aspectRequired", False)),
                    mode=str(constraint.get("aspectMode", "FREE_TEXT")),
                    cardinality=str(constraint.get("itemToAspectCardinality", "SINGLE")),
                    allowed_values=tuple(str(v.get("localizedValue", "")) for v in aspect.get("aspectValues", [])),
                    enabled_for_variations=bool(constraint.get("aspectEnabledForVariations", False)),
                )
            )
        return [spec for spec in specs if spec.name]


# Политики Metadata API, относящиеся к регуляторным требованиям (EPR, региональный compliance, safety)
REGULATORY_ENDPOINTS: dict[str, str] = {
    "extended_producer_responsibility": "get_extended_producer_responsibility_policies",
    "regional_product_compliance": "get_regional_product_compliance_policies",
    "product_safety_labels": "get_product_safety_labels",
}


class MetadataApi:
    """Sell Metadata API: условия, структура листинга и регуляторные требования по marketplace."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    def _get(self, endpoint: str, marketplace_id: str | None, category_ids: list[str] | None) -> dict[str, Any]:
        marketplace = marketplace_id or self._http.marketplace_id
        params = {"filter": "categoryIds:{" + "|".join(category_ids) + "}"} if category_ids else None
        return self._http.get_json(
            f"/sell/metadata/v1/marketplace/{marketplace}/{endpoint}",
            bucket="metadata",
            token="application",
            params=params,
        )

    def item_condition_policies(self, category_ids: list[str], marketplace_id: str | None = None) -> dict[str, Any]:
        """`getItemConditionPolicies`: допустимые condition для категорий."""
        return self._get("get_item_condition_policies", marketplace_id, category_ids)

    def listing_structure_policies(self, category_ids: list[str], marketplace_id: str | None = None) -> dict[str, Any]:
        """`getListingStructurePolicies`: поддержка вариаций в категориях."""
        return self._get("get_listing_structure_policies", marketplace_id, category_ids)

    def supports_variations(self, category_id: str, marketplace_id: str | None = None) -> bool | None:
        """Поддерживает ли категория вариации (`None` — данных нет, например в Sandbox)."""
        payload = self.listing_structure_policies([category_id], marketplace_id)
        for policy in payload.get("listingStructurePolicies", []):
            if str(policy.get("categoryId")) == category_id:
                return bool(policy.get("variationsSupported", False))
        return None

    def regulatory_requirements(
        self, category_ids: list[str], marketplace_id: str | None = None
    ) -> dict[str, dict[str, Any]]:
        """Регуляторные требования; недоступные в Sandbox endpoints помечаются, а не роняют сценарий."""
        result: dict[str, dict[str, Any]] = {}
        for name, endpoint in REGULATORY_ENDPOINTS.items():
            try:
                result[name] = {"available": True, "data": self._get(endpoint, marketplace_id, category_ids)}
            except MarketplaceApiError as exc:
                if exc.status_code in (403, 404, 501):
                    result[name] = {"available": False, "reason": f"HTTP {exc.status_code}: недоступно в Sandbox"}
                else:
                    raise
        return result


class AccountApi:
    """Sell Account API и inventory locations (user token)."""

    def __init__(self, http: EbayHttp) -> None:
        self._http = http

    def seller_privileges(self) -> dict[str, Any]:
        """`getPrivileges`: статус продавца и лимиты листингов."""
        return self._http.get_json("/sell/account/v1/privilege", bucket="account")

    def opted_in_programs(self) -> set[str]:
        """`getOptedInPrograms`: коды программ, в которые продавец уже вступил."""
        payload = self._http.get_json("/sell/account/v1/program/get_opted_in_programs", bucket="account")
        return {str(item.get("programType")) for item in payload.get("programs", [])}

    def ensure_business_policies(self) -> bool:
        """Вступает в `SELLING_POLICY_MANAGEMENT`, если ещё не вступил. Возвращает True, если был выполнен opt-in."""
        if SELLING_POLICY_PROGRAM in self.opted_in_programs():
            return False
        self._http.request(
            "POST",
            "/sell/account/v1/program/opt_in",
            bucket="account",
            json={"programType": SELLING_POLICY_PROGRAM},
            expected=(200, 204),
        )
        return True

    def policies(self, marketplace_id: str | None = None) -> PolicySet:
        """Fulfillment/payment/return policies продавца для marketplace (id → name)."""
        marketplace = marketplace_id or self._http.marketplace_id

        def load(kind: str, list_key: str, id_key: str) -> dict[str, str]:
            payload = self._http.get_json(
                f"/sell/account/v1/{kind}", bucket="account", params={"marketplace_id": marketplace}
            )
            return {str(item.get(id_key)): str(item.get("name", "")) for item in payload.get(list_key, [])}

        return PolicySet(
            fulfillment=load("fulfillment_policy", "fulfillmentPolicies", "fulfillmentPolicyId"),
            payment=load("payment_policy", "paymentPolicies", "paymentPolicyId"),
            returns=load("return_policy", "returnPolicies", "returnPolicyId"),
        )

    def inventory_locations(self) -> list[dict[str, Any]]:
        """`getInventoryLocations`: склады продавца (`merchantLocationKey`)."""
        payload = self._http.get_json("/sell/inventory/v1/location", bucket="account")
        return [item for item in payload.get("locations", []) if isinstance(item, dict)]
