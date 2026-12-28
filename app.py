from __future__ import annotations

import atexit
import os

from flask import Flask, jsonify, render_template, request, send_file
from PIL import Image

from dtf.packing import LayoutError, compute_layout, px_to_mm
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
        "name": visual.name,
        "width_px": visual.width_px,
        "height_px": visual.height_px,
        "width_mm": round(px_to_mm(visual.width_px), 2),
        "height_mm": round(px_to_mm(visual.height_px), 2),
        "format": visual.format,
        "size_bytes": visual.size_bytes,
        "thumbnail_url": f"/api/visuals/{visual.id}/thumbnail",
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


def visuals_for_layout(layout) -> dict:
    visuals = {}
    for placement in layout.placements:
        if placement.visual_id not in visuals:
            visual = get_visual_or_error(placement.visual_id)
            if visual is None:
                raise KeyError("Un visuel de la planche est introuvable.")
            visuals[placement.visual_id] = visual
    return visuals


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


@app.post("/api/planche")
def create_sheet():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("Requête JSON invalide.")

    selections = data.get("visuals")
    if not isinstance(selections, list) or not selections:
        return error_response("Sélectionnez au moins un visuel pour composer la planche.")

    selected_visuals = []
    copies = {}
    seen = set()
    for selection in selections:
        if isinstance(selection, str):
            visual_id = selection
            count = 1
        elif isinstance(selection, dict):
            visual_id = selection.get("id")
            count = selection.get("copies", 1)
        else:
            return error_response("Sélection de visuel invalide.")
        if not isinstance(visual_id, str) or not visual_id:
            return error_response("Identifiant de visuel invalide.")
        if visual_id in seen:
            return error_response("Un même visuel ne peut pas être sélectionné plusieurs fois.")
        visual = get_visual_or_error(visual_id)
        if visual is None:
            return error_response(f"Visuel introuvable : {visual_id}.")
        if isinstance(count, bool) or not isinstance(count, int):
            return error_response(f"Le nombre d’exemplaires de « {visual.name} » doit être un nombre entier.")
        seen.add(visual_id)
        selected_visuals.append(visual.info())
        copies[visual_id] = count

    try:
        width_cm = float(data.get("width_cm", 58))
        spacing_mm = float(data.get("spacing_mm", 10))
        margin_mm = float(data.get("margin_mm", 10))
    except (TypeError, ValueError):
        return error_response("Les réglages de la planche doivent être des nombres valides.")
    allow_rotation = data.get("allow_rotation", False)
    if not isinstance(allow_rotation, bool):
        return error_response("Le réglage de rotation doit être un booléen.")

    try:
        layout = compute_layout(
            selected_visuals,
            copies,
            width_cm=width_cm,
            spacing_mm=spacing_mm,
            margin_mm=margin_mm,
            allow_rotation=allow_rotation,
        )
    except LayoutError as exc:
        return error_response(str(exc))

    sheet = store.save_sheet(layout)
    return jsonify(
        {
            "sheet_id": sheet.id,
            "sheet": layout.to_dict(),
            "preview_url": f"/api/planche/{sheet.id}/preview",
            "white_url": f"/api/planche/{sheet.id}/white",
            "export_url": f"/api/planche/{sheet.id}/export",
        }
    ), 201


@app.get("/api/planche/<sheet_id>/preview")
def sheet_preview(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet.layout)
    except KeyError as exc:
        return error_response(str(exc), 404)
    return send_file(image_to_png(render_preview(sheet.layout, visuals)), mimetype="image/png")


@app.get("/api/planche/<sheet_id>/white")
def sheet_white(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet.layout)
    except KeyError as exc:
        return error_response(str(exc), 404)
    return send_file(image_to_png(render_white_preview(sheet.layout, visuals)), mimetype="image/png")


@app.get("/api/planche/<sheet_id>/export")
def sheet_export(sheet_id: str):
    sheet = get_sheet_or_error(sheet_id)
    if sheet is None:
        return error_response("Planche introuvable.", 404)
    try:
        visuals = visuals_for_layout(sheet.layout)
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
