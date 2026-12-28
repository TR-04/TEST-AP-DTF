from __future__ import annotations

import base64
import math
from io import BytesIO
from typing import Any, Mapping

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from .packing import DPI, MAX_MEGAPIXELS, MM_PER_INCH

DEFAULT_HALFTONE = {
    "lpi": 30,
    "angle": 22.5,
    "intensity": 100,
    "minDotMm": 0.5,
    "minDotAction": "enlarge",
    "enabled": True,
}
DEFAULT_ENHANCE = {
    "brightness": 0,
    "contrast": 0,
    "saturation": 0,
    "sharpness": 0,
    "shadowLift": 0,
}
DEFAULT_EDGE_FADE = {
    "enabled": False,
    "widthPercent": 15,
    "left": True,
    "right": True,
    "top": False,
    "bottom": False,
}
DEFAULT_TRANSPARENCY = {
    "enabled": False,
    "cutoffPercent": 0,
    "gamma": 1,
    "whiteMatteStrength": 0,
}
DEFAULT_TEXTILE_KNOCKOUT = {
    "enabled": False,
    "strength": 100,
    "tolerancePercent": 12,
}


class ProcessingError(ValueError):
    pass


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ProcessingError(f"{name} doit être un groupe de réglages.")
    return value


def _number(value: Any, name: str, minimum: float, maximum: float, default: float) -> float:
    if value is None:
        value = default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ProcessingError(f"{name} doit être un nombre valide.")
    if value < minimum or value > maximum:
        raise ProcessingError(f"{name} doit être compris entre {minimum} et {maximum}.")
    return float(value)


def _boolean(value: Any, name: str, default: bool = False) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ProcessingError(f"{name} doit être un booléen.")
    return value


def _hex_color(value: Any) -> tuple[int, int, int]:
    if not isinstance(value, str) or not value.startswith("#") or len(value) != 7:
        raise ProcessingError("La couleur du textile doit être au format #RRGGBB.")
    try:
        return tuple(int(value[index : index + 2], 16) for index in (1, 3, 5))
    except ValueError as exc:
        raise ProcessingError("La couleur du textile doit être au format #RRGGBB.") from exc


