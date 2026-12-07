"""PDF and image loading utilities.

Renders every page of a PDF to PNG using PyMuPDF so text-layer PDFs,
scanned-image PDFs, and multi-page PDFs go through one unified vision path.
"""

from __future__ import annotations

import base64
from pathlib import Path

import fitz  # PyMuPDF


def prepare_invoice_images(
    invoice_path: Path,
    cache_dir: Path,
    dpi: int = 180,
) -> list[Path]:
    """Return a list of image Paths (one per page) for a PDF or image invoice."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    suffix = invoice_path.suffix.lower()

    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return [invoice_path]

    if suffix == ".pdf":
        doc = fitz.open(invoice_path)
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        out_paths: list[Path] = []
        for idx, page in enumerate(doc, start=1):
            out_path = cache_dir / f"{invoice_path.stem}_page_{idx}.png"
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            pix.save(str(out_path))
            out_paths.append(out_path)
        doc.close()
        return out_paths

    raise ValueError(f"Unsupported invoice file type: {invoice_path.suffix}")


def encode_image_base64(image_path: Path) -> tuple[str, str]:
    """Return (mime_type, base64_data) for an image file."""
    suffix = image_path.suffix.lower()
    mime = "image/png" if suffix == ".png" else "image/jpeg"
    data = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return mime, data
