# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF metadata, cover thumbnail, 1-based page_num, TOC, heading level, and paragraph parser.

Uses PyMuPDF (`pymupdf`, AGPL-3.0) for layout-aware PDF extraction and page rendering,
and adapts geometric PDF line-break and paragraph reassembly heuristics (`median_pitch`,
`column_edges`, CJK no-space joining, and soft/lowercase de-hyphenation) from
Readest (`apps/readest-app/src/utils/pdfText.ts`, AGPL-3.0). See THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from parsers.common import (
    MAX_SENTENCE_CHARS,
    STYLE_BOLD,
    STYLE_ITALIC,
    DocumentParseError,
    InlineStyleSpan,
    ParsedBook,
    ParsedChapter,
    ParsedSentence,
    clean_text,
    detect_language_hint,
    split_into_sentences,
)

# Geometric paragraph break thresholds adapted from Readest's pdfText.ts
_PARAGRAPH_GAP_RATIO = 1.30
_FONT_SIZE_TOLERANCE = 0.20
_COLUMN_TOLERANCE_EM = 4.0
_WORD_SPACE_EM = 0.30

_HYPHEN_AT_END_RE = re.compile(r"[-\u2010\u00ad]\s*$")
_SOFT_HYPHEN_AT_END_RE = re.compile(r"\u00ad\s*$")
_NO_SPACE_SCRIPT_RE = re.compile(
    r"[\u3000-\u303f\u3040-\u309f\u30a0-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]"
)
_BARE_PAGE_NUM_RE = re.compile(
    r"^(?:[-–—\s]*(?:page|p\.)?\s*(?:\d{1,5}|[ivxlcdm]{1,7})(?:\s*(?:/|of)\s*\d{1,5})?[-–—\s]*)$",
    flags=re.IGNORECASE,
)
_BULLET_ONLY_START_RE = re.compile(r"^[•●▪◦‣\-–—*]\s+\S")
_LIST_ITEM_START_RE = re.compile(r"^(?:[•●▪◦‣\-–—*]|\(?[0-9]{1,3}[.)]|\([a-zA-Z]\))\s+\S")
_STRUCTURAL_HEADING_RE = re.compile(
    r"^(?:(?:chapter|part|section|book|appendix|prologue|epilogue)\b|[0-9]{1,2}(?:\.[0-9]{1,2}){0,3}\s+[A-Z\u4e00-\u9fff])",
    flags=re.IGNORECASE,
)
_GENERIC_UNTITLED_NAMES = frozenset({"untitled", "document", "microsoft word", "pdf"})

DEFAULT_PAGES_PER_SECTION = 8


class PdfParseError(DocumentParseError):
    """Raised when an uploaded PDF cannot be opened, is locked, or contains no readable text."""


@dataclass(slots=True)
class PdfVisualLine:
    """Single printed line reconstructed from PyMuPDF text spans with geometry and style."""

    page_idx: int
    text: str
    left: float
    top: float
    right: float
    bottom: float
    em: float
    is_bold: bool
    is_italic: bool
    first_word_width: float


@dataclass(slots=True)
class _PdfBlock:
    text: str
    page_num: int
    heading_level: int | None = None
    is_bold: bool = False
    is_italic: bool = False


def _is_measured(line: PdfVisualLine) -> bool:
    return line.em > 0.0 and line.right > line.left


