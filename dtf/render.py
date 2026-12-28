from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Mapping

import numpy as np
import tifffile
from PIL import Image, ImageDraw, ImageFont

from .packing import SheetLayout
from .storage import Visual

ICC_PROFILE_PATH = Path(__file__).parent / "profiles" / "CGATS001Compat-v2-micro.icc"


def read_icc_profile() -> bytes:
    return ICC_PROFILE_PATH.read_bytes()


def _load_rgba(visual: Visual) -> Image.Image:
    with Image.open(visual.path) as image:
        return image.convert("RGBA")


def _oriented(image: Image.Image, rotated: bool) -> Image.Image:
    if rotated:
        return image.transpose(Image.Transpose.ROTATE_90)
    return image


def _preview_size(layout: SheetLayout, max_width: int, max_height: int) -> tuple[int, int, float]:
    scale = min(max_width / layout.width_px, max_height / layout.height_px, 1.0)
    width = max(1, int(round(layout.width_px * scale)))
    height = max(1, int(round(layout.height_px * scale)))
    return width, height, scale


def render_production(
    layout: SheetLayout,
    visuals: Mapping[str, Visual],
) -> tuple[Image.Image, Image.Image]:
    sheet = Image.new("RGBA", (layout.width_px, layout.height_px), (0, 0, 0, 0))
    cache: dict[str, Image.Image] = {}

    for placement in layout.placements:
        if placement.visual_id not in cache:
            cache[placement.visual_id] = _load_rgba(visuals[placement.visual_id])
        image = _oriented(cache[placement.visual_id], placement.rotated)
        if image.size != (placement.width_px, placement.height_px):
            raise ValueError(f"Dimensions inattendues pour « {placement.name} ».")
        sheet.alpha_composite(image, (placement.x_px, placement.y_px))

    white = sheet.getchannel("A")
    background = Image.new("RGBA", sheet.size, (255, 255, 255, 255))
    background.alpha_composite(sheet)
    cmyk = background.convert("RGB").convert("CMYK")
    return cmyk, white


def render_preview(
    layout: SheetLayout,
    visuals: Mapping[str, Visual],
    max_width: int = 1600,
    max_height: int = 1200,
) -> Image.Image:
    width_px, height_px, scale = _preview_size(layout, max_width, max_height)
    preview = Image.new("RGB", (width_px, height_px), (241, 245, 249))
    cache: dict[str, Image.Image] = {}

    for index, placement in enumerate(layout.placements, start=1):
        if placement.visual_id not in cache:
            cache[placement.visual_id] = _load_rgba(visuals[placement.visual_id])
        image = _oriented(cache[placement.visual_id], placement.rotated)
        target_size = (
            max(1, int(round(placement.width_px * scale))),
            max(1, int(round(placement.height_px * scale))),
        )
        image = image.resize(target_size, Image.Resampling.LANCZOS)
        x_px = int(round(placement.x_px * scale))
        y_px = int(round(placement.y_px * scale))
        preview.paste(image, (x_px, y_px), image)

    draw = ImageDraw.Draw(preview)
    font = ImageFont.load_default()
    line_width = max(1, int(round(2 * scale)))
    for index, placement in enumerate(layout.placements, start=1):
        x_px = int(round(placement.x_px * scale))
        y_px = int(round(placement.y_px * scale))
        right_px = x_px + max(1, int(round(placement.width_px * scale)))
        bottom_px = y_px + max(1, int(round(placement.height_px * scale)))
        draw.rectangle((x_px, y_px, right_px, bottom_px), outline=(37, 99, 235), width=line_width)
        draw.text(
            (x_px + 4, y_px + 4),
            str(index),
            fill=(37, 99, 235),
            font=font,
            stroke_width=1,
            stroke_fill=(255, 255, 255),
        )
    return preview


def render_white_preview(
    layout: SheetLayout,
    visuals: Mapping[str, Visual],
    max_width: int = 1600,
    max_height: int = 1200,
) -> Image.Image:
    width_px, height_px, scale = _preview_size(layout, max_width, max_height)
    preview = Image.new("L", (width_px, height_px), 0)
    cache: dict[str, Image.Image] = {}

    for placement in layout.placements:
        if placement.visual_id not in cache:
            cache[placement.visual_id] = _load_rgba(visuals[placement.visual_id])
        image = _oriented(cache[placement.visual_id], placement.rotated)
        alpha = image.getchannel("A")
        target_size = (
            max(1, int(round(placement.width_px * scale))),
            max(1, int(round(placement.height_px * scale))),
        )
        alpha = alpha.resize(target_size, Image.Resampling.LANCZOS)
        x_px = int(round(placement.x_px * scale))
        y_px = int(round(placement.y_px * scale))
        preview.paste(alpha, (x_px, y_px))
    return preview


def export_tiff(cmyk: Image.Image, white: Image.Image, dpi: int, icc_profile: bytes) -> BytesIO:
    cmyk_array = np.asarray(cmyk, dtype=np.uint8)
    white_array = np.asarray(white, dtype=np.uint8)
    data = np.concatenate((cmyk_array, white_array[..., np.newaxis]), axis=2)
    buffer = BytesIO()
    tifffile.imwrite(
        buffer,
        data,
        photometric="separated",
        planarconfig="contig",
        compression="deflate",
        resolution=(dpi, dpi),
        resolutionunit="inch",
        iccprofile=icc_profile,
        metadata=None,
        software="TEST-AP-DTF",
    )
    buffer.seek(0)
    return buffer


def image_to_png(image: Image.Image) -> BytesIO:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer
