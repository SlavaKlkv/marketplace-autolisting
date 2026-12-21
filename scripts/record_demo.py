"""Запись полного демо-скринкаста Marketplace AutoListing в docs/assets/demo.mp4.

Тонкий launcher: поднимает Chromium, пишет видео и передаёт управление сценарию из
пакета `screencast` (курсор, Recorder, шаги, конвертация и очистка — см. их модули).
Запуск:

    cd backend && uv run --with playwright==1.65.2 python ../scripts/record_demo.py
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
import time

from playwright.sync_api import (  # pyright: ignore[reportMissingImports]
    Response,
    sync_playwright,
)
from screencast import (  # pyright: ignore[reportMissingImports]
    BASE_URL,
    INITIAL_CURSOR,
    OUTPUT_MP4,
    VIEWPORT,
    DemoRunner,
    Point,
    Recorder,
    build_cursor_init_script,
    cleanup_demo_run,
    convert_webm_to_mp4,
)


def main() -> None:
    """Записывает полный демо-скринкаст и сохраняет его в docs/assets/demo.mp4."""
    init_cursor_script = build_cursor_init_script()
    tmp_dir = Path(tempfile.mkdtemp(prefix="mpa-demo-"))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=VIEWPORT,
                color_scheme="dark",
                record_video_dir=str(tmp_dir),
                record_video_size=VIEWPORT,
            )
            context.add_init_script(init_cursor_script)
            page = context.new_page()
            recording_started = time.monotonic()
            rec = Recorder(page)
            created_jobs: list[str] = []

            def _capture_job(response: Response) -> None:
                try:
                    if response.request.method == "POST" and response.url.endswith("/api/v1/jobs"):
                        created_jobs.append(response.json()["id"])
                except Exception:
                    pass

            page.on("response", _capture_job)

            page.goto(BASE_URL, wait_until="networkidle")
            page.locator(".mp-dropzone").wait_for(timeout=30000)
            page.get_by_role("button", name="Создать карточки").wait_for(timeout=30000)
            page.mouse.move(INITIAL_CURSOR["x"], INITIAL_CURSOR["y"])
            rec.pos = Point(INITIAL_CURSOR["x"], INITIAL_CURSOR["y"])
            page.wait_for_timeout(150)
            trim_start = max(0.0, time.monotonic() - recording_started)

            runner = DemoRunner(page, rec, recording_started)
            runner.job_source = created_jobs
            runner.run_all()

            video = page.video
            context.close()
            browser.close()
            assert video is not None
            webm_path = Path(video.path())

        runner.step(f"recorded; cuts={len(runner.cuts)}")
        convert_webm_to_mp4(webm_path, OUTPUT_MP4, trim_start=trim_start, cuts=runner.cuts)
        print(f"Saved screencast to {OUTPUT_MP4} ({OUTPUT_MP4.stat().st_size} bytes)")
        job_id = runner.job_source[0] if runner.job_source else None
        print(f"Created job: {job_id}, listings: {runner.listing_ids}")
        if os.environ.get("MPA_DEMO_CLEANUP") == "1" and job_id:
            cleanup_demo_run(job_id, runner.listing_ids)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
