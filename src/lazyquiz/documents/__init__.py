"""Document readers: turn .docx / .doc / .pdf into a simple block IR."""

from .ir import Block, Document, TableBlock, TextBlock
from .loader import SUPPORTED_EXTENSIONS, UnsupportedFormatError, load_document

__all__ = [
    "SUPPORTED_EXTENSIONS",
    "Block",
    "Document",
    "TableBlock",
    "TextBlock",
    "UnsupportedFormatError",
    "load_document",
]
