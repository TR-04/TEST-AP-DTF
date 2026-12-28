from __future__ import annotations

import tempfile
import threading
import uuid
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .packing import MAX_MEGAPIXELS, SheetLayout, VisualInfo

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

    def info(self) -> VisualInfo:
        return VisualInfo(
            id=self.id,
            name=self.name,
            width_px=self.width_px,
            height_px=self.height_px,
        )


@dataclass(frozen=True)
class Sheet:
    id: str
    layout: SheetLayout


class VisualStore:
    def __init__(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="dtf-photos-")
        self._root = Path(self._temporary_directory.name)
        self._visuals: dict[str, Visual] = {}
        self._sheets: dict[str, Sheet] = {}
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return self._root

    def cleanup(self) -> None:
        with self._lock:
            self._temporary_directory.cleanup()

    def add_upload(self, filename: str, data: bytes) -> Visual:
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
        visual = Visual(
            id=visual_id,
            name=filename or path.name,
            path=path,
            width_px=width_px,
            height_px=height_px,
            format=image_format,
            mode=mode,
            size_bytes=len(data),
        )
        with self._lock:
            self._visuals[visual_id] = visual
        return visual

    def list_visuals(self) -> list[Visual]:
        with self._lock:
            return list(self._visuals.values())

    def get_visual(self, visual_id: str) -> Visual:
        with self._lock:
            try:
                return self._visuals[visual_id]
            except KeyError as exc:
                raise KeyError("Visuel introuvable.") from exc

    def delete_visual(self, visual_id: str) -> None:
        with self._lock:
            visual = self.get_visual(visual_id)
            del self._visuals[visual_id]
            visual.path.unlink(missing_ok=True)

    def save_sheet(self, layout: SheetLayout) -> Sheet:
        sheet = Sheet(id=uuid.uuid4().hex, layout=layout)
        with self._lock:
            self._sheets[sheet.id] = sheet
        return sheet

    def get_sheet(self, sheet_id: str) -> Sheet:
        with self._lock:
            try:
                return self._sheets[sheet_id]
            except KeyError as exc:
                raise KeyError("Planche introuvable.") from exc
