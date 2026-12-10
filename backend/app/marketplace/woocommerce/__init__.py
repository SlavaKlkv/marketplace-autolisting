"""Адаптер публикации товаров в локальный магазин WooCommerce."""

from __future__ import annotations

from app.marketplace.woocommerce.adapter import WooCommerceAdapter, build_woocommerce_adapter
from app.marketplace.woocommerce.client import WooCommerceClient, WooCommerceCredentials, load_credentials

__all__ = [
    "WooCommerceAdapter",
    "WooCommerceClient",
    "WooCommerceCredentials",
    "build_woocommerce_adapter",
    "load_credentials",
]
