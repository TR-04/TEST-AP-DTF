from io import BytesIO

import pytest
import tifffile
from PIL import Image

from app import app


@pytest.fixture
def client():
    return app.test_client()


def png_bytes(color=(255, 0, 0, 255), size=(40, 20)):
    image = Image.new("RGBA", size, color)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload_visual(client, name="rouge.png"):
    response = client.post(
        "/api/visuals",
        data={"files": [(BytesIO(png_bytes()), name)]},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    return response.get_json()["visuals"][0]


def test_upload_preview_and_export(client):
    visual = upload_visual(client)
    assert visual["width_px"] == 40
    assert visual["height_px"] == 20

    thumbnail = client.get(visual["thumbnail_url"])
    assert thumbnail.status_code == 200
    assert thumbnail.content_type == "image/png"

    response = client.post(
        "/api/planche",
        json={
            "visuals": [{"id": visual["id"], "copies": 2}],
            "width_cm": 2,
            "spacing_mm": 0,
            "margin_mm": 0,
            "allow_rotation": False,
        },
    )
    assert response.status_code == 201
    data = response.get_json()
    assert data["sheet"]["copies"] == 2
    assert data["sheet"]["dpi"] == 300

    preview = client.get(data["preview_url"])
    assert preview.status_code == 200
    assert preview.content_type == "image/png"

    white = client.get(data["white_url"])
    assert white.status_code == 200
    assert white.content_type == "image/png"

    exported = client.get(data["export_url"])
    assert exported.status_code == 200
    assert exported.content_type == "image/tiff"
    with tifffile.TiffFile(BytesIO(exported.data)) as tiff:
        page = tiff.pages[0]
        assert page.samplesperpixel == 5
        assert page.tags["XResolution"].value[0] == 300
        assert page.tags.get(34675) is not None
        array = page.asarray()
        assert array.shape[-1] == 5
        assert array[..., 4].max() == 255


def test_invalid_image_is_rejected(client):
    response = client.post(
        "/api/visuals",
        data={"files": [(BytesIO(b"not an image"), "bad.png")]},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "error" in response.get_json()