def _median_pitch(lines: list[PdfVisualLine]) -> float | None:
    steps: list[float] = []
    for idx in range(len(lines) - 1):
        a = lines[idx]
        b = lines[idx + 1]
        if not _is_measured(a) or not _is_measured(b):
            continue
        em = max(a.em, b.em)
        if abs(a.em - b.em) > _FONT_SIZE_TOLERANCE * em:
            continue
        dy = b.top - a.top
        if 0.5 * em < dy <= 2.2 * em:
            steps.append(dy)
    if not steps:
        return None
    steps.sort()
    return steps[(len(steps) - 1) // 2]


def _column_edges(
    line: PdfVisualLine,
    lines: list[PdfVisualLine],
    em: float,
) -> tuple[float, float]:
    group = [
        candidate
        for candidate in lines
        if _is_measured(candidate)
        and abs(candidate.left - line.left) <= _COLUMN_TOLERANCE_EM * em
        and abs(candidate.em - line.em) <= _FONT_SIZE_TOLERANCE * em
    ]
    if not group:
        return (line.left, line.right)

    rights = sorted(c.right for c in group)
    right_idx = max(0, math.ceil(0.85 * len(rights)) - 1)
    col_right = rights[right_idx]

    bins: dict[int, list[float]] = {}
    for candidate in group:
        key = round(candidate.left / em) if em > 0 else 0
        bins.setdefault(key, []).append(candidate.left)

    best_lefts: list[float] = [line.left]
    best_key = -10**9
    for key, lefts in bins.items():
        if len(lefts) > len(best_lefts) or (len(lefts) == len(best_lefts) and key > best_key):
            best_lefts = lefts
            best_key = key

    col_left = sum(best_lefts) / len(best_lefts)
    return (col_left, col_right)


def _join_kind(a_text: str, b_text: str) -> str:
    a_end = a_text.rstrip()
    b_start = b_text.lstrip()
    if _SOFT_HYPHEN_AT_END_RE.search(a_end):
        return "dehyphenate"
    if _HYPHEN_AT_END_RE.search(a_end):
        first_char = b_start[0] if b_start else ""
        return "dehyphenate" if first_char.islower() else "join"
    if not a_end or not b_start:
        return "space"
    if _NO_SPACE_SCRIPT_RE.search(a_end[-1]) or _NO_SPACE_SCRIPT_RE.search(b_start[0]):
        return "join"
    return "space"


def _classify_line_break(
    a: PdfVisualLine,
    b: PdfVisualLine,
    page_lines: list[PdfVisualLine],
    pitch: float | None,
) -> str:
    """Classify boundary between consecutive visual lines as paragraph/space/join/dehyphenate."""
    if not _is_measured(a) or not _is_measured(b):
        return "paragraph"

    em = max(a.em, b.em)
    dy = b.top - a.top

    if abs(dy) < 0.5 * em and b.left >= a.right - 0.5 * em:
        return _join_kind(a.text, b.text)

    if dy < -0.5 * em:
        if abs(b.left - a.left) <= _COLUMN_TOLERANCE_EM * em:
            return "paragraph"
        if abs(a.em - b.em) <= _FONT_SIZE_TOLERANCE * em and not a.text.rstrip().endswith(
            (".", "!", "?", "。", "！", "？")
        ):
            return _join_kind(a.text, b.text)
        return "paragraph"

    if dy > _PARAGRAPH_GAP_RATIO * (pitch if pitch is not None else 1.25 * em):
        return "paragraph"

    if abs(a.em - b.em) > _FONT_SIZE_TOLERANCE * em:
        return "paragraph"

    if _LIST_ITEM_START_RE.match(b.text.strip()):
        return "paragraph"

    if abs(a.left - b.left) > em and abs((a.left + a.right) - (b.left + b.right)) < 0.6 * em:
        return "paragraph"

    col_left, col_right = _column_edges(a, page_lines, em)
    indent = b.left - col_left
    if indent > em and indent < _COLUMN_TOLERANCE_EM * em and (a.left - col_left) < em:
        return "paragraph"

    candidate_join = _join_kind(a.text, b.text)
    if candidate_join == "dehyphenate":
        return "dehyphenate"

    if (col_right - a.right) > (b.first_word_width + _WORD_SPACE_EM * em):
        return "paragraph"

    return candidate_join


def _span_is_bold(flags: int, font_name: str) -> bool:
    if flags & 16:
        return True
    lowered = font_name.lower()
    return any(tok in lowered for tok in ("bold", "black", "heavy", "demi", "semibold"))


def _span_is_italic(flags: int, font_name: str) -> bool:
    if flags & 2:
        return True
    lowered = font_name.lower()
    return any(tok in lowered for tok in ("italic", "oblique", "ital"))


def _extract_visual_lines_for_page(
    page: pymupdf.Page,
    page_idx: int,
) -> tuple[float, list[PdfVisualLine]]:
    """Extract ordered visual lines with geometry from a single PDF page."""
    page_dict = page.get_text("dict", flags=11)
    page_height = float(page_dict.get("height") or page.rect.height or 792.0)
    raw_lines: list[PdfVisualLine] = []

    for block in page_dict.get("blocks", ()):
        if block.get("type") != 0:
            continue
        for line_obj in block.get("lines", ()):
            spans = line_obj.get("spans", ())
            if not spans:
                continue

            pieces: list[str] = []
            left = math.inf
            top = math.inf
            right = -math.inf
            bottom = -math.inf
            dominant_len = -1
            dominant_em = 0.0
            dominant_top = 0.0
            dominant_bold = False
            dominant_italic = False
            first_word_width = 0.0

            for span in spans:
                raw_txt = str(span.get("text") or "")
                if not raw_txt:
                    continue
                flags = int(span.get("flags") or 0)
                stripped = raw_txt.strip()
                if (flags & 1) and stripped.isdigit() and len(stripped) <= 3:
                    continue

                pieces.append(raw_txt)
                if not stripped:
                    continue

                bbox = span.get("bbox") or line_obj.get("bbox") or (0.0, 0.0, 0.0, 0.0)
                x0, y0, x1, y1 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
                left = min(left, x0)
                top = min(top, y0)
                right = max(right, x1)
                bottom = max(bottom, y1)

                span_size = float(span.get("size") or (y1 - y0) or 11.0)
                font_name = str(span.get("font") or "")
                if len(stripped) > dominant_len:
                    dominant_len = len(stripped)
                    dominant_em = span_size
                    dominant_top = y0
                    dominant_bold = _span_is_bold(flags, font_name)
                    dominant_italic = _span_is_italic(flags, font_name)

                if first_word_width <= 0.0 and x1 > x0:
                    first_tok = stripped.split()[0]
                    first_word_width = (x1 - x0) * (len(first_tok) / max(len(stripped), 1))

            joined = clean_text("".join(pieces))
            if not joined or left == math.inf or right <= left:
                continue

            raw_lines.append(
                PdfVisualLine(
                    page_idx=page_idx,
                    text=joined,
                    left=left,
                    top=dominant_top if dominant_em > 0 else top,
                    right=right,
                    bottom=bottom,
                    em=max(dominant_em, 1.0),
                    is_bold=dominant_bold,
                    is_italic=dominant_italic,
                    first_word_width=first_word_width,
                )
            )

    merged: list[PdfVisualLine] = []
    for ln in raw_lines:
        if merged:
            prev = merged[-1]
            em = max(prev.em, ln.em)
            if abs(ln.top - prev.top) < 0.42 * em and ln.left >= prev.right - 0.6 * em:
                sep = "" if _join_kind(prev.text, ln.text) != "space" else " "
                prev.text = clean_text(f"{prev.text}{sep}{ln.text}")
                prev.right = max(prev.right, ln.right)
                prev.bottom = max(prev.bottom, ln.bottom)
                if ln.em > prev.em:
                    prev.em = ln.em
                prev.is_bold = prev.is_bold or ln.is_bold
                prev.is_italic = prev.is_italic and ln.is_italic
                continue
        merged.append(ln)

    return (page_height, merged)


def _normalize_margin_signature(text: str) -> str:
    lowered = clean_text(text).lower()
    return re.sub(r"\d+", "#", lowered)


def _strip_running_headers_and_footers(
    pages_data: list[tuple[float, list[PdfVisualLine]]],
) -> list[list[PdfVisualLine]]:
    """Remove top/bottom margin page numbers and repeated running headers/footers."""
    top_counts: Counter[str] = Counter()
    bottom_counts: Counter[str] = Counter()
    total_pages = len(pages_data)

    if total_pages >= 3:
        for page_height, lines in pages_data:
            if not lines or page_height <= 0:
                continue
            seen_top: set[str] = set()
            seen_bottom: set[str] = set()
            for ln in lines:
                if len(ln.text) > 110:
                    continue
                sig = _normalize_margin_signature(ln.text)
                if not sig:
                    continue
                if ln.top <= 0.09 * page_height:
                    seen_top.add(sig)
                elif ln.bottom >= 0.91 * page_height:
                    seen_bottom.add(sig)
            for s in seen_top:
                top_counts[s] += 1
            for s in seen_bottom:
                bottom_counts[s] += 1

    repeat_threshold = max(3, min(4, total_pages))
    cleaned_pages: list[list[PdfVisualLine]] = []

    for page_height, lines in pages_data:
        kept: list[PdfVisualLine] = []
        for idx, ln in enumerate(lines):
            in_top_margin = page_height > 0 and ln.top <= 0.09 * page_height and idx <= 1
            in_bottom_margin = (
                page_height > 0
                and ln.bottom >= 0.91 * page_height
                and idx >= len(lines) - 2
            )
            if (in_top_margin or in_bottom_margin) and _BARE_PAGE_NUM_RE.match(ln.text):
                continue
            if total_pages >= 3 and len(ln.text) <= 110:
                sig = _normalize_margin_signature(ln.text)
                if in_top_margin and top_counts.get(sig, 0) >= repeat_threshold:
                    continue
                if in_bottom_margin and bottom_counts.get(sig, 0) >= repeat_threshold:
                    continue
            kept.append(ln)
        cleaned_pages.append(kept)

    return cleaned_pages


def _estimate_body_font_size(pages_lines: list[list[PdfVisualLine]]) -> float:
    """Compute character-weighted median font size representing body prose."""
    weighted_sizes: list[tuple[float, int]] = []
    total_weight = 0
    for lines in pages_lines:
        for ln in lines:
            alnum_len = sum(1 for ch in ln.text if ch.isalnum())
            if alnum_len > 0 and ln.em > 0:
                rounded = round(ln.em, 2)
                weighted_sizes.append((rounded, alnum_len))
                total_weight += alnum_len

    if not weighted_sizes or total_weight == 0:
        return 11.0

    weighted_sizes.sort(key=lambda item: item[0])
    target = total_weight / 2.0
    acc = 0
    for size, weight in weighted_sizes:
        acc += weight
        if acc >= target:
            return size
    return weighted_sizes[-1][0]


def _infer_line_heading_level(line: PdfVisualLine, body_em: float) -> int | None:
    """Classify whether a visual PDF line is a heading (levels 1..3) or body text (None)."""
    txt = line.text.strip()
    if not txt or not any(ch.isalnum() for ch in txt) or len(txt) > 160:
        return None
    if _BULLET_ONLY_START_RE.match(txt):
        return None

    ratio = line.em / max(body_em, 1.0)
    if ratio < 1.06 and not line.is_bold and _LIST_ITEM_START_RE.match(txt):
        return None

    ends_like_prose = txt.endswith((",", ";", ":")) or (
        txt.endswith(".") and len(txt) > 70 and not _STRUCTURAL_HEADING_RE.match(txt)
    )
    if ends_like_prose and ratio < 1.30:
        return None

    if ratio >= 1.42:
        return 1
    if ratio >= 1.20:
        return 2
    if ratio >= 1.08 and line.is_bold:
        return 3
    if line.is_bold and len(txt) <= 85 and _STRUCTURAL_HEADING_RE.match(txt):
        return 2
    return None


def _reassemble_pages_into_blocks(
    pages_lines: list[list[PdfVisualLine]],
    body_em: float,
) -> list[_PdfBlock]:
    """Reassemble visual lines into _PdfBlock items carrying 1-based page_num and style flags."""
    blocks: list[_PdfBlock] = []
    cur_text = ""
    cur_page_num = 1
    cur_heading_level: int | None = None
    cur_bold = False
    cur_italic = False
    prev_line: PdfVisualLine | None = None

    def flush_current() -> None:
        nonlocal cur_text, cur_heading_level, cur_bold, cur_italic
        cleaned = clean_text(cur_text)
        cur_text = ""
        lvl = cur_heading_level
        b_flag = cur_bold
        i_flag = cur_italic
        cur_heading_level = None
        cur_bold = False
        cur_italic = False
        if cleaned and any(ch.isalnum() for ch in cleaned):
            blocks.append(
                _PdfBlock(
                    text=cleaned,
                    page_num=cur_page_num,
                    heading_level=lvl,
                    is_bold=b_flag,
                    is_italic=i_flag,
                )
            )

    for page_lines in pages_lines:
        if not page_lines:
            continue
        pitch = _median_pitch(page_lines)

        for line in page_lines:
            line_level = _infer_line_heading_level(line, body_em)
            line_page_num = line.page_idx + 1

            if not cur_text:
                cur_text = line.text
                cur_page_num = line_page_num
                cur_heading_level = line_level
                cur_bold = line.is_bold
                cur_italic = line.is_italic
                prev_line = line
                continue

            assert prev_line is not None

            if cur_heading_level is not None or line_level is not None:
                if (
                    cur_heading_level is not None
                    and cur_heading_level == line_level
                    and prev_line.page_idx == line.page_idx
                    and 0.0 <= (line.top - prev_line.top) <= 1.55 * max(prev_line.em, line.em)
                    and len(cur_text) + len(line.text) <= 180
                ):
                    kind = _join_kind(cur_text, line.text)
                    if kind == "dehyphenate":
                        cur_text = _HYPHEN_AT_END_RE.sub("", cur_text) + line.text.lstrip()
                    elif kind == "join":
                        cur_text = cur_text + line.text.lstrip()
                    else:
                        cur_text = f"{cur_text} {line.text.lstrip()}"
                    prev_line = line
                    continue

                flush_current()
                cur_text = line.text
                cur_page_num = line_page_num
                cur_heading_level = line_level
                cur_bold = line.is_bold
                cur_italic = line.is_italic
                prev_line = line
                continue

            if prev_line.page_idx == line.page_idx:
                break_kind = _classify_line_break(prev_line, line, page_lines, pitch)
            else:
                prev_ends_sentence = prev_line.text.rstrip().endswith(
                    (".", "!", "?", "…", "。", "！", "？", '"', "”", "’", ")")
                )
                same_font = abs(prev_line.em - line.em) <= _FONT_SIZE_TOLERANCE * max(
                    prev_line.em, line.em
                )
                if not prev_ends_sentence and same_font and not _LIST_ITEM_START_RE.match(line.text):
                    break_kind = _join_kind(prev_line.text, line.text)
                else:
                    break_kind = "paragraph"

            if break_kind == "paragraph":
                flush_current()
                cur_text = line.text
                cur_page_num = line_page_num
                cur_heading_level = None
                cur_bold = line.is_bold
                cur_italic = line.is_italic
            elif break_kind == "dehyphenate":
                cur_text = _HYPHEN_AT_END_RE.sub("", cur_text) + line.text.lstrip()
                cur_bold = cur_bold and line.is_bold
                cur_italic = cur_italic and line.is_italic
            elif break_kind == "join":
                cur_text = cur_text + line.text.lstrip()
                cur_bold = cur_bold and line.is_bold
                cur_italic = cur_italic and line.is_italic
            else:
                cur_text = f"{cur_text} {line.text.lstrip()}"
                cur_bold = cur_bold and line.is_bold
                cur_italic = cur_italic and line.is_italic

            prev_line = line

    flush_current()
    return blocks


def _blocks_to_sentences(
    blocks: list[_PdfBlock],
    chapter_title_hint: str | None = None,
) -> tuple[str | None, list[ParsedSentence]]:
    """Convert reassembled _PdfBlock items into ParsedSentence items with 1-based page_num."""
    sentences: list[ParsedSentence] = []
    paragraph_id = 0
    first_heading: str | None = None
    norm_hint = clean_text(chapter_title_hint).lower() if chapter_title_hint else ""

    for blk_idx, blk in enumerate(blocks):
        resolved_level = blk.heading_level
        if (
            resolved_level is None
            and blk_idx == 0
            and norm_hint
            and clean_text(blk.text).lower() == norm_hint
        ):
            resolved_level = 1

        is_heading = resolved_level is not None
        if is_heading and first_heading is None:
            first_heading = blk.text

        if is_heading and len(blk.text) <= MAX_SENTENCE_CHARS:
            chunks = [blk.text] if any(ch.isalnum() for ch in blk.text) else []
        else:
            chunks = split_into_sentences(blk.text)
        if not chunks:
            continue

        for chunk in chunks:
            spans: list[InlineStyleSpan] = []
            if not is_heading and (blk.is_bold or blk.is_italic):
                spans.append(
                    InlineStyleSpan(
                        start=0,
                        end=len(chunk),
                        bold=blk.is_bold,
                        italic=blk.is_italic,
                    )
                )
            sentences.append(
                ParsedSentence(
                    text=chunk,
                    paragraph_id=paragraph_id,
                    is_heading=is_heading,
                    heading_level=resolved_level,
                    is_blockquote=False,
                    bold=blk.is_bold or is_heading,
                    italic=blk.is_italic,
                    spans=spans,
                    image_asset=None,
                    page_num=blk.page_num,
                )
            )
        paragraph_id += 1

    return (first_heading, sentences)


def _render_cover_thumbnail(doc: pymupdf.Document) -> tuple[bytes | None, str | None, str | None]:
    """Render page 0 of the PDF into a crisp, compact JPEG cover thumbnail."""
    try:
        page0 = doc[0]
        rect = page0.rect
        max_dim = max(float(rect.width), float(rect.height), 1.0)
        scale = min(2.0, max(0.5, 720.0 / max_dim))
        pix = page0.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            colorspace=pymupdf.csRGB,
            alpha=False,
        )
        jpg_bytes = pix.tobytes(output="jpeg", jpg_quality=86)
        if jpg_bytes:
            return (jpg_bytes, "jpg", "image/jpeg")
    except Exception:
        pass
    return (None, None, None)


