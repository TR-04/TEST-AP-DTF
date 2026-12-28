from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence

DPI = 300
MAX_COPIES = 200
MAX_MEGAPIXELS = 100_000_000
MM_PER_INCH = 25.4


class LayoutError(ValueError):
    pass


@dataclass(frozen=True)
class VisualInfo:
    id: str
    name: str
    width_px: int
    height_px: int
    width_cm: float | None = None
    locked_size: bool = False
    white_mode: str = "full"
    white_threshold: int = 230
    retract_mm: float = 0.0


@dataclass(frozen=True)
class Placement:
    visual_id: str
    name: str
    copy_index: int
    x_px: int
    y_px: int
    width_px: int
    height_px: int
    rotated: bool


@dataclass(frozen=True)
class SheetLayout:
    width_px: int
    height_px: int
    width_mm: float
    height_mm: float
    dpi: int
    placements: tuple[Placement, ...]

    def to_dict(self) -> dict:
        return {
            "width_px": self.width_px,
            "height_px": self.height_px,
            "width_mm": round(self.width_mm, 2),
            "height_mm": round(self.height_mm, 2),
            "dpi": self.dpi,
            "megapixels": round(self.width_px * self.height_px / 1_000_000, 2),
            "copies": len(self.placements),
            "placements": [
                {
                    "visual_id": placement.visual_id,
                    "name": placement.name,
                    "copy_index": placement.copy_index,
                    "x_px": placement.x_px,
                    "y_px": placement.y_px,
                    "width_px": placement.width_px,
                    "height_px": placement.height_px,
                    "rotated": placement.rotated,
                }
                for placement in self.placements
            ],
        }


def mm_to_px(value_mm: float) -> int:
    return int(round(value_mm / MM_PER_INCH * DPI))


def px_to_mm(value_px: int) -> float:
    return value_px / DPI * MM_PER_INCH


def _dimensions(visual: VisualInfo) -> tuple[int, int]:
    if visual.locked_size or visual.width_cm is None:
        return visual.width_px, visual.height_px
    if not math.isfinite(visual.width_cm) or visual.width_cm <= 0:
        raise LayoutError(f"La largeur de « {visual.name} » doit être supérieure à 0 cm.")
    width_px = mm_to_px(visual.width_cm * 10)
    height_px = max(1, int(round(visual.height_px * width_px / visual.width_px)))
    return width_px, height_px


def _orientations(visual: VisualInfo, allow_rotation: bool) -> list[tuple[int, int, bool]]:
    width_px, height_px = _dimensions(visual)
    orientations = [(width_px, height_px, False)]
    if allow_rotation and width_px != height_px:
        orientations.append((height_px, width_px, True))
    return orientations


def _validate_settings(width_cm: float, spacing_mm: float, margin_mm: float) -> None:
    values = (width_cm, spacing_mm, margin_mm)
    if not all(math.isfinite(value) for value in values):
        raise LayoutError("Les réglages de la planche doivent être des nombres valides.")
    if width_cm <= 0:
        raise LayoutError("La largeur utile doit être supérieure à 0 cm.")
    if spacing_mm < 0 or margin_mm < 0:
        raise LayoutError("La distance entre visuels et la marge doivent être positives ou nulles.")


def compute_layout(
    visuals: Sequence[VisualInfo],
    copies: Mapping[str, int],
    width_cm: float,
    spacing_mm: float,
    margin_mm: float,
    allow_rotation: bool,
) -> SheetLayout:
    if not visuals:
        raise LayoutError("Sélectionnez au moins un visuel pour composer la planche.")
    _validate_settings(width_cm, spacing_mm, margin_mm)

    total_copies = 0
    for visual in visuals:
        count = copies.get(visual.id, 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1 or count > MAX_COPIES:
            raise LayoutError(f"Le nombre d’exemplaires de « {visual.name} » doit être entre 1 et {MAX_COPIES}.")
        total_copies += count
    if total_copies > MAX_COPIES:
        raise LayoutError(f"Une planche ne peut pas contenir plus de {MAX_COPIES} exemplaires.")

    sheet_width_px = mm_to_px(width_cm * 10)
    margin_px = mm_to_px(margin_mm)
    spacing_px = mm_to_px(spacing_mm)
    usable_width_px = sheet_width_px - 2 * margin_px
    if sheet_width_px <= 0 or usable_width_px <= 0:
        raise LayoutError("La marge extérieure est trop grande pour la largeur utile.")

    for visual in visuals:
        if not any(width <= usable_width_px for width, _, _ in _orientations(visual, allow_rotation)):
            raise LayoutError(
                f"« {visual.name} » est plus large que la largeur utile, même avec une rotation à 90°."
            )

    items: list[tuple[VisualInfo, int]] = []
    for visual in visuals:
        for copy_index in range(1, copies.get(visual.id, 1) + 1):
            items.append((visual, copy_index))

    placements: list[Placement] = []
    x_px = margin_px
    row_y_px = margin_px
    row_height_px = 0
    row_has_items = False
    right_limit_px = sheet_width_px - margin_px

    for visual, copy_index in items:
        orientations = _orientations(visual, allow_rotation)

        if row_has_items:
            fitting = [orientation for orientation in orientations if x_px + orientation[0] <= right_limit_px]
            if fitting:
                original = next((orientation for orientation in fitting if not orientation[2]), None)
                width_px, height_px, rotated = original or min(fitting, key=lambda item: (item[1], item[2]))
                placements.append(
                    Placement(
                        visual_id=visual.id,
                        name=visual.name,
                        copy_index=copy_index,
                        x_px=x_px,
                        y_px=row_y_px,
                        width_px=width_px,
                        height_px=height_px,
                        rotated=rotated,
                    )
                )
                x_px += width_px + spacing_px
                row_height_px = max(row_height_px, height_px)
                continue

            row_y_px += row_height_px + spacing_px
            row_height_px = 0
            x_px = margin_px
            row_has_items = False

        fitting = [orientation for orientation in orientations if orientation[0] <= usable_width_px]
        width_px, height_px, rotated = min(fitting, key=lambda item: (item[1], item[2]))
        placements.append(
            Placement(
                visual_id=visual.id,
                name=visual.name,
                copy_index=copy_index,
                x_px=x_px,
                y_px=row_y_px,
                width_px=width_px,
                height_px=height_px,
                rotated=rotated,
            )
        )
        x_px += width_px + spacing_px
        row_height_px = height_px
        row_has_items = True

    sheet_height_px = row_y_px + row_height_px + margin_px
    if sheet_width_px * sheet_height_px > MAX_MEGAPIXELS:
        raise LayoutError(
            f"La planche dépasse {MAX_MEGAPIXELS / 1_000_000:.0f} mégapixels. Réduisez le nombre d’exemplaires ou la largeur."
        )

    return SheetLayout(
        width_px=sheet_width_px,
        height_px=sheet_height_px,
        width_mm=px_to_mm(sheet_width_px),
        height_mm=px_to_mm(sheet_height_px),
        dpi=DPI,
        placements=tuple(placements),
    )
