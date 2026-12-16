"""HTTP API фотографий карточки: загрузка, отдача содержимого и удаление."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from uuid import uuid4

from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.api.v1.stage5_deps import get_media_scanner, get_media_storage
from app.models import ProductCard, ProductMedia
from app.schemas.enums import ScanStatus
from tests.unit.stage5.conftest import override_settings


class _FakeMediaStorage:
    """In-memory S3-заглушка для тестирования маршрутов медиа без MinIO."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.fail_get_with: ClientError | None = None

    def put_object_bytes(
        self,
        *,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> None:
        del content_type, metadata
        self.objects[(bucket, key)] = data

    def get_object_bytes(self, *, bucket: str, key: str, version_id: str | None = None) -> bytes:
        del version_id
        if self.fail_get_with is not None:
            raise self.fail_get_with
        if (bucket, key) not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "Not found"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject",
            )
        return self.objects[(bucket, key)]


class _FakeScanner:
    """Заглушка ClamAV с настраиваемым статусом сканирования."""

    def __init__(self, status: ScanStatus = ScanStatus.CLEAN) -> None:
        self.status = status

    def scan_bytes(self, payload: bytes) -> ScanStatus:
        del payload
        return self.status

    def scan_bytes_detailed(self, payload: bytes) -> object:
        from app.services.clamav import ScanResult

        del payload
        return ScanResult(self.status)


def _make_image_bytes(
    fmt: str, color: tuple[int, int, int] = (20, 120, 220), size: tuple[int, int] = (32, 24)
) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color=color).save(buf, format=fmt)
    return buf.getvalue()


def _install_fakes(
    client: TestClient,
    *,
    storage: _FakeMediaStorage | None = None,
    scan_status: ScanStatus = ScanStatus.CLEAN,
) -> tuple[_FakeMediaStorage, _FakeScanner]:
    fake_storage = storage or _FakeMediaStorage()
    fake_scanner = _FakeScanner(scan_status)
    client.app.dependency_overrides[get_media_storage] = lambda: fake_storage  # type: ignore[attr-defined]
    client.app.dependency_overrides[get_media_scanner] = lambda: fake_scanner  # type: ignore[attr-defined]
    return fake_storage, fake_scanner


def test_upload_list_fetch_and_delete_card_media(
    client: TestClient,
    make_card: Callable[..., ProductCard],
) -> None:
    storage, _ = _install_fakes(client)
    card = make_card()
    assert card.product_id is None

    png_bytes = _make_image_bytes("PNG", (255, 0, 0), (40, 30))
    first = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "front/photo.png"},
        content=png_bytes,
        headers={"Content-Type": "image/png"},
    )
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["mime_type"] == "image/png"
    assert (first_body["width"], first_body["height"]) == (40, 30)
    assert first_body["is_primary"] is True
    assert first_body["is_exact_duplicate"] is False
    assert first_body["content_url"] == f"/api/v1/cards/{card.card_id}/media/{first_body['id']}/content"
    assert ("autolisting-storage", first_body["storage_key"]) in storage.objects

    # Второе фото (JPEG) не затирает главное фото
    jpeg_bytes = _make_image_bytes("JPEG", (0, 200, 50), (64, 48))
    second = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "side.jpg"},
        content=jpeg_bytes,
        headers={"Content-Type": "image/jpeg"},
    )
    assert second.status_code == 201
    second_body = second.json()
    assert second_body["is_primary"] is False
    assert second_body["is_exact_duplicate"] is False

    # Повторная загрузка идентичного PNG помечается как точный дубликат
    duplicate = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "copy.png"},
        content=png_bytes,
        headers={"Content-Type": "image/png"},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["is_exact_duplicate"] is True

    # Получение бинарного содержимого
    content_resp = client.get(first_body["content_url"])
    assert content_resp.status_code == 200
    assert content_resp.content == png_bytes
    assert content_resp.headers["content-type"] == "image/png"

    # Удаляем главное фото → primary переходит к следующему фото
    deleted_first = client.delete(f"/api/v1/cards/{card.card_id}/media/{first_body['id']}")
    assert deleted_first.status_code == 200
    assert deleted_first.json()["deleted"] is True

    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    media_after = detail["media"]
    assert len(media_after) == 2
    assert media_after[0]["id"] == second_body["id"] and media_after[0]["is_primary"] is True

    # Удаляем не-главное фото — primary не меняется и новая версия не создаётся
    prev_version = detail["version"]
    deleted_dup = client.delete(f"/api/v1/cards/{card.card_id}/media/{duplicate.json()['id']}")
    assert deleted_dup.status_code == 200
    assert deleted_dup.json()["card"]["version"] == prev_version

    # Удаляем последнее фото → primary становится None
    deleted_last = client.delete(f"/api/v1/cards/{card.card_id}/media/{second_body['id']}")
    assert deleted_last.status_code == 200
    assert client.get(f"/api/v1/cards/{card.card_id}").json()["media"] == []