def render_pdf_page_image(
    pdf_path: Path | str,
    page_num: int,
    dpi: int = 160,
) -> tuple[bytes, int]:
    """Render 1-based `page_num` of a PDF into PNG bytes and return (png_bytes, total_page_count)."""
    path = Path(pdf_path)
    if not path.is_file():
        raise PdfParseError(f"PDF file not found: {path}")

    doc = pymupdf.open(str(path), filetype="pdf")
    try:
        if doc.is_encrypted:
            try:
                doc.authenticate("")
            except Exception:
                pass
            if doc.needs_pass:
                raise PdfParseError("Encrypted PDF cannot be rendered.")

        total_pages = doc.page_count
        if page_num < 1 or page_num > total_pages:
            raise ValueError(f"Page {page_num} out of range (1..{total_pages}).")

        clamped_dpi = max(72, min(300, int(dpi)))
        page = doc[page_num - 1]
        pix = page.get_pixmap(
            dpi=clamped_dpi,
            colorspace=pymupdf.csRGB,
            alpha=False,
        )
        return (pix.tobytes(output="png"), total_pages)
    finally:
        doc.close()


def _split_blocks_by_subheadings_for_same_page_toc(
    blocks: list[_PdfBlock],
    sub_entries: list[tuple[str, int]],
) -> list[tuple[str, int, list[_PdfBlock]]]:
    """Split a page range's blocks across multiple TOC entries that start on the same page."""
    if len(sub_entries) <= 1 or not blocks:
        title, lvl = sub_entries[0]
        return [(title, lvl, blocks)]

    split_points: list[tuple[int, str, int]] = [(0, sub_entries[0][0], sub_entries[0][1])]
    search_from = 1
    for title, lvl in sub_entries[1:]:
        target_norm = clean_text(title).lower()
        if not target_norm:
            continue
        matched_idx: int | None = None
        for b_idx in range(search_from, len(blocks)):
            b_norm = clean_text(blocks[b_idx].text).lower()
            if b_norm == target_norm or (
                len(target_norm) >= 4 and (target_norm in b_norm or b_norm in target_norm)
            ):
                matched_idx = b_idx
                break
        if matched_idx is not None:
            split_points.append((matched_idx, title, lvl))
            search_from = matched_idx + 1

    results: list[tuple[str, int, list[_PdfBlock]]] = []
    for idx, (start_b, title, lvl) in enumerate(split_points):
        end_b = split_points[idx + 1][0] if idx + 1 < len(split_points) else len(blocks)
        slice_blocks = blocks[start_b:end_b]
        if slice_blocks:
            results.append((title, lvl, slice_blocks))
    return results


