from __future__ import annotations

import atexit
import os
from dataclasses import replace
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file, url_for
from PIL import Image

from dtf.packing import LayoutError, compute_layout, px_to_mm
from dtf.processing import ProcessingError, process_image, render_view
from dtf.render import (
    export_tiff,
    image_to_png,
    read_icc_profile,
    render_preview,
    render_production,
    render_white_preview,
)
from dtf.storage import MAX_FILE_SIZE, VisualStore

app = Flask(__name__)
store = VisualStore()
atexit.register(store.cleanup)


def error_response(message: str, status: int = 400):
    return jsonify({"error": message}), status


def visual_to_dict(visual) -> dict:
    return {
        "id": visual.id,
        "cloud_storage_path": visual.id,
        "name": visual.name,
        "width_px": visual.width_px,
        "height_px": visual.height_px,
        "width_mm": round(px_to_mm(visual.width_px), 2),
        "height_mm": round(px_to_mm(visual.height_px), 2),
        "format": visual.format,
        "size_bytes": visual.size_bytes,
        "thumbnail_url": f"/api/visuals/{visual.id}/thumbnail",
        "width_cm": visual.width_cm,
        "locked_size": visual.locked_size,
        "white_mode": visual.white_mode,
        "white_threshold": visual.white_threshold,
        "retract_mm": visual.retract_mm,
    }


def photo_to_dict(visual) -> dict:
    return {
        "id": visual.id,
        "name": visual.name,
        "width": visual.width_px,
        "height": visual.height_px,
        "previewUrl": f"/api/visuals/{visual.id}/thumbnail",
        "cloud_storage_path": visual.id,
    }


def get_visual_or_error(visual_id: str):
    try:
        return store.get_visual(visual_id)
    except KeyError:
        return None


def get_sheet_or_error(sheet_id: str):
    try:
        return store.get_sheet(sheet_id)
    except KeyError:
        return None


def get_visual_for_sheet(visual_id: str):
    visual = get_visual_or_error(visual_id)
    if visual is not None:
        return visual
    try:
        return store.get_processed_visual(visual_id)
    except KeyError:
        return None


def get_processed_or_error(photo_id: str):
    try:
        return store.get_processed(photo_id)
    except KeyError:
        return None


def visuals_for_layout(sheet):
    visuals = {}
    for placement in sheet.layout.placements:
        if placement.visual_id not in visuals:
            visual = get_visual_for_sheet(placement.visual_id)
            if visual is None:
                raise KeyError("Un visuel de la planche est introuvable.")
            options = sheet.options.get(placement.visual_id, {})
            visuals[placement.visual_id] = replace(visual, **options) if options else visual
    return visuals


def _number(value: Any, name: str, minimum: float, maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} doit être un nombre valide.")
    if value < minimum or (maximum is not None and value > maximum):
        suffix = f" et {maximum}" if maximum is not None else ""
        raise ValueError(f"{name} doit être supérieur ou égal à {minimum}{suffix}.")
    return float(value)


def _visual_options(visual, selection: dict) -> dict[str, Any]:
    options = {}
    width_value = selection.get("width_cm", selection.get("widthCm"))
    if width_value is not None:
        options["width_cm"] = _number(width_value, "La largeur du visuel", 0.1, 200)
    locked_value = selection.get("locked_size", selection.get("lockedSize"))
    if locked_value is not None:
        if not isinstance(locked_value, bool):
            raise ValueError("Le blocage de la taille doit être un booléen.")
        options["locked_size"] = locked_value
    white_mode = selection.get("white_mode", selection.get("whiteMode"))
    if white_mode is not None:
        if white_mode not in {"none", "full", "whites"}:
            raise ValueError("Le mode de blanc doit être ‘none’, ‘full’ ou ‘whites’.")
        options["white_mode"] = white_mode
    threshold = selection.get("white_threshold", selection.get("whiteThreshold"))
    if threshold is not None:
        if isinstance(threshold, bool) or not isinstance(threshold, int) or not 150 <= threshold <= 255:
            raise ValueError("Le seuil du blanc doit être un entier entre 150 et 255.")
        options["white_threshold"] = threshold
    retract = selection.get("retract_mm", selection.get("retractMm"))
    if retract is not None:
        options["retract_mm"] = _number(retract, "La rétraction du blanc", 0, 1)
    return options


def build_sheet(data: dict) -> object:
    if not isinstance(data, dict):
        raise ValueError("Requête JSON invalide.")
    selections = data.get("visuals", data.get("items"))
    if not isinstance(selections, list) or not selections:
        raise ValueError("Sélectionnez au moins un visuel pour composer la planche.")

    settings = data.get("settings", data)
    if not isinstance(settings, dict):
        raise ValueError("Les réglages de la planche sont invalides.")
    selected_visuals = []
    copies = {}
    options_by_visual = {}
    seen = set()
    for selection in selections:
        if isinstance(selection, str):
            visual_id = selection
            count = 1
            selection = {}
        elif isinstance(selection, dict):
            visual_id = selection.get(
                "cloud_storage_path", selection.get("visual_id", selection.get("id"))
            )
            count = selection.get("copies", selection.get("quantity", 1))
        else:
            raise ValueError("Sélection de visuel invalide.")
        if not isinstance(visual_id, str) or not visual_id:
            raise ValueError("Identifiant de visuel invalide.")
        if visual_id in seen:
            raise ValueError("Un même visuel ne peut pas être sélectionné plusieurs fois.")
        visual = get_visual_for_sheet(visual_id)
        if visual is None:
            raise ValueError(f"Visuel introuvable : {visual_id}.")
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValueError(f"Le nombre d’exemplaires de « {visual.name} » doit être un nombre entier.")
        seen.add(visual_id)
        options = _visual_options(visual, selection)
        selected_visuals.append(replace(visual.info(), **options))
        copies[visual_id] = count
        options_by_visual[visual_id] = options

    width_cm = _number(settings.get("width_cm", settings.get("widthCm", 58)), "La largeur utile", 0.1, 120)
    spacing_mm = _number(
        settings.get("spacing_mm", settings.get("gapMm", 10)), "La distance entre visuels", 0, 50
    )
    margin_mm = _number(settings.get("margin_mm", settings.get("marginMm", 10)), "La marge extérieure", 0, 50)
    allow_rotation = settings.get("allow_rotation", settings.get("rotate", False))
    if not isinstance(allow_rotation, bool):
        raise ValueError("Le réglage de rotation doit être un booléen.")

    layout = compute_layout(
        selected_visuals,
        copies,
        width_cm=width_cm,
        spacing_mm=spacing_mm,
        margin_mm=margin_mm,
        allow_rotation=allow_rotation,
    )
    return store.save_sheet(layout, options_by_visual)


def sheet_response(sheet) -> dict:
    return {
        "sheet_id": sheet.id,
        "sheet": sheet.layout.to_dict(),
        "preview_url": f"/api/planche/{sheet.id}/preview",
        "white_url": f"/api/planche/{sheet.id}/white",
        "export_url": f"/api/planche/{sheet.id}/export",
    }


def process_request(data: dict, generate_test_sheet: bool = False):
    if not isinstance(data, dict):
        raise ValueError("Requête JSON invalide.")
    visual_id = data.get("cloud_storage_path", data.get("visual_id", data.get("id")))
    if not isinstance(visual_id, str) or not visual_id:
        raise ValueError("Photo introuvable.")
    visual = get_visual_or_error(visual_id)
    if visual is None:
        raise ValueError("Photo introuvable.")
    with Image.open(visual.path) as image:
        result = process_image(image, data)
    return store.save_processed(result, generate_test_sheet=generate_test_sheet)


