from io import BytesIO

import pytest
from PIL import Image

from app import app


@pytest.fixture
def client():
    return app.test_client()


def png_bytes():
    image = Image.new("RGB", (80, 40), "white")
    for x in range(20, 60):
        for y in range(10, 30):
            image.putpixel((x, y), (220, 30, 40))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload_photo(client):
    response = client.post(
        "/api/photos",
        data={"photo": (BytesIO(png_bytes()), "photo.png")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    return response.get_json()


def payload(photo):
    return {
        "cloud_storage_path": photo["cloud_storage_path"],
        "widthCm": 5,
        "textileColor": "#FFFFFF",
        "removeBg": True,
        "bgTolerance": 20,
        "enhance": {"brightness": 0, "contrast": 0, "saturation": 0, "sharpness": 0, "shadowLift": 0},
        "halftone": {
            "lpi": 30,
            "angle": 22.5,
            "intensity": 100,
            "minDotMm": 0.5,
            "minDotAction": "enlarge",
        },
        "whiteRetractMm": 0.1,
    }


def test_photo_processing_export_and_bank_flow(client):
    photo = upload_photo(client)
    response = client.post("/api/process/preview", json=payload(photo))
    assert response.status_code == 200
    preview = response.get_json()
    assert preview["widthPx"] == 591
    assert preview["heightPx"] == 296
    assert preview["testSheetUrl"] is None

    for view in ("after", "transparent", "removed", "comparison", "white"):
        assert client.get(f"/api/processed/{preview['id']}/view/{view}").status_code == 200

    response = client.post("/api/process/export", json={**payload(photo), "generateTestSheet": True})
    assert response.status_code == 200
    exported = response.get_json()
    for key in ("colorUrl", "whiteUrl", "testSheetUrl"):
        download = client.get(exported[key])
        assert download.status_code == 200
        assert download.content_type == "image/png"
        assert download.data.startswith(b"\x89PNG")

    response = client.post(f"/api/processed/{exported['id']}/bank")
    assert response.status_code == 201
    visual = response.get_json()
    assert visual["locked_size"] is True
    assert visual["white_mode"] == "none"
    assert visual["white_threshold"] == 230
    assert visual["retract_mm"] == pytest.approx(0.1)
    assert visual["cloud_storage_path"] == visual["id"]
    assert visual["width_cm"] == pytest.approx(5, abs=0.01)

    response = client.post(
        "/api/planche",
        json={
            "visuals": [{"id": visual["id"], "copies": 1, "white_mode": "full", "retract_mm": 0.1}],
            "width_cm": 10,
            "spacing_mm": 0,
            "margin_mm": 0,
            "allow_rotation": False,
        },
    )
    assert response.status_code == 201
    sheet = response.get_json()
    assert client.get(sheet["preview_url"]).status_code == 200
    assert client.get(sheet["white_url"]).status_code == 200
    assert client.get(sheet["export_url"]).status_code == 200


def test_reference_sheet_payload(client):
    response = client.post(
        "/api/visuals",
        data={"files": [(BytesIO(png_bytes()), "reference.png")]},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    visual = response.get_json()["visuals"][0]

    response = client.post(
        "/api/sheet/export",
        json={
            "items": [
                {
                    "id": "client-side-id",
                    "cloud_storage_path": visual["cloud_storage_path"],
                    "sourceWidth": visual["width_px"],
                    "sourceHeight": visual["height_px"],
                    "widthCm": 2,
                    "quantity": 1,
                    "whiteMode": "none",
                    "whiteThreshold": 230,
                    "retractMm": 0.1,
                    "lockedSize": False,
                }
            ],
            "settings": {"widthCm": 5, "gapMm": 0, "marginMm": 0, "rotate": False},
        },
    )
    assert response.status_code == 201
    exported = response.get_json()
    assert exported["hasSpot"] is False
    assert exported["widthPx"] > 0
    assert exported["heightPx"] > 0
    assert client.get(exported["downloadUrl"]).status_code == 200
    assert client.get(exported["previewUrl"]).status_code == 200
    assert client.get(exported["whitePreviewUrl"]).status_code == 200


def test_processed_photo_can_be_exported_directly_to_sheet(client):
    photo = upload_photo(client)
    response = client.post("/api/process/export", json=payload(photo))
    assert response.status_code == 200
    processed = response.get_json()

    response = client.post(
        "/api/sheet/export",
        json={
            "items": [
                {
                    "id": "prepared-photo",
                    "cloud_storage_path": processed["colorCloudStoragePath"],
                    "sourceWidth": processed["widthPx"],
                    "sourceHeight": processed["heightPx"],
                    "widthCm": 5,
                    "quantity": 1,
                    "whiteMode": "full",
                    "whiteThreshold": 230,
                    "retractMm": 0.1,
                    "lockedSize": True,
                }
            ],
            "settings": {"widthCm": 10, "gapMm": 0, "marginMm": 0, "rotate": False},
        },
    )
    assert response.status_code == 201
    exported = response.get_json()
    assert exported["hasSpot"] is True
    assert client.get(exported["downloadUrl"]).status_code == 200


def test_processing_rejects_invalid_photo_and_view(client):
    response = client.post("/api/process/preview", json={"cloud_storage_path": "missing"})
    assert response.status_code == 400

    photo = upload_photo(client)
    response = client.post("/api/process/preview", json=payload(photo))
    assert response.status_code == 200
    photo_id = response.get_json()["id"]
    assert client.get(f"/api/processed/{photo_id}/view/invalid").status_code == 400
    assert client.get(f"/api/processed/{photo_id}/test-sheet").status_code == 404
