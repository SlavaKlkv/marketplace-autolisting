"""Stateful-имитация eBay Sandbox для детерминированных тестов (подключается через respx)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
import respx

API_HOST = "api.sandbox.ebay.com"
APIM_HOST = "apim.sandbox.ebay.com"
EPS_BASE = "https://i.ebayimg.sandbox.ebay.com/00/s"


def _json(status: int, body: Any = None, headers: dict[str, str] | None = None) -> httpx.Response:
    if body is None:
        return httpx.Response(status, headers=headers)
    return httpx.Response(status, json=body, headers=headers)


class FakeEbay:
    """Минимальная in-memory модель Inventory/Account/Taxonomy/Media API с точками отказа."""

    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.groups: dict[str, dict[str, Any]] = {}
        self.offers: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.token_calls: list[dict[str, str]] = []
        self.images: dict[str, str] = {}
        # точки отказа
        self.fail_item_skus: set[str] = set()
        self.fail_offer_skus: set[str] = set()
        self.publish_error: Exception | None = None
        self.publish_status: int | None = None
        self.publish_commits_before_error = False
        self.drop_images_on_readback = False
        self.fees_status = 200
        self.token_status = 200
        self.reject_first_user_token = False
        self._rejected_token: str | None = None
        self.overrides: list[tuple[str, str, Any]] = []  # (method, regex пути, side_effect)
        self.cdn_status: dict[str, int] = {}
        self.aspects: list[dict[str, Any]] = [
            {
                "localizedAspectName": "Brand",
                "aspectConstraint": {"aspectRequired": True, "aspectMode": "FREE_TEXT"},
            },
            {
                "localizedAspectName": "Color",
                "aspectConstraint": {
                    "aspectRequired": False,
                    "aspectMode": "SELECTION_ONLY",
                    "aspectEnabledForVariations": True,
                    "itemToAspectCardinality": "SINGLE",
                },
                "aspectValues": [{"localizedValue": "Red"}, {"localizedValue": "Blue"}],
            },
        ]
        self.fulfillment = {"F1": "Ship"}
        self.payment = {"P1": "Pay"}
        self.returns = {"R1": "Return"}
        self.locations = ["LOC1"]
        self._offer_seq = 0
        self._image_seq = 0
        self._listing_seq = 0

    # --- вспомогательное ---
    def paths(self, method: str) -> list[str]:
        return [path for m, path in self.calls if m == method]

    def count(self, method: str, fragment: str) -> int:
        return sum(1 for m, p in self.calls if m == method and fragment in p)

    def install(self, router: respx.MockRouter) -> FakeEbay:
        router.route(host=API_HOST).mock(side_effect=self.handle_api)
        router.route(host=APIM_HOST).mock(side_effect=self.handle_apim)
        return self

    def _override(self, method: str, path: str) -> httpx.Response | None:
        for o_method, o_regex, effect in self.overrides:
            if o_method == method and re.fullmatch(o_regex, path):
                if isinstance(effect, Exception):
                    raise effect
                return effect
        return None

    def handle_cdn(self, request: httpx.Request) -> httpx.Response:
        """Имитация CDN с изображениями пользователя (HEAD/GET Range)."""
        status = self.cdn_status.get(request.url.path, 200)
        return httpx.Response(status, headers={"Content-Type": "image/jpeg"})

    # --- API host ---
    def handle_api(self, request: httpx.Request) -> httpx.Response:  # noqa: C901, PLR0911, PLR0912
        method, path = request.method, request.url.path
        self.calls.append((method, path))
        query = dict(request.url.params)

        if path == "/identity/v1/oauth2/token":
            form = dict(httpx.QueryParams(request.content.decode()))
            self.token_calls.append(form)
            if self.token_status != 200:
                return _json(self.token_status, {"error": "invalid_client"})
            n = len(self.token_calls)
            return _json(200, {"access_token": f"tok-{form['grant_type']}-{n}", "expires_in": 7200})

        body: Any = json.loads(request.content) if request.content else {}
        auth = request.headers.get("Authorization", "")
        if self.reject_first_user_token and "tok-refresh_token" in auth:
            if self._rejected_token is None:
                self._rejected_token = auth
            if auth == self._rejected_token:
                return _json(401, {"errors": [{"errorId": 1001, "message": "Invalid access token"}]})
        override = self._override(method, path)
        if override is not None:
            return override

        # Taxonomy
        if path == "/commerce/taxonomy/v1/get_default_category_tree_id":
            return _json(200, {"categoryTreeId": "0"})
        if path.endswith("/get_item_aspects_for_category"):
            return _json(200, {"aspects": self.aspects})
        if path.endswith("/get_category_suggestions"):
            return _json(
                200,
                {
                    "categorySuggestions": [
                        {
                            "category": {"categoryId": "9355", "categoryName": "Cell Phones"},
                            "categoryTreeNodeAncestors": [{"categoryName": "Electronics"}],
                        }
                    ]
                },
            )
        if path.endswith("/get_category_subtree"):
            return _json(
                200,
                {
                    "categorySubtreeNode": {
                        "category": {"categoryId": "1", "categoryName": "Root"},
                        "childCategoryTreeNodes": [
                            {"category": {"categoryId": "2", "categoryName": "Leaf A"}, "leafCategoryTreeNode": True},
                            {
                                "category": {"categoryId": "3", "categoryName": "Mid"},
                                "childCategoryTreeNodes": [
                                    {"category": {"categoryId": "4", "categoryName": "Leaf B"}},
                                ],
                            },
                        ],
                    }
                },
            )
        # Account
        if path == "/sell/account/v1/fulfillment_policy":
            return _json(
                200,
                {"fulfillmentPolicies": [{"fulfillmentPolicyId": k, "name": v} for k, v in self.fulfillment.items()]},
            )
        if path == "/sell/account/v1/payment_policy":
            return _json(200, {"paymentPolicies": [{"paymentPolicyId": k, "name": v} for k, v in self.payment.items()]})
        if path == "/sell/account/v1/return_policy":
            return _json(200, {"returnPolicies": [{"returnPolicyId": k, "name": v} for k, v in self.returns.items()]})
        if path == "/sell/inventory/v1/location":
            return _json(200, {"locations": [{"merchantLocationKey": key} for key in self.locations]})

        # Inventory item
        match = re.fullmatch(r"/sell/inventory/v1/inventory_item/([^/]+)", path)
        if match:
            sku = match.group(1)
            if method == "PUT":
                if sku in self.fail_item_skus:
                    return _json(400, {"errors": [{"errorId": 25001, "message": "bad item"}]})
                self.items[sku] = body
                return _json(204)
            if sku not in self.items:
                return _json(404, {"errors": [{"errorId": 25702, "message": "not found"}]})
            return _json(200, self._item_view(sku))
        if path == "/sell/inventory/v1/bulk_create_or_replace_inventory_item":
            responses = []
            for req in body["requests"]:
                sku = req["sku"]
                if sku in self.fail_item_skus:
                    responses.append(
                        {"sku": sku, "statusCode": 400, "errors": [{"errorId": 25001, "message": "bad item"}]}
                    )
                else:
                    self.items[sku] = {k: v for k, v in req.items() if k not in {"sku", "locale"}}
                    responses.append({"sku": sku, "statusCode": 200})
            return _json(200, {"responses": responses})

        # Group
        match = re.fullmatch(r"/sell/inventory/v1/inventory_item_group/([^/]+)", path)
        if match:
            key = match.group(1)
            if method == "PUT":
                self.groups[key] = body
                return _json(204)
            if key not in self.groups:
                return _json(404, {"errors": [{"errorId": 25710, "message": "no group"}]})
            group = dict(self.groups[key])
            if self.drop_images_on_readback:
                group["imageUrls"] = []
            return _json(200, group)

        # Offers
        if path == "/sell/inventory/v1/offer" and method == "GET":
            found = [o for o in self.offers.values() if o["sku"] == query.get("sku")]
            if not found:
                return _json(404, {"errors": [{"errorId": 25702, "message": "no offers"}]})
            return _json(200, {"offers": found})
        if path == "/sell/inventory/v1/offer" and method == "POST":
            if body["sku"] in self.fail_offer_skus:
                return _json(400, {"errors": [{"errorId": 25002, "message": "bad offer"}]})
            return _json(201, {"offerId": self._new_offer(body)})
        if path == "/sell/inventory/v1/bulk_create_offer":
            responses = []
            for req in body["requests"]:
                if req["sku"] in self.fail_offer_skus:
                    responses.append(
                        {"sku": req["sku"], "statusCode": 400, "errors": [{"errorId": 25002, "message": "bad offer"}]}
                    )
                else:
                    responses.append({"sku": req["sku"], "statusCode": 201, "offerId": self._new_offer(req)})
            return _json(200, {"responses": responses})
        if path == "/sell/inventory/v1/offer/get_listing_fees":
            if self.fees_status != 200:
                return _json(self.fees_status, {"errors": [{"errorId": 1, "message": "fees"}]})
            return _json(200, {"feeSummaries": [{"marketplaceId": "EBAY_US", "fees": []}]})
        if path == "/sell/inventory/v1/offer/publish_by_inventory_item_group":
            return self._publish_group(body)
        match = re.fullmatch(r"/sell/inventory/v1/offer/([^/]+)/publish", path)
        if match:
            return self._publish_offer(match.group(1))
        match = re.fullmatch(r"/sell/inventory/v1/offer/([^/]+)", path)
        if match:
            offer_id = match.group(1)
            if offer_id not in self.offers:
                return _json(404, {"errors": [{"errorId": 25713, "message": "no offer"}]})
            if method == "PUT":
                self.offers[offer_id].update({k: v for k, v in body.items() if k != "sku"})
                return _json(204)
            return _json(200, self.offers[offer_id])
        return _json(500, {"errors": [{"errorId": 0, "message": f"unmocked {method} {path}"}]})

    def _item_view(self, sku: str) -> dict[str, Any]:
        item = json.loads(json.dumps(self.items[sku]))
        item["sku"] = sku
        if self.drop_images_on_readback:
            item.setdefault("product", {})["imageUrls"] = []
        return item

    def _new_offer(self, payload: dict[str, Any]) -> str:
        self._offer_seq += 1
        offer_id = f"OFF{self._offer_seq}"
        self.offers[offer_id] = {**payload, "offerId": offer_id, "status": "UNPUBLISHED"}
        return offer_id

    def _listing(self) -> str:
        self._listing_seq += 1
        return f"LST{self._listing_seq}"

    def _publish_offer(self, offer_id: str) -> httpx.Response:
        if self.publish_error is not None and not self.publish_commits_before_error:
            raise self.publish_error
        if self.publish_status is not None:
            return _json(self.publish_status, {"errors": [{"errorId": 25003, "message": "publish failed"}]})
        listing_id = self._listing()
        self.offers[offer_id].update({"status": "PUBLISHED", "listing": {"listingId": listing_id}})
        if self.publish_error is not None:
            raise self.publish_error
        return _json(200, {"listingId": listing_id})

    def _publish_group(self, body: dict[str, Any]) -> httpx.Response:
        if self.publish_error is not None and not self.publish_commits_before_error:
            raise self.publish_error
        if self.publish_status is not None:
            return _json(self.publish_status, {"errors": [{"errorId": 25003, "message": "publish failed"}]})
        listing_id = self._listing()
        skus = self.groups[body["inventoryItemGroupKey"]]["variantSkus"]
        for offer in self.offers.values():
            if offer["sku"] in skus:
                offer.update({"status": "PUBLISHED", "listing": {"listingId": listing_id}})
        if self.publish_error is not None:
            raise self.publish_error
        return _json(200, {"listingId": listing_id})

    # --- apim host (Media API) ---
    def handle_apim(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        self.calls.append((method, path))
        override = self._override(method, path)
        if override is not None:
            return override
        if path == "/commerce/media/v1_beta/image/create_image_from_url":
            body = json.loads(request.content)
            self._image_seq += 1
            image_id = f"IMG{self._image_seq}"
            self.images[image_id] = f"{EPS_BASE}/{image_id}.jpg"
            self.images[f"src:{image_id}"] = body["imageUrl"]
            return _json(201, headers={"Location": f"https://{APIM_HOST}/commerce/media/v1_beta/image/{image_id}"})
        match = re.fullmatch(r"/commerce/media/v1_beta/image/([^/]+)", path)
        if match and match.group(1) in self.images:
            return _json(200, {"imageUrl": self.images[match.group(1)], "expirationDate": "2027-12-07T00:00:00Z"})
        return _json(404, {"errors": [{"errorId": 1, "message": "no image"}]})
