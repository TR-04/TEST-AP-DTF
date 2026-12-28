from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Mapping

import numpy as np
import tifffile
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .packing import MM_PER_INCH, SheetLayout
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


def _fitted_image(visual: Visual, placement) -> Image.Image:
    image = _oriented(_load_rgba(visual), placement.rotated)
    target_size = (placement.width_px, placement.height_px)
    if image.size != target_size:
        image = image.resize(target_size, Image.Resampling.LANCZOS)
    return image


def _preview_size(layout: SheetLayout, max_width: int, max_height: int) -> tuple[int, int, float]:
    scale = min(max_width / layout.width_px, max_height / layout.height_px, 1.0)
    width = max(1, int(round(layout.width_px * scale)))
    height = max(1, int(round(layout.height_px * scale)))
    return width, height, scale


def _retract(mask: Image.Image, retract_mm: float) -> Image.Image:
    radius_px = int(round(retract_mm / MM_PER_INCH * 300))
    if radius_px <= 0:
        return mask
    size = min(101, radius_px * 2 + 1)
    if size % 2 == 0:
        size += 1
    return mask.filter(ImageFilter.MinFilter(size))


def _white_mask(visual: Visual, image: Image.Image, rotated: bool = False) -> Image.Image:
    if visual.white_mode == "none":
        return Image.new("L", image.size, 0)
    if visual.white_path is not None and visual.white_mode == "full":
        with Image.open(visual.white_path) as mask:
            mask = _oriented(mask.convert("L"), rotated)
            if mask.size != image.size:
                mask = mask.resize(image.size, Image.Resampling.LANCZOS)
    else:
        alpha = image.getchannel("A")
        if visual.white_mode == "whites":
            rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
            light = np.min(rgb, axis=2) >= visual.white_threshold
            mask = Image.fromarray(np.where(light, np.asarray(alpha), 0).astype(np.uint8), "L")
        else:
            mask = alpha
    return _retract(mask, visual.retract_mm)


def _render_layers(
    layout: SheetLayout,
    visuals: Mapping[str, Visual],
) -> tuple[Image.Image, Image.Image]:
    sheet = Image.new("RGBA", (layout.width_px, layout.height_px), (0, 0, 0, 0))
    white_sheet = Image.new("L", sheet.size, 0)
    cache: dict[str, Image.Image] = {}

    for placement in layout.placements:
        visual = visuals[placement.visual_id]
        if placement.visual_id not in cache:
            cache[placement.visual_id] = _load_rgba(visual)
        image = _oriented(cache[placement.visual_id], placement.rotated)
        if image.size != (placement.width_px, placement.height_px):
            image = image.resize((placement.width_px, placement.height_px), Image.Resampling.LANCZOS)
        sheet.alpha_composite(image, (placement.x_px, placement.y_px))
        mask = _white_mask(visual, image, placement.rotated)
        region = white_sheet.crop(
            (
                placement.x_px,
                placement.y_px,
                placement.x_px + placement.width_px,
                placement.y_px + placement.height_px,
            )
        )
        white_sheet.paste(ImageChops.lighter(region, mask), (placement.x_px, placement.y_px))
    return sheet, white_sheet


def render_production(
    layout: SheetLayout,
    visuals: Mapping[str, Visual],
) -> tuple[Image.Image, Image.Image]:
    sheet, white = _render_layers(layout, visuals)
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

    for placement in layout.placements:
        visual = visuals[placement.visual_id]
        if placement.visual_id not in cache:
            cache[placement.visual_id] = _load_rgba(visual)
        image = _oriented(cache[placement.visual_id], placement.rotated)
        if image.size != (placement.width_px, placement.height_px):
            image = image.resize((placement.width_px, placement.height_px), Image.Resampling.LANCZOS)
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
    _, white = _render_layers(layout, visuals)
    width_px, height_px, _ = _preview_size(layout, max_width, max_height)
    return white.resize((width_px, height_px), Image.Resampling.LANCZOS)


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
