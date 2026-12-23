"""Stage 1, intake: check the file, read its pages, hash it and give each page a sheet_id.

- The real file type comes from the first bytes, not the extension.
- Phone photos are turned the way the EXIF orientation tag says.
- `sheet_id` is the first 12 characters of the SHA-256 of the file bytes. For a PDF, every page shares
  those bytes, so the page hash is SHA-256 of the bytes followed by `:page:<number>`.
- The original file is only read, never changed (rule 4).
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from bubblesheet.config import IntakeCfg
from bubblesheet.pipeline.errors import UnsupportedFile

_SIGNATURES = {
    b"\xff\xd8\xff": "jpeg",
    b"\x89PNG\r\n\x1a\n": "png",
    b"II*\x00": "tiff",
    b"MM\x00*": "tiff",
    b"%PDF-": "pdf",
}


@dataclass
class LoadedPage:
    image: np.ndarray  # BGR, uint8, upright as the EXIF tag says
    filename: str
    sha256: str  # hash of the file bytes: links the record to its original image (rule 3)
    page_number: int
    sheet_id: str
    file_type: str


def sniff(data: bytes) -> str | None:
    """The file type from its first bytes, or None when it is not a supported type."""
    for signature, kind in _SIGNATURES.items():
        if data.startswith(signature):
            return kind
    return None


def _to_bgr(img: Image.Image) -> np.ndarray:
    rgb = np.asarray(img.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _check_pixels(width: int, height: int, limits: IntakeCfg) -> None:
    megapixels = width * height / 1e6
    if megapixels > limits.max_megapixels:
        raise UnsupportedFile(
            f"The image is {megapixels:.0f} megapixels, above the limit of {limits.max_megapixels:.0f}. "
            "Scan at 150 to 300 DPI, or resize the photo."
        )


def _load_raster(data: bytes, limits: IntakeCfg) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(data)) as img:
            _check_pixels(*img.size, limits)
            img.load()
            upright = ImageOps.exif_transpose(img)
            return _to_bgr(upright)
    except UnsupportedFile:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise UnsupportedFile(
            "The image file is damaged and cannot be opened. Scan or photograph it again."
        ) from exc


def _load_pdf(data: bytes, limits: IntakeCfg) -> list[np.ndarray]:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise UnsupportedFile("The PDF is damaged and cannot be opened. Export or scan it again.") from exc
    pages = []
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            width_pt, height_pt = page.get_size()
            scale = limits.pdf_dpi / 72
            _check_pixels(int(width_pt * scale), int(height_pt * scale), limits)
            pages.append(_to_bgr(page.render(scale=scale).to_pil()))
    finally:
        pdf.close()
    if not pages:
        raise UnsupportedFile("The PDF has no pages.")
    return pages


def load(path: str | Path, limits: IntakeCfg) -> list[LoadedPage]:
    """Read one file into one page per sheet. Raises `UnsupportedFile` with advice for the user."""
    path = Path(path)
    if not path.is_file():
        raise UnsupportedFile("The file was not found. Check that it was not moved or deleted.")
    size_mb = path.stat().st_size / 1e6
    if size_mb > limits.max_file_mb:
        raise UnsupportedFile(
            f"The file is {size_mb:.1f} MB, above the limit of {limits.max_file_mb:.0f} MB. "
            "Save it at a lower quality and try again."
        )
    data = path.read_bytes()
    kind = sniff(data)
    if kind is None:
        raise UnsupportedFile(
            "The file is not a JPG, PNG, TIFF or PDF file (checked by its content, not its name)."
        )
    digest = hashlib.sha256(data).hexdigest()

    if kind == "pdf":
        pages = []
        for number, image in enumerate(_load_pdf(data, limits), start=1):
            page_hash = hashlib.sha256(data + f":page:{number}".encode()).hexdigest()
            pages.append(LoadedPage(image, path.name, digest, number, page_hash[:12], kind))
        return pages
    return [LoadedPage(_load_raster(data, limits), path.name, digest, 1, digest[:12], kind)]
