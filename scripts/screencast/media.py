"""Конвертация WebM → MP4 с вырезкой статичных ожиданий по `cuts`."""

from __future__ import annotations

from pathlib import Path
import subprocess


def convert_webm_to_mp4(
    webm_path: Path,
    mp4_path: Path,
    trim_start: float = 0.0,
    cuts: list[tuple[float, float]] | None = None,
) -> None:
    """Конвертирует запись Playwright WebM в MP4 (H.264, yuv420p, faststart) с вырезкой пауз."""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-i", str(webm_path)]

    valid_cuts = sorted((max(trim_start, s), e) for s, e in (cuts or []) if e > max(trim_start, s))
    if valid_cuts:
        segments: list[tuple[float, float | None]] = []
        cursor = trim_start
        for start, end in valid_cuts:
            if start > cursor + 0.05:
                segments.append((cursor, start))
            cursor = max(cursor, end)
        segments.append((cursor, None))

        filters: list[str] = []
        concat_inputs: list[str] = []
        for idx, (seg_start, seg_end) in enumerate(segments):
            trim_expr = f"trim=start={seg_start:.2f}"
            if seg_end is not None:
                trim_expr += f":end={seg_end:.2f}"
            filters.append(f"[0:v]{trim_expr},setpts=PTS-STARTPTS[v{idx}]")
            concat_inputs.append(f"[v{idx}]")
        filters.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=0[v]")
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[v]"])
    elif trim_start > 0:
        cmd.extend(["-ss", f"{trim_start:.2f}"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-movflags",
            "+faststart",
            str(mp4_path),
        ]
    )
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
