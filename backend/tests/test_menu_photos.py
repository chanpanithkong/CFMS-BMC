"""Pictures of menu items: uploaded by the menu manager, shown on the tills."""
from io import BytesIO

from PIL import Image
import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _own_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "files"))
    # No file server in tests; the local copy is enough
    monkeypatch.setattr(settings, "MINIO_ENDPOINT", "127.0.0.1:1")


def _picture(size=(1200, 1600), kind="JPEG", mode="RGB", **extra) -> bytes:
    out = BytesIO()
    Image.new(mode, size, "red" if mode == "RGB" else (0, 0, 0, 0)).save(out, kind, **extra)
    return out.getvalue()


async def _upload(api, item, raw, who="menu", **kw):
    return await api.call("POST", f"/menu-items/{item['id']}/photo", who, files={"file": ("cake.jpg", raw)}, **kw)


async def test_photo_is_shown_replaced_and_removed(api):
    cake = await api.item("MNU-CAKE")
    exif = Image.Exif()
    exif[0x010E] = "SECRET PLACE"
    first = (await _upload(api, cake, _picture(exif=exif)))["photo"]
    menu = await api.get("/menu/catalog?channel=takeaway", "server")
    assert next(i for i in menu if i["id"] == cake["id"])["photo"] == first
    # A page asks for a picture without a sign-in
    shown = await api.client.get(f"/api/v1/menu-photos/{first}")
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/webp" and "immutable" in shown.headers["cache-control"]
    assert b"SECRET" not in shown.content
    picture = Image.open(BytesIO(shown.content))
    assert (picture.format, picture.size) == ("WEBP", (640, 480))

    second = (await _upload(api, cake, _picture(kind="PNG", mode="RGBA")))["photo"]
    assert second != first and (await api.client.get(f"/api/v1/menu-photos/{first}")).status_code == 404
    see_through = Image.open(BytesIO((await api.client.get(f"/api/v1/menu-photos/{second}")).content)).convert("RGB")
    assert min(see_through.getpixel((5, 5))) > 250
    assert (await api.call("DELETE", f"/menu-items/{cake['id']}/photo", "menu"))["photo"] is None
    assert (await api.client.get(f"/api/v1/menu-photos/{second}")).status_code == 404


async def test_only_real_pictures_from_the_menu_manager(api, monkeypatch):
    cake = await api.item("MNU-CAKE")
    for raw in (b"", b"<svg onload=alert(1)>", b"\xff\xd8\xff broken", _picture()[:300]):
        await _upload(api, cake, raw, status=422, code="INVALID_PHOTO")
    await _upload(api, cake, _picture(), who="cashier", status=403, code="PERMISSION_DENIED")
    monkeypatch.setattr("app.services.menu_photos.MAX_PIXELS", 1000)
    await _upload(api, cake, _picture(), status=413, code="PHOTO_TOO_LARGE")
    for name in ("..%2F..%2Fetc%2Fpasswd", "A" * 32, "0" * 31):
        assert (await api.client.get(f"/api/v1/menu-photos/{name}")).status_code == 404