def test_upload_card_media_accepts_macos_screenshot_filename(
    client: TestClient,
    make_card: Callable[..., ProductCard],
) -> None:
    """Имя macOS-скрина с кириллицей/NBSP/em-dash принимается API (metadata в S3 кодируется отдельно)."""
    _install_fakes(client)
    card = make_card()
    response = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "Снимок экрана\xa0— 2026-12-11 в\xa019.24.06.png"},
        content=_make_image_bytes("PNG", (10, 10, 10), (36, 36)),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["mime_type"] == "image/png"
    assert body["is_primary"] is True


def test_upload_card_media_validation_and_quarantine_fallback(
    client: TestClient,
    session: Session,
    make_card: Callable[..., ProductCard],
) -> None:
    storage, _ = _install_fakes(client)
    card = make_card()

    empty = client.post(f"/api/v1/cards/{card.card_id}/media", content=b"")
    assert empty.status_code == 400 and empty.json()["error"]["code"] == "INVALID_FILE"

    override_settings(client, max_file_size_mib=1)
    too_large = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        content=b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024 + 1),
        headers={"Content-Type": "image/png"},
    )
    assert too_large.status_code == 413 and too_large.json()["error"]["code"] == "FILE_TOO_LARGE"
    override_settings(client, max_file_size_mib=256)

    pdf = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "doc.pdf"},
        content=b"%PDF-1.4\n...",
        headers={"Content-Type": "application/pdf"},
    )
    assert pdf.status_code == 415 and pdf.json()["error"]["code"] == "UNSUPPORTED_FORMAT"

    broken_png = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "broken.png"},
        content=b"\x89PNG\r\n\x1a\nbad-image-payload",
        headers={"Content-Type": "image/png"},
    )
    assert broken_png.status_code == 400 and broken_png.json()["error"]["code"] == "INVALID_FILE"

    _install_fakes(client, storage=storage, scan_status=ScanStatus.INFECTED)
    infected = client.post(
        f"/api/v1/cards/{card.card_id}/media",
        params={"filename": "virus.png"},
        content=_make_image_bytes("PNG"),
        headers={"Content-Type": "image/png"},
    )
    assert infected.status_code == 422 and infected.json()["error"]["code"] == "INFECTED"

    # Карточка без product_id → 404 для media endpoints
    missing_id = uuid4()
    assert client.get(f"/api/v1/cards/{card.card_id}/media/{missing_id}/content").status_code == 404
    assert client.delete(f"/api/v1/cards/{card.card_id}/media/{missing_id}").status_code == 404

    # Fallback чтения из quarantine bucket (для фото, загруженных до переноса)
    product_id = uuid4()
    card.product_id = product_id
    q_media = ProductMedia(
        processing_job_id=card.processing_job_id,
        product_id=product_id,
        storage_key="quarantine/q.webp",
        content_sha256="a" * 64,
        mime_type="image/webp",
    )
    session.add(q_media)
    session.commit()
    webp_bytes = _make_image_bytes("WEBP")
    storage.objects[("autolisting-quarantine", "quarantine/q.webp")] = webp_bytes
    fetched_q = client.get(f"/api/v1/cards/{card.card_id}/media/{q_media.id}/content")
    assert fetched_q.status_code == 200 and fetched_q.content == webp_bytes

    # Отсутствующий объект в обоих бакетах → 404 MEDIA_NOT_FOUND
    storage.objects.clear()
    assert client.get(f"/api/v1/cards/{card.card_id}/media/{q_media.id}/content").status_code == 404
    assert client.get(f"/api/v1/cards/{card.card_id}/media/{uuid4()}/content").status_code == 404

    # Неожиданная ошибка S3 (500) пробрасывается дальше
    storage.fail_get_with = ClientError(
        {"Error": {"Code": "InternalError", "Message": "S3 down"}, "ResponseMetadata": {"HTTPStatusCode": 500}},
        "GetObject",
    )
    client_no_raise = TestClient(client.app, raise_server_exceptions=False)
    assert client_no_raise.get(f"/api/v1/cards/{card.card_id}/media/{q_media.id}/content").status_code == 500