def _settings(settings: Mapping[str, Any] | None) -> dict[str, Any]:
    data = dict(settings or {})
    raw_halftone = _mapping(data.get("halftone"), "Le tramage")
    width_cm = _number(data.get("widthCm"), "La largeur d’impression", 0.1, 60, 25)
    textile_color = data.get("textileColor", "#FFFFFF")
    remove_bg = _boolean(data.get("removeBg"), "Le retrait du fond")
    bg_tolerance = _number(data.get("bgTolerance"), "La tolérance du fond", 5, 80, 20)

    enhance = dict(DEFAULT_ENHANCE)
    enhance.update(_mapping(data.get("enhance"), "L’amélioration"))
    enhance_limits = {
        "brightness": (-50, 50),
        "contrast": (-50, 50),
        "saturation": (-50, 50),
        "sharpness": (0, 100),
        "shadowLift": (0, 100),
    }
    for key, (minimum, maximum) in enhance_limits.items():
        enhance[key] = _number(enhance.get(key), key, minimum, maximum, DEFAULT_ENHANCE[key])

    halftone = dict(DEFAULT_HALFTONE)
    halftone.update(raw_halftone)
    halftone["lpi"] = _number(halftone.get("lpi"), "La finesse LPI", 20, 45, 30)
    halftone["angle"] = _number(halftone.get("angle"), "L’angle de trame", 0, 45, 22.5)
    halftone["intensity"] = _number(halftone.get("intensity"), "L’intensité", 50, 150, 100)
    halftone["minDotMm"] = _number(halftone.get("minDotMm"), "La taille minimale des points", 0.2, 1, 0.5)
    if halftone.get("minDotAction") not in {"enlarge", "remove"}:
        raise ProcessingError("Le traitement des petits points doit être ‘enlarge’ ou ‘remove’.")
    halftone["enabled"] = _boolean(halftone.get("enabled"), "Le tramage", True)

    edge_fade = dict(DEFAULT_EDGE_FADE)
    edge_fade.update(_mapping(raw_halftone.get("edgeFade"), "Le fondu des bords"))
    edge_fade.update(_mapping(data.get("edgeFade"), "Le fondu des bords"))
    edge_fade["enabled"] = _boolean(edge_fade.get("enabled"), "Le fondu des bords")
    edge_fade["widthPercent"] = _number(edge_fade.get("widthPercent"), "La largeur du fondu", 1, 45, 15)
    for side in ("left", "right", "top", "bottom"):
        edge_fade[side] = _boolean(edge_fade.get(side), side, DEFAULT_EDGE_FADE[side])

    transparency = dict(DEFAULT_TRANSPARENCY)
    transparency.update(_mapping(raw_halftone.get("transparency"), "L’anti-haze"))
    transparency.update(_mapping(data.get("transparency"), "L’anti-haze"))
    transparency["enabled"] = _boolean(transparency.get("enabled"), "L’anti-haze")
    transparency["cutoffPercent"] = _number(
        transparency.get("cutoffPercent"), "Le nettoyage des opacités", 0, 25, 0
    )
    transparency["gamma"] = _number(transparency.get("gamma"), "Le gamma du fondu", 0.3, 3, 1)
    transparency["whiteMatteStrength"] = _number(
        transparency.get("whiteMatteStrength"), "La décontamination du blanc", 0, 100, 0
    )

    textile_knockout = dict(DEFAULT_TEXTILE_KNOCKOUT)
    textile_knockout.update(_mapping(raw_halftone.get("textileKnockout"), "L’évidement textile"))
    textile_knockout.update(_mapping(data.get("textileKnockout"), "L’évidement textile"))
    textile_knockout["enabled"] = _boolean(
        textile_knockout.get("enabled"), "L’évidement de la couleur du textile"
    )
    textile_knockout["strength"] = _number(
        textile_knockout.get("strength"), "La force de l’évidement", 0, 100, 100
    )
    textile_knockout["tolerancePercent"] = _number(
        textile_knockout.get("tolerancePercent"), "La tolérance de l’évidement", 0, 40, 12
    )

    return {
        "width_cm": width_cm,
        "textile_color": textile_color,
        "textile_rgb": _hex_color(textile_color),
        "remove_bg": remove_bg,
        "bg_tolerance": bg_tolerance,
        "enhance": enhance,
        "halftone": halftone,
        "white_retract_mm": _number(data.get("whiteRetractMm"), "La rétraction du blanc", 0, 0.5, 0.1),
        "edge_fade": edge_fade,
        "transparency": transparency,
        "textile_knockout": textile_knockout,
        "protection_mask": data.get("protectionMaskBase64"),
    }


def _resize(image: Image.Image, width_cm: float) -> Image.Image:
    image = ImageOps.exif_transpose(image).convert("RGBA")
    if image.width < 1 or image.height < 1:
        raise ProcessingError("La photo est vide.")
    width_px = max(1, int(round(width_cm * 10 / MM_PER_INCH * DPI)))
    height_px = max(1, int(round(image.height * width_px / image.width)))
    if width_px * height_px > MAX_MEGAPIXELS:
        raise ProcessingError(
            f"La photo dépasse {MAX_MEGAPIXELS / 1_000_000:.0f} mégapixels à cette taille."
        )
    if image.size != (width_px, height_px):
        image = image.resize((width_px, height_px), Image.Resampling.LANCZOS)
    return image


def _enhance(image: Image.Image, settings: Mapping[str, float]) -> Image.Image:
    alpha = image.getchannel("A")
    rgb = image.convert("RGB")
    rgb = ImageEnhance.Brightness(rgb).enhance(1 + settings["brightness"] / 100)
    rgb = ImageEnhance.Contrast(rgb).enhance(1 + settings["contrast"] / 100)
    rgb = ImageEnhance.Color(rgb).enhance(1 + settings["saturation"] / 100)
    if settings["sharpness"]:
        rgb = rgb.filter(
            ImageFilter.UnsharpMask(radius=2, percent=int(settings["sharpness"] * 2), threshold=3)
        )
    if settings["shadowLift"]:
        array = np.asarray(rgb, dtype=np.float32)
        lift = settings["shadowLift"] / 100
        array += (255 - array) * lift * (1 - array / 255)
        rgb = Image.fromarray(np.clip(array, 0, 255).astype(np.uint8), "RGB")
    rgb = rgb.convert("RGBA")
    rgb.putalpha(alpha)
    return rgb