def _build_chapters_from_toc(
    toc_raw: list[list[object]],
    cleaned_pages: list[list[PdfVisualLine]],
    body_em: float,
) -> list[ParsedChapter]:
    """Slice PDF pages into chapters following embedded PDF bookmarks (`doc.get_toc()`)."""
    page_count = len(cleaned_pages)
    valid_entries: list[tuple[int, str, int]] = []
    for entry in toc_raw:
        if len(entry) < 3:
            continue
        raw_lvl = int(entry[0]) if isinstance(entry[0], int) else 1
        raw_title = clean_text(str(entry[1] or ""))
        raw_page_1based = int(entry[2]) if isinstance(entry[2], int) else -1
        if not raw_title or raw_page_1based < 1 or raw_page_1based > page_count:
            continue
        toc_level = max(0, min(3, raw_lvl - 1))
        page_idx = raw_page_1based - 1
        if valid_entries and page_idx < valid_entries[-1][2]:
            continue
        valid_entries.append((toc_level, raw_title, page_idx))

    if not valid_entries:
        return []

    chapters: list[ParsedChapter] = []

    first_toc_page = valid_entries[0][2]
    if first_toc_page > 0:
        front_blocks = _reassemble_pages_into_blocks(cleaned_pages[:first_toc_page], body_em)
        front_heading, front_sentences = _blocks_to_sentences(front_blocks, "Front Matter")
        if front_sentences:
            chapters.append(
                ParsedChapter(
                    chapter_idx=len(chapters),
                    title=front_heading or "Front Matter",
                    sentences=front_sentences,
                    toc_level=0,
                )
            )

    grouped_by_page: list[tuple[int, list[tuple[str, int]]]] = []
    for toc_level, title, page_idx in valid_entries:
        if grouped_by_page and grouped_by_page[-1][0] == page_idx:
            grouped_by_page[-1][1].append((title, toc_level))
        else:
            grouped_by_page.append((page_idx, [(title, toc_level)]))

    for g_idx, (start_page, sub_entries) in enumerate(grouped_by_page):
        end_page = (
            grouped_by_page[g_idx + 1][0] if g_idx + 1 < len(grouped_by_page) else page_count
        )
        range_blocks = _reassemble_pages_into_blocks(
            cleaned_pages[start_page:end_page], body_em
        )
        if not range_blocks:
            continue

        segmented = _split_blocks_by_subheadings_for_same_page_toc(range_blocks, sub_entries)
        for seg_title, seg_level, seg_blocks in segmented:
            _first_h, sentences = _blocks_to_sentences(seg_blocks, chapter_title_hint=seg_title)
            if sentences:
                chapters.append(
                    ParsedChapter(
                        chapter_idx=len(chapters),
                        title=seg_title,
                        sentences=sentences,
                        toc_level=seg_level,
                    )
                )

    return chapters


