from __future__ import annotations

import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from .packing import MAX_MEGAPIXELS, SheetLayout, VisualInfo, px_to_mm

MAX_FILE_SIZE = 50 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


@dataclass(frozen=True)
class Visual:
    id: str
    name: str
    path: Path
    width_px: int
    height_px: int
    format: str
    mode: str
    size_bytes: int
    locked_size: bool = False
    width_cm: float | None = None
    white_mode: str = "full"
    white_threshold: int = 230
    retract_mm: float = 0.0
    white_path: Path | None = None
    in_bank: bool = True

    def info(self) -> VisualInfo:
        return VisualInfo(
            id=self.id,
            name=self.name,
            width_px=self.width_px,
            height_px=self.height_px,
            width_cm=self.width_cm,
            locked_size=self.locked_size,
            white_mode=self.white_mode,
            white_threshold=self.white_threshold,
            retract_mm=self.retract_mm,
        )


@dataclass(frozen=True)
class Sheet:
    id: str
    layout: SheetLayout
    options: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class ProcessedPhoto:
    id: str
    color_path: Path
    white_path: Path
    white_mask_path: Path
    before_path: Path
    removed_path: Path
    test_sheet_path: Path | None
    width_px: int
    height_px: int
    coverage_percent: float
    removed_percent: float
    result: dict[str, Any]


class VisualStore:
    def __init__(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="dtf-photos-")
        self._root = Path(self._temporary_directory.name)
        self._visuals: dict[str, Visual] = {}
        self._sheets: dict[str, Sheet] = {}
        self._processed: dict[str, ProcessedPhoto] = {}
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return self._root

    def cleanup(self) -> None:
        with self._lock:
            self._temporary_directory.cleanup()

    def add_upload(
        self,
        filename: str,
        data: bytes,
        *,
        in_bank: bool = True,
        locked_size: bool = False,
        width_cm: float | None = None,
        white_mode: str = "full",
        white_threshold: int = 230,
        retract_mm: float = 0.0,
        white_path: Path | None = None,
    ) -> Visual:
        if not data:
            raise ValueError("Le fichier est vide.")
        if len(data) > MAX_FILE_SIZE:
            raise ValueError("Le fichier dépasse la taille maximale de 50 Mo.")

        try:
            with Image.open(BytesIO(data)) as image:
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image_format = image.format
                if image_format not in ALLOWED_FORMATS:
                    raise ValueError("Seuls les fichiers JPG, PNG ou WebP sont acceptés.")
                width_px, height_px = image.size
                mode = image.mode
                if width_px * height_px > MAX_MEGAPIXELS:
                    raise ValueError("L’image dépasse la limite de 100 mégapixels.")
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("Le fichier n’est pas une image JPG, PNG ou WebP valide.") from exc

        visual_id = uuid.uuid4().hex
        path = self._root / f"{visual_id}{ALLOWED_FORMATS[image_format]}"
        path.write_bytes(data)
        if white_path is not None:
            stored_white_path = self._root / f"{visual_id}-white.png"
            stored_white_path.write_bytes(white_path.read_bytes())
            white_path = stored_white_path
        visual = Visual(
            id=visual_id,
            name=filename or path.name,
            path=path,
            width_px=width_px,
            height_px=height_px,
            format=image_format,
            mode=mode,
            size_bytes=len(data),
            locked_size=locked_size,
            width_cm=width_cm,
            white_mode=white_mode,
            white_threshold=white_threshold,
            retract_mm=retract_mm,
            white_path=white_path,
            in_bank=in_bank,
        )
        with self._lock:
            self._visuals[visual_id] = visual
        return visual

    def list_visuals(self) -> list[Visual]:
        with self._lock:
            return [visual for visual in self._visuals.values() if visual.in_bank]

    def get_visual(self, visual_id: str) -> Visual:
        with self._lock:
            try:
                return self._visuals[visual_id]
            except KeyError as exc:
                raise KeyError("Visuel introuvable.") from exc

    def delete_visual(self, visual_id: str) -> None:
        visual = self.get_visual(visual_id)
        with self._lock:
            del self._visuals[visual_id]
            visual.path.unlink(missing_ok=True)
            if visual.white_path is not None:
                visual.white_path.unlink(missing_ok=True)

    def save_sheet(self, layout: SheetLayout, options: dict[str, dict[str, Any]] | None = None) -> Sheet:
        sheet = Sheet(id=uuid.uuid4().hex, layout=layout, options=options or {})
        with self._lock:
            self._sheets[sheet.id] = sheet
        return sheet

    def get_sheet(self, sheet_id: str) -> Sheet:
        with self._lock:
            try:
                return self._sheets[sheet_id]
            except KeyError as exc:
                raise KeyError("Planche introuvable.") from exc

    def save_processed(self, result: dict[str, Any], generate_test_sheet: bool = False) -> ProcessedPhoto:
        from .processing import make_test_sheet

        photo_id = uuid.uuid4().hex
        color_path = self._root / f"processed-{photo_id}-color.png"
        white_path = self._root / f"processed-{photo_id}-white.png"
        white_mask_path = self._root / f"processed-{photo_id}-white-mask.png"
        before_path = self._root / f"processed-{photo_id}-before.png"
        removed_path = self._root / f"processed-{photo_id}-removed.png"
        test_sheet_path = self._root / f"processed-{photo_id}-test.png" if generate_test_sheet else None

        result["color"].save(color_path, format="PNG", dpi=(300, 300))
        result["white_png"].save(white_path, format="PNG", dpi=(300, 300))
        result["white"].save(white_mask_path, format="PNG", dpi=(300, 300))
        result["before"].save(before_path, format="PNG", dpi=(300, 300))
        result["removed"].save(removed_path, format="PNG", dpi=(300, 300))
        if test_sheet_path is not None:
            make_test_sheet(result).save(test_sheet_path, format="PNG", dpi=(300, 300))

        processed = ProcessedPhoto(
            id=photo_id,
            color_path=color_path,
            white_path=white_path,
            white_mask_path=white_mask_path,
            before_path=before_path,
            removed_path=removed_path,
            test_sheet_path=test_sheet_path,
            width_px=result["width_px"],
            height_px=result["height_px"],
            coverage_percent=result["coverage_percent"],
            removed_percent=result["removed_percent"],
            result=result,
        )
        with self._lock:
            self._processed[photo_id] = processed
        return processed

    def get_processed(self, photo_id: str) -> ProcessedPhoto:
        with self._lock:
            try:
                return self._processed[photo_id]
            except KeyError as exc:
                raise KeyError("Photo traitée introuvable.") from exc

    def get_processed_visual(self, photo_id: str) -> Visual:
        processed = self.get_processed(photo_id)
        return Visual(
            id=processed.id,
            name="Photo tramée.png",
            path=processed.color_path,
            width_px=processed.width_px,
            height_px=processed.height_px,
            format="PNG",
            mode="RGBA",
            size_bytes=processed.color_path.stat().st_size,
            locked_size=True,
            width_cm=px_to_mm(processed.width_px) / 10,
            white_mode="none",
            white_threshold=230,
            retract_mm=0.1,
            white_path=processed.white_mask_path,
            in_bank=False,
        )

    def add_processed_to_bank(self, photo_id: str) -> Visual:
        processed = self.get_processed(photo_id)
        visual = self.add_upload(
            "Photo tramée.png",
            processed.color_path.read_bytes(),
            in_bank=True,
            locked_size=True,
            width_cm=px_to_mm(processed.width_px) / 10,
            white_mode="none",
            white_threshold=230,
            retract_mm=0.1,
            white_path=processed.white_mask_path,
        )
        return visual