def _background_alpha(image: Image.Image, tolerance: float) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]), axis=0)
    background = np.median(border, axis=0)
    distance = np.sqrt(np.sum((rgb - background) ** 2, axis=2))
    threshold = max(1.0, tolerance / 100 * 255 * math.sqrt(3))
    return np.clip((distance - threshold * 0.55) / (threshold * 0.45), 0, 1)


def _color_distance_alpha(
    image: Image.Image,
    color: tuple[int, int, int],
    tolerance_percent: float,
    strength: float,
) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    target = np.asarray(color, dtype=np.float32)
    distance = np.sqrt(np.sum((rgb - target) ** 2, axis=2))
    threshold = max(1.0, tolerance_percent / 100 * 255 * math.sqrt(3))
    removal = np.clip((threshold - distance) / threshold, 0, 1) * strength / 100
    return 1 - removal


def _edge_fade_alpha(image: Image.Image, settings: Mapping[str, Any]) -> np.ndarray:
    width, height = image.size
    alpha = np.ones((height, width), dtype=np.float32)
    if not any(settings[side] for side in ("left", "right", "top", "bottom")):
        return alpha
    x = np.arange(width, dtype=np.float32)[None, :]
    y = np.arange(height, dtype=np.float32)[:, None]
    horizontal_width = max(1.0, width * settings["widthPercent"] / 100)
    vertical_width = max(1.0, height * settings["widthPercent"] / 100)
    if settings["left"]:
        alpha *= np.clip(x / horizontal_width, 0, 1)
    if settings["right"]:
        alpha *= np.clip((width - 1 - x) / horizontal_width, 0, 1)
    if settings["top"]:
        alpha *= np.clip(y / vertical_width, 0, 1)
    if settings["bottom"]:
        alpha *= np.clip((height - 1 - y) / vertical_width, 0, 1)
    return alpha


def _protection_mask(value: Any, size: tuple[int, int]) -> np.ndarray | None:
    if not value:
        return None
    if not isinstance(value, str):
        raise ProcessingError("Le masque de protection est invalide.")
    if value.startswith("data:"):
        value = value.split(",", 1)[-1]
    try:
        data = base64.b64decode(value, validate=True)
        with Image.open(BytesIO(data)) as mask:
            mask = mask.convert("L").resize(size, Image.Resampling.LANCZOS)
            return np.asarray(mask, dtype=np.float32) / 255
    except Exception as exc:
        raise ProcessingError("Le masque de protection est invalide.") from exc


def _dot_mask(
    ink: np.ndarray,
    angle: float,
    cell_size: float,
    min_dot_px: float,
    action: str,
    y_offset: int = 0,
) -> np.ndarray:
    height, width = ink.shape
    y = np.arange(y_offset, y_offset + height, dtype=np.float32)[:, None]
    x = np.arange(width, dtype=np.float32)[None, :]
    radians = math.radians(angle)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    u = x * cosine + y * sine
    v = -x * sine + y * cosine
    du = (u + cell_size / 2) % cell_size - cell_size / 2
    dv = (v + cell_size / 2) % cell_size - cell_size / 2
    distance = np.sqrt(du * du + dv * dv)
    coverage = np.clip(ink / 255, 0, 1)
    radius = cell_size * np.sqrt(coverage / math.pi)
    radius = np.minimum(radius, cell_size * 0.72)
    if min_dot_px > 0:
        if action == "remove":
            radius = np.where(2 * radius < min_dot_px, 0, radius)
        else:
            radius = np.where(coverage > 0, np.maximum(radius, min_dot_px / 2), 0)
    return (distance <= radius) & (coverage > 0) & (radius > 0)


