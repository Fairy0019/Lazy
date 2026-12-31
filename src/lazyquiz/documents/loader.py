"""Single entry point for loading any supported document format."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from ..logging_setup import get_logger
from .doc_convert import DocConversionError, convert_doc_to_docx
from .docx_reader import read_docx
from .ir import Document
from .pdf_reader import read_pdf

logger = get_logger(__name__)

SUPPORTED_EXTENSIONS = (".docx", ".doc", ".pdf")


class UnsupportedFormatError(ValueError):
    """Raised for file types outside :data:`SUPPORTED_EXTENSIONS`."""


def load_document(path: str | Path, *, ocr: bool | str = "auto") -> Document:
    """Read ``.docx`` / ``.doc`` / ``.pdf`` into the block IR.

    ``ocr`` only affects PDFs: ``"auto"`` / ``True`` runs OCR on pages without
    a text layer when RapidOCR is installed; ``False`` disables it.
    """

    original = Path(path)
    if not original.exists():
        raise FileNotFoundError(f"文件不存在：{original}")
    if not original.is_file():
        raise ValueError(f"不是文件：{original}")

    extension = original.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"不支持的文件格式 {extension or '（无扩展名）'!r}；目前只支持 "
            + " / ".join(SUPPORTED_EXTENSIONS)
        )

    if extension == ".docx":
        document = read_docx(original)
    elif extension == ".pdf":
        document = read_pdf(original, ocr=ocr)
    else:
        temp_dir = Path(tempfile.mkdtemp(prefix="lazyquiz-doc-"))
        try:
            converted = convert_doc_to_docx(original, temp_dir)
            document = read_docx(converted)
        except DocConversionError:
            raise
        finally:
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception as exc:
                logger.debug("清理 .doc 转换临时目录失败：%s", exc)
        document.metadata["converted_from"] = ".doc"

    document.source_path = str(original.resolve())
    document.format = extension.lstrip(".")
    return document