def processed_response(processed) -> dict:
    return {
        "id": processed.id,
        "transparentUrl": url_for("processed_file", photo_id=processed.id, asset="color"),
        "colorUrl": url_for("processed_file", photo_id=processed.id, asset="color"),
        "whiteUrl": url_for("processed_file", photo_id=processed.id, asset="white"),
        "beforeUrl": url_for("processed_file", photo_id=processed.id, asset="before"),
        "removedUrl": url_for("processed_file", photo_id=processed.id, asset="removed"),
        "testSheetUrl": (
            url_for("processed_file", photo_id=processed.id, asset="test-sheet")
            if processed.test_sheet_path is not None
            else None
        ),
        "coveragePercent": processed.coverage_percent,
        "removedPercent": processed.removed_percent,
        "widthPx": processed.width_px,
        "heightPx": processed.height_px,
        "heightCm": round(processed.height_px / 300 * 2.54, 2),
        "colorCloudStoragePath": processed.id,
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/api/visuals")
def list_visuals():
    return jsonify({"visuals": [visual_to_dict(visual) for visual in store.list_visuals()]})


@app.post("/api/visuals")
def upload_visuals():
    files = request.files.getlist("files")
    if not files:
        return error_response("Sélectionnez au moins une image à importer.")
    if len(files) > 20:
        return error_response("Importez au maximum 20 images à la fois.")

    visuals = []
    errors = []
    for file in files:
        if not file.filename:
            continue
        data = file.read(MAX_FILE_SIZE + 1)
        try:
            visual = store.add_upload(file.filename, data)
        except ValueError as exc:
            errors.append({"name": file.filename, "error": str(exc)})
        else:
            visuals.append(visual_to_dict(visual))

    if not visuals and errors:
        message = " ".join(f"{item['name']} : {item['error']}" for item in errors)
        return jsonify({"error": message, "visuals": [], "errors": errors}), 400
    return jsonify({"visuals": visuals, "errors": errors}), 201


@app.post("/api/photos")
def upload_photo():
    file = request.files.get("photo") or request.files.get("file")
    if file is None and request.files.getlist("files"):
        file = request.files.getlist("files")[0]
    if file is None or not file.filename:
        return error_response("Sélectionnez une photo à préparer.")
    try:
        visual = store.add_upload(file.filename, file.read(MAX_FILE_SIZE + 1), in_bank=False, white_mode="none")
    except ValueError as exc:
        return error_response(str(exc))
    return jsonify(photo_to_dict(visual)), 201


@app.delete("/api/visuals/<visual_id>")
def delete_visual(visual_id: str):
    if get_visual_or_error(visual_id) is None:
        return error_response("Visuel introuvable.", 404)
    store.delete_visual(visual_id)
    return "", 204


@app.get("/api/visuals/<visual_id>/thumbnail")
def visual_thumbnail(visual_id: str):
    visual = get_visual_or_error(visual_id)
    if visual is None:
        return error_response("Visuel introuvable.", 404)
    with Image.open(visual.path) as image:
        image = image.convert("RGBA")
        image.thumbnail((512, 512), Image.Resampling.LANCZOS)
        return send_file(image_to_png(image), mimetype="image/png")


@app.post("/api/process/init")
def process_init():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("Requête JSON invalide.")
    visual_id = data.get("cloud_storage_path", data.get("visual_id", data.get("id")))
    visual = get_visual_or_error(visual_id) if isinstance(visual_id, str) else None
    if visual is None:
        return error_response("Photo introuvable.", 404)
    return jsonify(photo_to_dict(visual))


@app.post("/api/process/preview")
def process_preview():
    try:
        processed = process_request(request.get_json(silent=True))
    except (ValueError, ProcessingError) as exc:
        return error_response(str(exc))
    response = processed_response(processed)
    data = request.get_json(silent=True) or {}
    if data.get("view"):
        response["url"] = url_for("processed_view", photo_id=processed.id, view=data["view"])
    return jsonify(response)


@app.post("/api/process/export")
def process_export():
    data = request.get_json(silent=True)
    generate = data.get("generateTestSheet", True) if isinstance(data, dict) else True
    if not isinstance(generate, bool):
        return error_response("La génération de la planche de test doit être un booléen.")
    try:
        processed = process_request(data, generate_test_sheet=generate)
    except (ValueError, ProcessingError) as exc:
        return error_response(str(exc))
    return jsonify(processed_response(processed))


@app.get("/api/processed/<photo_id>/<asset>")
def processed_file(photo_id: str, asset: str):
    processed = get_processed_or_error(photo_id)
    if processed is None:
        return error_response("Photo traitée introuvable.", 404)
    paths = {
        "color": processed.color_path,
        "white": processed.white_path,
        "white-mask": processed.white_mask_path,
        "before": processed.before_path,
        "removed": processed.removed_path,
        "test-sheet": processed.test_sheet_path,
    }
    path = paths.get(asset)
    if path is None or not path.exists():
        return error_response("Fichier introuvable.", 404)
    return send_file(path, mimetype="image/png")


@app.get("/api/processed/<photo_id>/view/<view>")
def processed_view(photo_id: str, view: str):
    processed = get_processed_or_error(photo_id)
    if processed is None:
        return error_response("Photo traitée introuvable.", 404)
    try:
        image = render_view(processed.result, view, processed.result["settings"]["textile_color"])
    except (ValueError, ProcessingError) as exc:
        return error_response(str(exc))
    return send_file(image_to_png(image), mimetype="image/png")


@app.post("/api/processed/<photo_id>/bank")
def processed_to_bank(photo_id: str):
    if get_processed_or_error(photo_id) is None:
        return error_response("Photo traitée introuvable.", 404)
    return jsonify(visual_to_dict(store.add_processed_to_bank(photo_id))), 201


@app.post("/api/planche")
def create_sheet():
    try:
        sheet = build_sheet(request.get_json(silent=True))
    except (ValueError, LayoutError) as exc:
        return error_response(str(exc))
    return jsonify(sheet_response(sheet)), 201


@app.post("/api/sheet/export")
def create_sheet_export():
    try:
        sheet = build_sheet(request.get_json(silent=True))
        visuals = visuals_for_layout(sheet)
        cmyk, white = render_production(sheet.layout, visuals)
        buffer = export_tiff(cmyk, white, sheet.layout.dpi, read_icc_profile())
    except (ValueError, LayoutError, KeyError) as exc:
        return error_response(str(exc))
    has_spot = any(visual.white_mode != "none" for visual in visuals.values())
    return jsonify(
        {
            "sheet_id": sheet.id,
            "downloadUrl": f"/api/planche/{sheet.id}/export",
            "previewUrl": f"/api/planche/{sheet.id}/preview",
            "whitePreviewUrl": f"/api/planche/{sheet.id}/white",
            "widthPx": sheet.layout.width_px,
            "heightPx": sheet.layout.height_px,
            "hasSpot": has_spot,
            "bytes": len(buffer.getvalue()),
            "warnings": [],
        }
    ), 201


@app.get("/api/planche/<sheet_id>/preview")
def sheet_preview(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet)
    except KeyError as exc:
        return error_response(str(exc), 404)
    return send_file(image_to_png(render_preview(sheet.layout, visuals)), mimetype="image/png")


@app.get("/api/planche/<sheet_id>/white")
def sheet_white(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet)
    except KeyError as exc:
        return error_response(str(exc), 404)
    return send_file(image_to_png(render_white_preview(sheet.layout, visuals)), mimetype="image/png")


@app.get("/api/planche/<sheet_id>/export")
def sheet_export(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet)
        cmyk, white = render_production(sheet.layout, visuals)
    except KeyError as exc:
        return error_response(str(exc), 404)
    buffer = export_tiff(cmyk, white, sheet.layout.dpi, read_icc_profile())
    return send_file(
        buffer,
        mimetype="image/tiff",
        as_attachment=True,
        download_name=f"planche-dtf-{sheet.id[:8]}-300dpi.tif",
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