def _build_chapters_without_toc(
    cleaned_pages: list[list[PdfVisualLine]],
    body_em: float,
    book_title: str,
) -> list[ParsedChapter]:
    """Segment outline-free PDFs by top-level H1 headings or ergonomic page ranges."""
    all_blocks = _reassemble_pages_into_blocks(cleaned_pages, body_em)
    if not all_blocks:
        return []

    has_h1 = any(b.heading_level == 1 for b in all_blocks)
    split_level = (
        1
        if has_h1
        else (2 if sum(1 for b in all_blocks if b.heading_level == 2) >= 2 else None)
    )

    if split_level is not None:
        sections: list[tuple[str, int, list[_PdfBlock]]] = []
        cur_title = "Introduction"
        cur_level = 0
        cur_blocks: list[_PdfBlock] = []

        for blk in all_blocks:
            if blk.heading_level is not None and blk.heading_level <= split_level:
                has_body = any(
                    b.heading_level is None or b.heading_level > split_level
                    for b in cur_blocks
                )
                if cur_blocks and has_body:
                    sections.append((cur_title, cur_level, cur_blocks))
                    cur_blocks = []
                    cur_title = blk.text[:120]
                    cur_level = max(0, blk.heading_level - 1)
                elif not cur_blocks:
                    cur_title = blk.text[:120]
                    cur_level = max(0, blk.heading_level - 1)
            cur_blocks.append(blk)

        if cur_blocks:
            sections.append((cur_title, cur_level, cur_blocks))

        if len(sections) >= 2:
            chapters: list[ParsedChapter] = []
            for sec_title, sec_lvl, sec_blocks in sections:
                first_h, sentences = _blocks_to_sentences(sec_blocks, chapter_title_hint=sec_title)
                if sentences:
                    chapters.append(
                        ParsedChapter(
                            chapter_idx=len(chapters),
                            title=sec_title if sec_title != "Introduction" else (first_h or sec_title),
                            sentences=sentences,
                            toc_level=sec_lvl,
                        )
                    )
            if chapters:
                return chapters

    page_count = len(cleaned_pages)
    if page_count <= 5:
        first_h, sentences = _blocks_to_sentences(all_blocks)
        if not sentences:
            return []
        return [
            ParsedChapter(
                chapter_idx=0,
                title=first_h or book_title or "Page 1",
                sentences=sentences,
                toc_level=0,
            )
        ]

    chapters = []
    for start_idx in range(0, page_count, DEFAULT_PAGES_PER_SECTION):
        end_idx = min(page_count, start_idx + DEFAULT_PAGES_PER_SECTION)
        chunk_blocks = _reassemble_pages_into_blocks(cleaned_pages[start_idx:end_idx], body_em)
        first_h, sentences = _blocks_to_sentences(chunk_blocks)
        if not sentences:
            continue
        page_label = (
            f"Page {start_idx + 1}"
            if start_idx + 1 == end_idx
            else f"Pages {start_idx + 1}–{end_idx}"
        )
        ch_title = f"{first_h} ({page_label})" if first_h and len(first_h) <= 72 else page_label
        chapters.append(
            ParsedChapter(
                chapter_idx=len(chapters),
                title=ch_title,
                sentences=sentences,
                toc_level=0,
            )
        )
    return chapters