def _halftone(
    image: Image.Image,
    settings: Mapping[str, Any],
    protection: np.ndarray | None,
    preserve_white: bool = True,
) -> Image.Image:
    if not settings["enabled"]:
        return image.copy()
    cmyk = np.asarray(image.convert("RGB").convert("CMYK"), dtype=np.uint8)
    alpha = np.asarray(image.getchannel("A"), dtype=np.float32) / 255
    height, width = alpha.shape
    output_cmyk = np.zeros((height, width, 4), dtype=np.uint8)
    output_alpha = np.zeros((height, width), dtype=np.float32)
    cell_size = DPI / settings["lpi"]
    min_dot_px = settings["minDotMm"] / MM_PER_INCH * DPI
    intensity = settings["intensity"] / 100
    angles = (
        settings["angle"],
        settings["angle"] + 15,
        settings["angle"] + 75,
        settings["angle"] + 45,
    )
    chunk_height = 256
    for start in range(0, height, chunk_height):
        end = min(height, start + chunk_height)
        dot_any = np.zeros((end - start, width), dtype=bool)
        for channel, angle in enumerate(angles):
            ink = cmyk[start:end, :, channel].astype(np.float32) * intensity
            mask = _dot_mask(
                ink,
                angle % 180,
                cell_size,
                min_dot_px,
                settings["minDotAction"],
                y_offset=start,
            )
            output_cmyk[start:end, :, channel] = np.where(mask, 255, 0).astype(np.uint8)
            dot_any |= mask
        if preserve_white:
            white_pixels = np.max(cmyk[start:end], axis=2) == 0
            dot_any |= white_pixels
        output_alpha[start:end] = alpha[start:end] * dot_any
        if protection is not None:
            protected = protection[start:end] > 0.5
            chunk = output_cmyk[start:end]
            chunk[protected] = cmyk[start:end][protected]
            output_alpha[start:end][protected] = alpha[start:end][protected]
    output = Image.fromarray(output_cmyk, "CMYK").convert("RGB").convert("RGBA")
    output.putalpha(Image.fromarray(np.clip(output_alpha * 255, 0, 255).astype(np.uint8), "L"))
    return output


def _retract_white(white: Image.Image, retract_mm: float) -> Image.Image:
    radius_px = int(round(retract_mm / MM_PER_INCH * DPI))
    if radius_px <= 0:
        return white
    size = min(101, radius_px * 2 + 1)
    if size % 2 == 0:
        size += 1
    return white.filter(ImageFilter.MinFilter(size))


