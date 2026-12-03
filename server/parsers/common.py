# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared document parser models, rich inline span helpers, and sentence splitter for KokoRead."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_SENTENCE_CHARS = 320

STYLE_NONE = 0
STYLE_BOLD = 1
STYLE_ITALIC = 2

_ABBREVIATIONS = (
    "Mr",
    "Mrs",
    "Ms",
    "Dr",
    "Prof",
    "Sr",
    "Jr",
    "St",
    "Mt",
    "Capt",
    "Col",
    "Gen",
    "Lt",
    "Sgt",
    "Rev",
    "Hon",
    "vs",
    "etc",
    "Fig",
    "No",
    "Vol",
    "Ch",
    "pp",
)

_ABBREV_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(a) for a in _ABBREVIATIONS) + r")\.",
    flags=re.IGNORECASE,
)
_MULTI_ABBREV_PATTERN = re.compile(r"\b(e\.g|i\.e)\.", flags=re.IGNORECASE)
_INITIALS_PAIR_PATTERN = re.compile(r"\b([A-Z])\.(?=\s+[A-Z]\.)")
_TRAILING_INITIAL_PATTERN = re.compile(r"([A-Z]\u0000\s+[A-Z])\.(?=\s+[A-Z][a-z])")
_LEADING_ENUM_PATTERN = re.compile(r"^((?:[IVXLCDM]{1,6}|\d{1,3}))\.(?=\s+\S)")

# Splits Western sentences on whitespace after .!?… and CJK sentences directly after 。！？
_SENTENCE_SPLIT_PATTERN = re.compile(
    r'(?:(?<=[.!?…])|(?<=[.!?…]["\'”’)\]]))\s+(?=[^\sa-z])'
    r'|(?<=[。！？])(?=[”’」』）】\]]*\S)'
    r'|(?<=[。！？][”’」』）】\]])\s*'
)
_ZERO_WIDTH_SET = frozenset({"\u0000", "\u200b", "\u200c", "\u200d", "\ufeff"})
_ZERO_WIDTH_PATTERN = re.compile(r"[\u0000\u200b-\u200d\ufeff]")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_CJK_CHAR_PATTERN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


class DocumentParseError(ValueError):
    """Base error raised when an uploaded document cannot be parsed or lacks readable text."""


@dataclass(slots=True)
class InlineStyleSpan:
    """Character-aligned inline formatting range [start, end) inside a clean sentence string."""

    start: int
    end: int
    bold: bool = False
    italic: bool = False

    def to_dict(self) -> dict[str, int | bool]:
        return {
            "start": self.start,
            "end": self.end,
            "bold": self.bold,
            "italic": self.italic,
        }


@dataclass(slots=True)
class ParsedSentence:
    """Single speakable sentence with paragraph, heading, formatting, image, and page metadata."""

    text: str
    paragraph_id: int
    is_heading: bool
    heading_level: int | None = None
    is_blockquote: bool = False
    bold: bool = False
    italic: bool = False
    spans: list[InlineStyleSpan] = field(default_factory=list)
    image_asset: str | None = None
    image_assets: list[str] = field(default_factory=list)
    page_num: int | None = None


@dataclass(slots=True)
class ParsedChapter:
    """Extracted chapter or PDF section with TOC depth, sentences, and trailing images."""

    chapter_idx: int
    title: str
    sentences: list[ParsedSentence]
    toc_level: int = 0
    trailing_images: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedBook:
    """Extracted book metadata, source format, cover thumbnail, inline assets, and chapters."""

    title: str
    author: str
    language: str
    chapters: list[ParsedChapter]
    source_format: str = "epub"
    page_count: int | None = None
    cover_bytes: bytes | None = None
    cover_ext: str | None = None
    cover_mime: str | None = None
    assets: dict[str, bytes] = field(default_factory=dict)


def clean_text(raw: str) -> str:
    """Normalize whitespace and strip invisible control characters."""
    cleaned = _ZERO_WIDTH_PATTERN.sub("", raw.replace("\u00a0", " "))
    return _WHITESPACE_PATTERN.sub(" ", cleaned).strip()