def parse_pdf(pdf_path: Path | str, fallback_title: str | None = None) -> ParsedBook:
    """Parse a PDF file into metadata, page-1 cover thumbnail, and 1-based page-tracked chapters."""
    path = Path(pdf_path)
    if not path.is_file():
        raise PdfParseError(f"PDF file not found: {path}")

    try:
        doc = pymupdf.open(str(path), filetype="pdf")
    except Exception as exc:
        raise PdfParseError(f"Invalid or corrupted PDF document: {exc}") from exc

    try:
        if doc.is_encrypted:
            try:
                doc.authenticate("")
            except Exception:
                pass
            if doc.needs_pass:
                raise PdfParseError("Encrypted password-protected PDF files are not supported.")

        total_pages = doc.page_count
        if total_pages == 0:
            raise PdfParseError("Uploaded PDF contains no pages.")

        meta = doc.metadata or {}
        raw_meta_title = clean_text(str(meta.get("title") or ""))
        if raw_meta_title.lower() in _GENERIC_UNTITLED_NAMES:
            raw_meta_title = ""

        raw_author = clean_text(str(meta.get("author") or ""))
        author = raw_author or "Unknown Author"

        cover_bytes, cover_ext, cover_mime = _render_cover_thumbnail(doc)

        pages_data = [
            _extract_visual_lines_for_page(doc[page_idx], page_idx)
            for page_idx in range(total_pages)
        ]
        cleaned_pages = _strip_running_headers_and_footers(pages_data)
        body_em = _estimate_body_font_size(cleaned_pages)

        inferred_p1_title = ""
        if cleaned_pages and cleaned_pages[0]:
            for ln in cleaned_pages[0][:4]:
                if _infer_line_heading_level(ln, body_em) == 1 and len(ln.text) <= 120:
                    inferred_p1_title = ln.text
                    break

        title = (
            raw_meta_title
            or clean_text(fallback_title or "")
            or inferred_p1_title
            or clean_text(path.stem)
            or "Untitled PDF"
        )

        toc_raw = doc.get_toc(simple=True) or []
        chapters = _build_chapters_from_toc(toc_raw, cleaned_pages, body_em)
        if not chapters:
            chapters = _build_chapters_without_toc(cleaned_pages, body_em, title)

        if not chapters:
            raise PdfParseError(
                "No readable text chapters found in PDF (scanned image-only PDFs require OCR)."
            )

        sample_text = " ".join(
            s.text for ch in chapters[:2] for s in ch.sentences[:25]
        )
        language = detect_language_hint(sample_text, default="en")

        return ParsedBook(
            title=title,
            author=author,
            language=language,
            chapters=chapters,
            source_format="pdf",
            page_count=total_pages,
            cover_bytes=cover_bytes,
            cover_ext=cover_ext,
            cover_mime=cover_mime,
        )
    finally:
        doc.close()