def process_image(image: Image.Image, settings: Mapping[str, Any] | None = None) -> dict[str, Any]:
    config = _settings(settings)
    resized = _resize(image, config["width_cm"])
    enhanced = _enhance(resized, config["enhance"])
    original_alpha = np.asarray(enhanced.getchannel("A"), dtype=np.float32) / 255
    alpha = original_alpha.copy()

    if config["remove_bg"]:
        alpha *= _background_alpha(enhanced, config["bg_tolerance"])
    knockout = config["textile_knockout"]
    if knockout["enabled"]:
        alpha *= _color_distance_alpha(
            enhanced,
            config["textile_rgb"],
            knockout["tolerancePercent"],
            knockout["strength"],
        )
    edge_fade = config["edge_fade"]
    if edge_fade["enabled"]:
        alpha *= _edge_fade_alpha(enhanced, edge_fade)

    transparency = config["transparency"]
    if transparency["enabled"]:
        cutoff = transparency["cutoffPercent"] / 100
        alpha = np.where(alpha < cutoff, 0, alpha)
        alpha = np.power(alpha, 1 / transparency["gamma"])
        if transparency["whiteMatteStrength"]:
            rgb = np.asarray(enhanced.convert("RGB"), dtype=np.float32)
            matte = transparency["whiteMatteStrength"] / 100
            safe_alpha = np.maximum(alpha, 0.05)[..., None]
            rgb = (rgb - 255 * (1 - alpha[..., None]) * matte) / safe_alpha
            enhanced = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
            enhanced.putalpha(Image.fromarray((alpha * 255).astype(np.uint8), "L"))

    prepared = enhanced.copy()
    prepared.putalpha(Image.fromarray((np.clip(alpha, 0, 1) * 255).astype(np.uint8), "L"))
    protection = _protection_mask(config["protection_mask"], prepared.size)
    preserve_white = transparency["enabled"]
    color = _halftone(prepared, config["halftone"], protection, preserve_white=preserve_white)
    white = _retract_white(color.getchannel("A"), config["white_retract_mm"])
    white_png = Image.eval(white, lambda value: 255 - value)

    visible_before = original_alpha > 0
    visible_after = np.asarray(color.getchannel("A")) > 0
    removed = visible_before & ~visible_after
    removed_percent = round(float(removed.sum() / max(1, visible_before.sum()) * 100), 1)
    coverage_percent = round(float(visible_after.sum() / max(1, visible_before.sum()) * 100), 1)
    removed_image = Image.new("RGBA", color.size, (255, 0, 255, 0))
    removed_image.putalpha(Image.fromarray((removed * 255).astype(np.uint8), "L"))

    return {
        "color": color,
        "white": white,
        "white_png": white_png,
        "before": enhanced,
        "prepared": prepared,
        "removed": removed_image,
        "width_px": color.width,
        "height_px": color.height,
        "coverage_percent": coverage_percent,
        "removed_percent": removed_percent,
        "settings": config,
        "protection": protection,
    }


def render_view(result: Mapping[str, Any], view: str, textile_color: str = "#FFFFFF") -> Image.Image:
    color = result["color"]
    if view in {"after", "transparent"}:
        if view == "after":
            background = Image.new("RGBA", color.size, _hex_color(textile_color) + (255,))
            background.alpha_composite(color)
            return background.convert("RGB")
        return color
    if view == "before":
        background = Image.new("RGBA", color.size, _hex_color(textile_color) + (255,))
        background.alpha_composite(result["before"])
        return background.convert("RGB")
    if view == "removed":
        return result["removed"]
    if view == "white":
        return result["white_png"].convert("RGB")
    if view == "comparison":
        before = render_view(result, "before", textile_color)
        after = render_view(result, "after", textile_color)
        comparison = Image.new("RGB", (color.width * 2, color.height), "white")
        comparison.paste(before, (0, 0))
        comparison.paste(after, (color.width, 0))
        return comparison
    raise ProcessingError("Vue de contrôle invalide.")


def make_test_sheet(result: Mapping[str, Any]) -> Image.Image:
    panels = [("Original", result["before"]), ("Plein", result["color"])]
    for lpi in (25, 30, 35):
        halftone = dict(result["settings"]["halftone"])
        halftone["lpi"] = lpi
        variant = _halftone(
            result["prepared"],
            halftone,
            result.get("protection"),
            preserve_white=False,
        )
        panels.append((f"{lpi} LPI", variant))

    label_height = 36
    gap = 16
    total_width = sum(image.width for _, image in panels) + gap * (len(panels) - 1)
    total_height = max(image.height for _, image in panels) + label_height
    if total_width * total_height > MAX_MEGAPIXELS:
        scale = math.sqrt(MAX_MEGAPIXELS / (total_width * total_height))
        panels = [
            (label, image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.Resampling.LANCZOS))
            for label, image in panels
        ]
        total_width = sum(image.width for _, image in panels) + gap * (len(panels) - 1)
        total_height = max(image.height for _, image in panels) + label_height

    sheet = Image.new("RGB", (total_width, total_height), "white")
    draw = ImageDraw.Draw(sheet)
    x = 0
    for label, image in panels:
        draw.text((x + 8, 10), label, fill="black")
        if image.mode == "RGBA":
            background = Image.new("RGBA", image.size, (238, 242, 247, 255))
            background.alpha_composite(image)
            image = background.convert("RGB")
        sheet.paste(image, (x, label_height))
        x += image.width + gap
    return sheet
