# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unified document parser package supporting Rich EPUB and Hybrid PDF formats."""

from __future__ import annotations

from pathlib import Path

from parsers.common import (
    DocumentParseError,
    InlineStyleSpan,
    ParsedBook,
    ParsedChapter,
    ParsedSentence,
    clean_text,
    detect_image_format,
    split_into_sentences,
)
from parsers.epub_parser import EpubParseError, parse_epub
from parsers.pdf_parser import PdfParseError, parse_pdf, render_pdf_page_image

SUPPORTED_BOOK_EXTENSIONS = frozenset({".epub", ".pdf"})


def parse_document(file_path: Path | str, fallback_title: str | None = None) -> ParsedBook:
    """Dispatch document parsing by file extension (.epub or .pdf)."""
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext == ".epub":
        return parse_epub(path, fallback_title=fallback_title)
    if ext == ".pdf":
        return parse_pdf(path, fallback_title=fallback_title)
    raise DocumentParseError(
        f"Unsupported book format '{ext or '<none>'}'. Supported formats: .epub, .pdf."
    )


__all__ = [
    "DocumentParseError",
    "EpubParseError",
    "InlineStyleSpan",
    "ParsedBook",
    "ParsedChapter",
    "ParsedSentence",
    "PdfParseError",
    "SUPPORTED_BOOK_EXTENSIONS",
    "clean_text",
    "detect_image_format",
    "parse_document",
    "parse_epub",
    "parse_pdf",
    "render_pdf_page_image",
    "split_into_sentences",
]