def normalize_styled_segments(segments: list[tuple[str, int]]) -> tuple[str, list[int]]:
    """Collapse whitespace and strip zero-width chars while keeping 1:1 style bitmask per char."""
    out_chars: list[str] = []
    out_flags: list[int] = []
    pending_space = False
    pending_space_flag = 0

    for raw_piece, style_mask in segments:
        if not raw_piece:
            continue
        for ch in raw_piece:
            if ch in _ZERO_WIDTH_SET:
                continue
            if ch == "\u00a0" or ch.isspace():
                if out_chars:
                    pending_space = True
                    pending_space_flag = style_mask
                continue
            if pending_space:
                out_chars.append(" ")
                # Keep space styled only if both sides share a style bit
                prev_flag = out_flags[-1] if out_flags else 0
                out_flags.append(prev_flag & style_mask & pending_space_flag)
                pending_space = False
            out_chars.append(ch)
            out_flags.append(style_mask)

    return ("".join(out_chars), out_flags)


def compress_style_flags(flags: list[int]) -> list[InlineStyleSpan]:
    """Compress per-character style bitmask array into contiguous InlineStyleSpan ranges."""
    spans: list[InlineStyleSpan] = []
    n = len(flags)
    idx = 0
    while idx < n:
        mask = flags[idx] & (STYLE_BOLD | STYLE_ITALIC)
        if mask == 0:
            idx += 1
            continue
        end = idx + 1
        while end < n and (flags[end] & (STYLE_BOLD | STYLE_ITALIC)) == mask:
            end += 1
        spans.append(
            InlineStyleSpan(
                start=idx,
                end=end,
                bold=bool(mask & STYLE_BOLD),
                italic=bool(mask & STYLE_ITALIC),
            )
        )
        idx = end
    return spans


def slice_sentence_spans(
    block_text: str,
    block_flags: list[int],
    sentence_chunks: list[str],
) -> list[tuple[str, list[InlineStyleSpan], bool, bool]]:
    """Map split sentence chunks back onto `block_text` to extract exact InlineStyleSpan slices."""
    if not block_flags or len(block_flags) != len(block_text):
        return [(chunk, [], False, False) for chunk in sentence_chunks]

    results: list[tuple[str, list[InlineStyleSpan], bool, bool]] = []
    cursor = 0
    for chunk in sentence_chunks:
        pos = block_text.find(chunk, cursor)
        if pos < 0:
            pos = block_text.find(chunk)
        if pos >= 0:
            sub_flags = block_flags[pos : pos + len(chunk)]
            cursor = pos + len(chunk)
            spans = compress_style_flags(sub_flags)
            has_bold = any(sp.bold for sp in spans)
            has_italic = any(sp.italic for sp in spans)
            results.append((chunk, spans, has_bold, has_italic))
        else:
            results.append((chunk, [], False, False))
    return results


def detect_language_hint(text_sample: str, default: str = "en") -> str:
    """Infer 'zh' when CJK ideographs dominate a sample, otherwise return `default`."""
    alnum_chars = [ch for ch in text_sample if ch.isalnum()]
    if not alnum_chars:
        return default
    cjk_count = len(_CJK_CHAR_PATTERN.findall(text_sample))
    if cjk_count / len(alnum_chars) >= 0.15:
        return "zh"
    return default


def _split_by_words_or_chars(text: str, max_chars: int) -> list[str]:
    words = text.split()
    if len(words) <= 1 and len(text) > max_chars:
        return [
            text[idx : idx + max_chars].strip()
            for idx in range(0, len(text), max_chars)
            if text[idx : idx + max_chars].strip()
        ]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        if len(word) > max_chars:
            if current:
                chunks.append(" ".join(current))
                current = []
                current_len = 0
            chunks.extend(
                word[idx : idx + max_chars] for idx in range(0, len(word), max_chars)
            )
            continue

        added = len(word) if not current else len(word) + 1
        if current and current_len + added > max_chars:
            chunks.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added
    if current:
        chunks.append(" ".join(current))
    return chunks


