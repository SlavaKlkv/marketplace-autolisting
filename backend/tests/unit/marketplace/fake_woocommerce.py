"""Stateful fake WooCommerce REST API для `respx` (без реального HTTP)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import respx


class FakeWooCommerce:
    """Имитация WordPress Media API и WooCommerce Products API v3."""

    def __init__(self) -> None:
        self.products: dict[int, dict[str, Any]] = {}
        self.media: dict[int, dict[str, Any]] = {}
        self._next_product_id = 100
        self._next_media_id = 500
        self.calls: list[tuple[str, str]] = []
        self.fail_create: bool = False
        self.fail_status: bool = False
        self.timeout_on_create: bool = False
        self.drop_images_on_readback: bool = False

    def install(self, router: respx.MockRouter) -> FakeWooCommerce:
        """Регистрирует маршруты на `http://woocommerce`."""
        router.route(host="woocommerce", path="/wp-json/wc/v3/system_status").mock(side_effect=self._handle_status)
        router.route(host="woocommerce", path="/wp-json/wp/v2/media").mock(side_effect=self._handle_media)
        router.route(host="woocommerce", path="/wp-json/wc/v3/products").mock(side_effect=self._handle_products)
        router.route(host="woocommerce", path__regex=r"^/wp-json/wc/v3/products/\d+$").mock(
            side_effect=self._handle_product_by_id
        )
        return self

    def _record(self, request: httpx.Request) -> None:
        self.calls.append((request.method, str(request.url.path)))

    def _handle_status(self, request: httpx.Request) -> httpx.Response:
        self._record(request)
        if self.fail_status:
            return httpx.Response(503, json={"code": "unavailable", "message": "Service unavailable"})
        return httpx.Response(200, json={"environment": {"version": "9.0.0"}})

    def _handle_media(self, request: httpx.Request) -> httpx.Response:
        self._record(request)
        self._next_media_id += 1
        mid = self._next_media_id
        item = {
            "id": mid,
            "source_url": f"http://localhost:8081/wp-content/uploads/img-{mid}.jpg",
        }
        self.media[mid] = item
        return httpx.Response(201, json=item)

    def _handle_products(self, request: httpx.Request) -> httpx.Response:
        self._record(request)
        if request.method == "GET":
            sku = request.url.params.get("sku")
            if sku:
                matched = [p for p in self.products.values() if p.get("sku") == sku]
                return httpx.Response(200, json=matched)
            return httpx.Response(200, json=list(self.products.values()))

        if request.method == "POST":
            if self.timeout_on_create:
                raise httpx.ReadTimeout("timeout", request=request)
            if self.fail_create:
                return httpx.Response(400, json={"code": "woocommerce_rest_invalid", "message": "Invalid product"})
            body = json.loads(request.content.decode("utf-8"))
            self._next_product_id += 1
            pid = self._next_product_id
            product = self._build_product(pid, body)
            self.products[pid] = product
            return httpx.Response(201, json=product)

        return httpx.Response(405)

    def _handle_product_by_id(self, request: httpx.Request) -> httpx.Response:
        self._record(request)
        pid = int(request.url.path.rsplit("/", 1)[-1])
        existing = self.products.get(pid)
        if request.method == "GET":
            if existing is None:
                return httpx.Response(404, json={"code": "woocommerce_rest_product_invalid_id", "message": "Not found"})
            snapshot = dict(existing)
            if self.drop_images_on_readback:
                snapshot["images"] = []
            return httpx.Response(200, json=snapshot)
        if request.method == "PUT":
            if existing is None:
                return httpx.Response(404, json={"code": "woocommerce_rest_product_invalid_id", "message": "Not found"})
            body = json.loads(request.content.decode("utf-8"))
            updated = self._build_product(pid, body)
            self.products[pid] = updated
            return httpx.Response(200, json=updated)
        return httpx.Response(405)

    def _build_product(self, pid: int, body: dict[str, Any]) -> dict[str, Any]:
        images: list[dict[str, Any]] = []
        for item in body.get("images") or []:
            mid = item.get("id")
            if isinstance(mid, int) and mid in self.media:
                images.append({"id": mid, "src": self.media[mid]["source_url"]})
        slug = str(body.get("sku") or f"product-{pid}").lower()
        return {
            "id": pid,
            "name": body.get("name", ""),
            "slug": slug,
            "permalink": f"http://localhost:8081/product/{slug}/",
            "status": body.get("status", "publish"),
            "sku": body.get("sku", ""),
            "regular_price": body.get("regular_price", ""),
            "price": body.get("regular_price", ""),
            "stock_quantity": body.get("stock_quantity", 1),
            "images": images,
        }
