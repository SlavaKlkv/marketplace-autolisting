"""Очистка DEV-данных после демо-прогона (загрузка в БД и товары WooCommerce)."""

from __future__ import annotations

import subprocess

DEMO_JOB_COLUMNS = (
    "product_card_changes",
    "products",
    "source_documents",
    "product_match_candidates",
    "ai_result_cache_entries",
    "processing_quality_reports",
    "outbox_events",
    "export_artifacts",
    "price_conversions",
    "product_cards",
    "product_media",
    "catalog_profile_assignments",
    "processing_stage_runs",
    "field_evidence",
    "processing_issues",
    "ai_usage_records",
    "marketplace_exports",
    "marketplace_price_submissions",
    "field_review_items",
    "user_clarifications",
    "price_observations",
    "marketplace_publications",
)


def cleanup_demo_run(job_id: str, listing_ids: list[str]) -> None:
    """Удаляет созданную прогоном загрузку из DEV-БД и её товары из локального WooCommerce."""
    for table in DEMO_JOB_COLUMNS:
        subprocess.run(
            [
                "docker",
                "exec",
                "mpa-dev-postgres-1",
                "psql",
                "-U",
                "postgres",
                "-d",
                "autolisting_dev",
                "-c",
                f"DELETE FROM {table} WHERE processing_job_id='{job_id}';",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    subprocess.run(
        [
            "docker",
            "exec",
            "mpa-dev-postgres-1",
            "psql",
            "-U",
            "postgres",
            "-d",
            "autolisting_dev",
            "-c",
            f"DELETE FROM processing_jobs WHERE id='{job_id}';",
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if listing_ids:
        ids = ",".join(listing_ids)
        subprocess.run(
            [
                "docker",
                "exec",
                "mpa-dev-backend-1",
                "python",
                "-c",
                "import json, httpx\n"
                "c = json.load(open('/run/woocommerce/credentials.json'))\n"
                f"for i in [{ids}]:\n"
                "    httpx.delete(f'http://woocommerce/wp-json/wc/v3/products/{i}', "
                "params={'force': 'true'}, auth=(c['username'], c['app_password']), timeout=30)\n",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    print(f"Cleanup job {job_id} done (listings: {listing_ids or 'none'})")