def _split_long_sentence(sentence: str, max_chars: int = MAX_SENTENCE_CHARS) -> list[str]:
    """Break overly long clauses on natural punctuation or word boundaries for TTS."""
    if len(sentence) <= max_chars:
        return [sentence]

    clause_parts = [p.strip() for p in re.split(r"(?<=[;:—；])\s*", sentence) if p.strip()]
    if len(clause_parts) > 1:
        merged: list[str] = []
        current = ""
        for part in clause_parts:
            sep = "" if current.endswith("；") else " "
            candidate = f"{current}{sep}{part}".strip() if current else part
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    merged.extend(_split_long_sentence(current, max_chars))
                current = part
        if current:
            merged.extend(_split_long_sentence(current, max_chars))
        return merged

    comma_parts = [p.strip() for p in re.split(r"(?<=[,，、])\s*", sentence) if p.strip()]
    if len(comma_parts) > 1:
        merged = []
        current = ""
        for part in comma_parts:
            sep = "" if current and current[-1] in "，、" else " "
            candidate = f"{current}{sep}{part}".strip() if current else part
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    merged.append(current)
                if len(part) > max_chars:
                    merged.extend(_split_by_words_or_chars(part, max_chars))
                    current = ""
                else:
                    current = part
        if current:
            merged.append(current)
        return merged

    return _split_by_words_or_chars(sentence, max_chars)


def split_into_sentences(paragraph: str, max_chars: int = MAX_SENTENCE_CHARS) -> list[str]:
    """Split a paragraph into clean, speakable sentence chunks."""
    normalized = clean_text(paragraph)
    if not normalized or not any(ch.isalnum() for ch in normalized):
        return []

    protected = _MULTI_ABBREV_PATTERN.sub(
        lambda m: m.group(0).replace(".", "\u0000"), normalized
    )
    protected = _LEADING_ENUM_PATTERN.sub(lambda m: f"{m.group(1)}\u0000", protected)
    protected = _ABBREV_PATTERN.sub(lambda m: f"{m.group(1)}\u0000", protected)
    protected = _INITIALS_PAIR_PATTERN.sub(lambda m: f"{m.group(1)}\u0000", protected)
    protected = _TRAILING_INITIAL_PATTERN.sub(lambda m: f"{m.group(1)}\u0000", protected)

    raw_sentences = _SENTENCE_SPLIT_PATTERN.split(protected)
    results: list[str] = []
    for raw in raw_sentences:
        if not raw:
            continue
        restored = clean_text(raw.replace("\u0000", "."))
        if not restored or not any(ch.isalnum() for ch in restored):
            continue
        for chunk in _split_long_sentence(restored, max_chars=max_chars):
            if any(ch.isalnum() for ch in chunk):
                results.append(chunk)
    return results


def detect_image_format(
    data: bytes,
    media_type: str | None = None,
    file_name: str | None = None,
) -> tuple[str, str]:
    """Return (extension_without_dot, mime_type) from magic bytes, MIME, or filename."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("png", "image/png")
    if data.startswith(b"\xff\xd8\xff"):
        return ("jpg", "image/jpeg")
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ("gif", "image/gif")
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ("webp", "image/webp")
    head_trimmed = data[:256].lstrip()
    if head_trimmed.startswith((b"<svg", b"<?xml")) and b"<svg" in data[:1024]:
        return ("svg", "image/svg+xml")

    mime = (media_type or "").lower().strip()
    if mime == "image/png":
        return ("png", "image/png")
    if mime in {"image/jpeg", "image/jpg"}:
        return ("jpg", "image/jpeg")
    if mime == "image/gif":
        return ("gif", "image/gif")
    if mime == "image/webp":
        return ("webp", "image/webp")
    if mime == "image/svg+xml":
        return ("svg", "image/svg+xml")

    ext = Path(file_name or "").suffix.lower().lstrip(".")
    if ext == "svg":
        return ("svg", "image/svg+xml")
    if ext in {"png", "gif", "webp"}:
        return (ext, f"image/{ext}")
    return ("jpg", "image/jpeg")
