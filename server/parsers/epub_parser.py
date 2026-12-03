# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rich EPUB parser: metadata, cover, inline chapter images, formatting spans, TOC, and sentences."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import ebooklib
from bs4 import BeautifulSoup, NavigableString, Tag
from ebooklib import epub

from parsers.common import (
    MAX_SENTENCE_CHARS,
    STYLE_BOLD,
    STYLE_ITALIC,
    DocumentParseError,
    ParsedBook,
    ParsedChapter,
    ParsedSentence,
    clean_text,
    detect_image_format,
    detect_language_hint,
    normalize_styled_segments,
    slice_sentence_spans,
    split_into_sentences,
)

_HEADING_LEVEL_BY_TAG: dict[str, int] = {
    "h1": 1,
    "h2": 2,
    "h3": 3,
    "h4": 4,
    "h5": 5,
    "h6": 6,
}
_HEADING_TAGS = frozenset(_HEADING_LEVEL_BY_TAG.keys())
_CONTENT_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "blockquote",
        "li",
        "pre",
        "section",
        "article",
        "header",
        "figure",
        "figcaption",
    }
)
_ALL_BLOCK_TAGS = _HEADING_TAGS | _CONTENT_BLOCK_TAGS
_HEADING_CLASS_KEYWORDS = ("chapter-title", "chapter_title", "chaptertitle", "heading", "title")
_BOLD_INLINE_TAGS = frozenset({"b", "strong"})
_ITALIC_INLINE_TAGS = frozenset({"i", "em", "cite", "dfn"})
_IMAGE_TAGS = frozenset({"img", "image"})
_UNSAFE_PATH_CHARS_RE = re.compile(r"[^A-Za-z0-9._/-]+")


class EpubParseError(DocumentParseError):
    """Raised when an uploaded EPUB cannot be parsed or contains no readable text."""


@dataclass(slots=True)
class _HtmlBlock:
    text: str
    flags: list[int]
    heading_level: int | None = None
    is_blockquote: bool = False
    images_before: list[str] = field(default_factory=list)


def _sanitize_asset_rel_path(raw_archive_path: str) -> str:
    """Normalize an EPUB internal image path into a safe relative POSIX path."""
    cleaned = posixpath.normpath(unquote(raw_archive_path).replace("\\", "/")).lstrip("/")
    parts = [p for p in cleaned.split("/") if p and p not in {".", ".."}]
    if not parts:
        return "image.jpg"
    safe_parts = [_UNSAFE_PATH_CHARS_RE.sub("_", part) for part in parts]
    return "/".join(safe_parts)


def _build_archive_image_lookup(book: epub.EpubBook) -> dict[str, tuple[str, bytes]]:
    """Map normalized EPUB item paths -> (safe_asset_rel_path, raw_bytes) for all image items."""
    lookup: dict[str, tuple[str, bytes]] = {}
    used_safe_paths: set[str] = set()

    for item in book.get_items():
        media_type = (getattr(item, "media_type", "") or "").lower()
        is_image = (
            item.get_type() in {ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER}
            or media_type.startswith("image/")
        )
        if not is_image or "html" in media_type or (media_type.endswith("xml") and "svg" not in media_type):
            continue

        raw_name = item.get_name() or ""
        content = item.get_content()
        if not raw_name or not content:
            continue

        norm_key = posixpath.normpath(unquote(raw_name).replace("\\", "/")).lstrip("/")
        safe_rel = _sanitize_asset_rel_path(norm_key)
        if safe_rel in used_safe_paths and norm_key not in lookup:
            stem = Path(safe_rel).stem
            suffix = Path(safe_rel).suffix or ".jpg"
            parent = posixpath.dirname(safe_rel)
            idx = 2
            while True:
                candidate = f"{parent}/{stem}_{idx}{suffix}".lstrip("/")
                if candidate not in used_safe_paths:
                    safe_rel = candidate
                    break
                idx += 1

        used_safe_paths.add(safe_rel)
        lookup[norm_key] = (safe_rel, content)
        # Also index case-insensitively and by basename fallback when unique
        lookup.setdefault(norm_key.lower(), (safe_rel, content))

    return lookup


def _resolve_doc_image_src(
    raw_src: str,
    doc_name: str,
    image_lookup: dict[str, tuple[str, bytes]],
    referenced_assets: dict[str, bytes],
) -> str | None:
    """Resolve an HTML <img> / SVG <image> src relative to `doc_name` and register its bytes."""
    src_clean = unquote((raw_src or "").split("#", 1)[0].split("?", 1)[0]).strip()
    if not src_clean or src_clean.startswith(("data:", "http://", "https://")):
        return None

    base_dir = posixpath.dirname(doc_name.replace("\\", "/"))
    joined = posixpath.normpath(posixpath.join(base_dir, src_clean)).lstrip("/")
    while joined.startswith("../"):
        joined = joined[3:]

    candidates = [
        joined,
        joined.lower(),
        posixpath.normpath(src_clean).lstrip("/"),
        posixpath.normpath(src_clean).lstrip("/").lower(),
    ]
    for key in candidates:
        matched = image_lookup.get(key)
        if matched is not None:
            safe_rel, data = matched
            referenced_assets[safe_rel] = data
            return safe_rel

    # Last-resort basename match if unambiguous
    target_base = posixpath.basename(joined).lower()
    if target_base:
        basename_matches = {
            val[0]: val[1]
            for k, val in image_lookup.items()
            if posixpath.basename(k).lower() == target_base
        }
        if len(basename_matches) == 1:
            safe_rel, data = next(iter(basename_matches.items()))
            referenced_assets[safe_rel] = data
            return safe_rel

    return None


def _extract_cover(book: epub.EpubBook) -> tuple[bytes | None, str | None, str | None]:
    """Locate cover image bytes across EPUB2/EPUB3 conventions."""
    candidates: list[Any] = []

    for item in book.get_items_of_type(ebooklib.ITEM_COVER):
        media_type = getattr(item, "media_type", "") or ""
        if media_type.startswith("image/") or not media_type.endswith("xml"):
            candidates.append(item)

    for _val, attrs in book.get_metadata("OPF", "cover"):
        cover_id = (attrs or {}).get("content")
        if cover_id:
            item = book.get_item_with_id(cover_id)
            if item is not None:
                candidates.append(item)

    image_items = list(book.get_items_of_type(ebooklib.ITEM_IMAGE))
    for item in image_items:
        ident = f"{item.get_id()} {item.get_name()}".lower()
        if "cover" in ident:
            candidates.append(item)

    items_by_norm_name = {
        posixpath.normpath(it.get_name()): it for it in image_items if it.get_name()
    }
    for doc in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        doc_ident = f"{doc.get_id()} {doc.get_name()}".lower()
        if "cover" in doc_ident:
            soup = BeautifulSoup(doc.get_content(), "html.parser")
            img_tag = soup.find("img") or soup.find("image")
            if img_tag:
                src = img_tag.get("src") or img_tag.get("xlink:href") or img_tag.get("href")
                if isinstance(src, str) and src:
                    base_dir = posixpath.dirname(doc.get_name() or "")
                    resolved = posixpath.normpath(posixpath.join(base_dir, unquote(src)))
                    matched = items_by_norm_name.get(resolved) or items_by_norm_name.get(
                        unquote(src).lstrip("/")
                    )
                    if matched is not None:
                        candidates.append(matched)

    for item in candidates:
        content = item.get_content()
        if not content:
            continue
        media_type = getattr(item, "media_type", "") or ""
        if "html" in media_type.lower() or (
            "xml" in media_type.lower() and "svg" not in media_type.lower()
        ):
            continue
        ext, mime = detect_image_format(content, media_type, item.get_name())
        return (content, ext, mime)

    return (None, None, None)


def _build_toc_metadata_map(toc: Any) -> dict[str, tuple[str, int]]:
    """Flatten book.toc into normalized file_name -> (chapter_title, toc_level)."""
    mapping: dict[str, tuple[str, int]] = {}

    def _record(raw_href: str, raw_title: str | None, depth: int) -> None:
        href = unquote((raw_href or "").split("#", 1)[0]).strip()
        cleaned = clean_text(raw_title or "")
        if href and cleaned:
            norm = posixpath.normpath(href)
            if norm not in mapping:
                mapping[norm] = (cleaned, max(0, min(3, depth)))

    def _walk(node: Any, depth: int = 0) -> None:
        if node is None:
            return
        if isinstance(node, epub.Link):
            _record(node.href or "", node.title, depth)
        elif isinstance(node, epub.EpubHtml):
            _record(node.get_name() or "", node.title, depth)
        elif isinstance(node, (list, tuple)):
            if (
                len(node) == 2
                and isinstance(node[0], (epub.Section, epub.Link))
                and isinstance(node[1], (list, tuple))
            ):
                section, children = node
                _record(getattr(section, "href", "") or "", getattr(section, "title", ""), depth)
                for child in children:
                    _walk(child, depth + 1)
            else:
                for elem in node:
                    _walk(elem, depth)

    _walk(toc, 0)
    return mapping


def _infer_tag_heading_level(tag: Tag, is_first_block: bool) -> int | None:
    """Return heading level (1..6) for HTML heading or semantic title blocks, else None."""
    name = (tag.name or "").lower()
    if name in _HEADING_LEVEL_BY_TAG:
        return _HEADING_LEVEL_BY_TAG[name]

    role = str(tag.get("role") or "").lower()
    if "heading" in role:
        aria_level = str(tag.get("aria-level") or "").strip()
        if aria_level.isdigit():
            return max(1, min(6, int(aria_level)))
        return 2

    epub_type = str(tag.get("epub:type") or "").lower()
    if "subtitle" in epub_type:
        return 2
    if "title" in epub_type:
        return 1

    if is_first_block:
        classes = tag.get("class") or []
        if isinstance(classes, str):
            classes = [classes]
        joined = " ".join(str(c).lower() for c in classes)
        if any(kw in joined for kw in _HEADING_CLASS_KEYWORDS):
            return 1

    return None


def _tag_inline_style_mask(tag: Tag, parent_mask: int) -> int:
    """Compute inline bold/italic style bitmask for an HTML element."""
    mask = parent_mask
    name = (tag.name or "").lower()
    if name in _BOLD_INLINE_TAGS:
        mask |= STYLE_BOLD
    if name in _ITALIC_INLINE_TAGS:
        mask |= STYLE_ITALIC

    inline_css = str(tag.get("style") or "").lower()
    if inline_css:
        if "font-style" in inline_css and ("italic" in inline_css or "oblique" in inline_css):
            mask |= STYLE_ITALIC
        if "font-weight" in inline_css and any(
            w in inline_css for w in ("bold", "600", "700", "800", "900")
        ):
            mask |= STYLE_BOLD

    return mask


def _extract_image_src_from_tag(tag: Tag) -> str | None:
    """Extract raw image href/src from <img> or SVG <image>."""
    name = (tag.name or "").lower()
    if name not in _IMAGE_TAGS:
        return None
    for attr in ("src", "href", "xlink:href"):
        val = tag.get(attr)
        if isinstance(val, str) and val.strip():
            return val.strip()
    # Handle namespaced xlink attributes parsed by html.parser
    for k, v in (tag.attrs or {}).items():
        if k.lower().endswith(":href") and isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _collect_inline_segments_and_images(
    node: Tag,
    style_mask: int,
    doc_name: str,
    image_lookup: dict[str, tuple[str, bytes]],
    referenced_assets: dict[str, bytes],
    out_segments: list[tuple[str, int]],
    out_images: list[str],
) -> None:
    """Walk a leaf block element collecting styled text segments and any embedded <img>/<image>."""
    current_mask = _tag_inline_style_mask(node, style_mask)

    direct_src = _extract_image_src_from_tag(node)
    if direct_src:
        resolved = _resolve_doc_image_src(direct_src, doc_name, image_lookup, referenced_assets)
        if resolved and (not out_images or out_images[-1] != resolved):
            out_images.append(resolved)
        return

    for child in node.children:
        if isinstance(child, NavigableString):
            txt = str(child)
            if txt:
                out_segments.append((txt, current_mask))
        elif isinstance(child, Tag):
            cname = (child.name or "").lower()
            if cname == "br":
                out_segments.append((" ", current_mask))
            elif cname == "svg":
                for img_desc in child.find_all(["image", "img"]):
                    raw_src = _extract_image_src_from_tag(img_desc)
                    if raw_src:
                        resolved = _resolve_doc_image_src(
                            raw_src, doc_name, image_lookup, referenced_assets
                        )
                        if resolved and (not out_images or out_images[-1] != resolved):
                            out_images.append(resolved)
            else:
                _collect_inline_segments_and_images(
                    child,
                    current_mask,
                    doc_name,
                    image_lookup,
                    referenced_assets,
                    out_segments,
                    out_images,
                )


def _collect_rich_blocks(
    container: Tag,
    doc_name: str,
    image_lookup: dict[str, tuple[str, bytes]],
    referenced_assets: dict[str, bytes],
    inherited_heading_level: int | None = None,
    inherited_blockquote: bool = False,
    inherited_style_mask: int = 0,
    pending_images: list[str] | None = None,
) -> tuple[list[_HtmlBlock], list[str]]:
    """Walk DOM container emitting ordered _HtmlBlock items and trailing chapter images."""
    emitted: list[_HtmlBlock] = []
    carry_images: list[str] = list(pending_images) if pending_images else []
    inline_segments: list[tuple[str, int]] = []

    def _push_unique_img(asset_path: str) -> None:
        if asset_path and (not carry_images or carry_images[-1] != asset_path):
            carry_images.append(asset_path)

    def flush_inline() -> None:
        if not inline_segments:
            return
        norm_text, norm_flags = normalize_styled_segments(inline_segments)
        inline_segments.clear()
        if norm_text and any(ch.isalnum() for ch in norm_text):
            imgs = list(carry_images)
            carry_images.clear()
            emitted.append(
                _HtmlBlock(
                    text=norm_text,
                    flags=norm_flags,
                    heading_level=inherited_heading_level,
                    is_blockquote=inherited_blockquote,
                    images_before=imgs,
                )
            )

    for child in container.children:
        if isinstance(child, NavigableString):
            txt = str(child)
            if txt.strip():
                inline_segments.append((txt, inherited_style_mask))
            elif txt and inline_segments:
                inline_segments.append((" ", inherited_style_mask))
            continue

        if not isinstance(child, Tag):
            continue

        tag_name = (child.name or "").lower()
        if tag_name == "br":
            inline_segments.append((" ", inherited_style_mask))
            continue

        if tag_name in _IMAGE_TAGS:
            flush_inline()
            raw_src = _extract_image_src_from_tag(child)
            if raw_src:
                resolved = _resolve_doc_image_src(
                    raw_src, doc_name, image_lookup, referenced_assets
                )
                if resolved:
                    _push_unique_img(resolved)
            continue

        if tag_name == "svg":
            flush_inline()
            for img_desc in child.find_all(["image", "img"]):
                raw_src = _extract_image_src_from_tag(img_desc)
                if raw_src:
                    resolved = _resolve_doc_image_src(
                        raw_src, doc_name, image_lookup, referenced_assets
                    )
                    if resolved:
                        _push_unique_img(resolved)
            continue

        if tag_name in _ALL_BLOCK_TAGS:
            flush_inline()
            is_first = len(emitted) == 0
            own_level = _infer_tag_heading_level(child, is_first)
            effective_level = (
                own_level if own_level is not None else inherited_heading_level
            )
            effective_bq = inherited_blockquote or (tag_name == "blockquote")
            effective_style = _tag_inline_style_mask(child, inherited_style_mask)

            has_nested_block = any(
                isinstance(desc, Tag) and (desc.name or "").lower() in _ALL_BLOCK_TAGS
                for desc in child.descendants
            )
            if has_nested_block:
                nested_blocks, carry_images = _collect_rich_blocks(
                    child,
                    doc_name=doc_name,
                    image_lookup=image_lookup,
                    referenced_assets=referenced_assets,
                    inherited_heading_level=effective_level,
                    inherited_blockquote=effective_bq,
                    inherited_style_mask=effective_style,
                    pending_images=carry_images,
                )
                emitted.extend(nested_blocks)
            else:
                leaf_segments: list[tuple[str, int]] = []
                leaf_images: list[str] = []
                _collect_inline_segments_and_images(
                    child,
                    effective_style,
                    doc_name,
                    image_lookup,
                    referenced_assets,
                    leaf_segments,
                    leaf_images,
                )
                for img_rel in leaf_images:
                    _push_unique_img(img_rel)

                norm_text, norm_flags = normalize_styled_segments(leaf_segments)
                if norm_text and any(ch.isalnum() for ch in norm_text):
                    imgs = list(carry_images)
                    carry_images.clear()
                    emitted.append(
                        _HtmlBlock(
                            text=norm_text,
                            flags=norm_flags,
                            heading_level=effective_level,
                            is_blockquote=effective_bq,
                            images_before=imgs,
                        )
                    )
        else:
            # Inline element (<em>, <strong>, <span>, <a>, etc.)
            sub_images: list[str] = []
            _collect_inline_segments_and_images(
                child,
                inherited_style_mask,
                doc_name,
                image_lookup,
                referenced_assets,
                inline_segments,
                sub_images,
            )
            for img_rel in sub_images:
                _push_unique_img(img_rel)

    flush_inline()
    return (emitted, carry_images)


def _extract_html_rich_content(
    html_bytes: bytes,
    doc_name: str,
    image_lookup: dict[str, tuple[str, bytes]],
    referenced_assets: dict[str, bytes],
    chapter_title_hint: str | None = None,
    carry_in_images: list[str] | None = None,
) -> tuple[str | None, list[ParsedSentence], list[str]]:
    """Extract first heading, rich ParsedSentence items, and any trailing images for a spine HTML."""
    soup = BeautifulSoup(html_bytes, "html.parser")

    # Preserve <svg> so SVG-wrapped <image> illustrations are captured; strip scripts/styles/nav/ruby-rt
    for tag in soup.find_all(["script", "style", "noscript", "head", "nav", "rt", "rp"]):
        tag.decompose()

    for nav_like in soup.find_all(attrs={"epub:type": "toc"}):
        nav_like.decompose()

    root = soup.body if soup.body is not None else soup

    first_heading: str | None = None
    for h_tag in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        h_text = clean_text(h_tag.get_text(" ", strip=True))
        if h_text and any(ch.isalnum() for ch in h_text):
            first_heading = h_text
            break

    rich_blocks, trailing_images = _collect_rich_blocks(
        root,
        doc_name=doc_name,
        image_lookup=image_lookup,
        referenced_assets=referenced_assets,
        pending_images=carry_in_images,
    )

    parsed_sentences: list[ParsedSentence] = []
    paragraph_id = 0
    normalized_hint = clean_text(chapter_title_hint).lower() if chapter_title_hint else ""

    for blk_idx, blk in enumerate(rich_blocks):
        resolved_level = blk.heading_level
        if (
            resolved_level is None
            and blk_idx == 0
            and bool(normalized_hint)
            and clean_text(blk.text).lower() == normalized_hint
        ):
            resolved_level = 1

        is_heading = resolved_level is not None
        if is_heading and len(blk.text) <= MAX_SENTENCE_CHARS:
            cleaned_heading = clean_text(blk.text)
            chunk_texts = (
                [cleaned_heading]
                if cleaned_heading and any(ch.isalnum() for ch in cleaned_heading)
                else []
            )
        else:
            chunk_texts = split_into_sentences(blk.text)
        if not chunk_texts:
            if blk.images_before:
                trailing_images = blk.images_before + trailing_images
            continue

        sliced = slice_sentence_spans(blk.text, blk.flags, chunk_texts)
        for chunk_idx, (sentence_text, spans, has_bold, has_italic) in enumerate(sliced):
            imgs = blk.images_before if chunk_idx == 0 else []
            parsed_sentences.append(
                ParsedSentence(
                    text=sentence_text,
                    paragraph_id=paragraph_id,
                    is_heading=is_heading,
                    heading_level=resolved_level,
                    is_blockquote=blk.is_blockquote,
                    bold=has_bold or is_heading,
                    italic=has_italic,
                    spans=spans,
                    image_asset=imgs[0] if imgs else None,
                    image_assets=imgs,
                    page_num=None,
                )
            )
        paragraph_id += 1

    return (first_heading, parsed_sentences, trailing_images)


def parse_epub(epub_path: Path | str, fallback_title: str | None = None) -> ParsedBook:
    """Parse an EPUB file into metadata, cover image, inline chapter assets, and rich chapters."""
    path = Path(epub_path)
    if not path.is_file():
        raise EpubParseError(f"EPUB file not found: {path}")

    try:
        book = epub.read_epub(str(path), options={"ignore_ncx": True})
    except Exception as exc:
        raise EpubParseError(f"Invalid or corrupted EPUB archive: {exc}") from exc

    titles = book.get_metadata("DC", "title")
    title = clean_text(str(titles[0][0])) if titles and titles[0][0] else ""
    if not title:
        title = clean_text(fallback_title or path.stem) or "Untitled Book"

    creators = book.get_metadata("DC", "creator")
    authors = [clean_text(str(c[0])) for c in creators if c and c[0] and clean_text(str(c[0]))]
    author = ", ".join(authors) if authors else "Unknown Author"

    languages = book.get_metadata("DC", "language")
    raw_language = clean_text(str(languages[0][0])) if languages and languages[0][0] else ""

    cover_bytes, cover_ext, cover_mime = _extract_cover(book)
    toc_meta = _build_toc_metadata_map(book.toc)
    image_lookup = _build_archive_image_lookup(book)
    referenced_assets: dict[str, bytes] = {}

    ordered_docs: list[Any] = []
    seen_ids: set[str] = set()
    for spine_entry in book.spine or []:
        item_id = spine_entry[0] if isinstance(spine_entry, tuple) else spine_entry
        if isinstance(item_id, str):
            item = book.get_item_with_id(item_id)
        else:
            item = item_id
        if item is None or isinstance(item, epub.EpubNav):
            continue
        if item.get_type() == ebooklib.ITEM_DOCUMENT and item.get_id() not in seen_ids:
            seen_ids.add(item.get_id())
            ordered_docs.append(item)

    if not ordered_docs:
        for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
            if isinstance(item, epub.EpubNav):
                continue
            if item.get_id() not in seen_ids:
                seen_ids.add(item.get_id())
                ordered_docs.append(item)

    chapters: list[ParsedChapter] = []
    orphan_plate_images: list[str] = []

    for doc in ordered_docs:
        raw_html = doc.get_content()
        if not raw_html:
            continue

        raw_doc_name = doc.get_name() or ""
        norm_name = posixpath.normpath(raw_doc_name)
        doc_ident_lower = f"{doc.get_id()} {raw_doc_name}".lower()

        toc_entry = toc_meta.get(norm_name)
        toc_title = toc_entry[0] if toc_entry else None
        toc_level = toc_entry[1] if toc_entry else 0

        doc_title_attr = clean_text(getattr(doc, "title", "") or "")
        title_hint = toc_title or (
            doc_title_attr if doc_title_attr and doc_title_attr != norm_name else None
        )

        heading, sentences, trailing_imgs = _extract_html_rich_content(
            raw_html,
            doc_name=raw_doc_name,
            image_lookup=image_lookup,
            referenced_assets=referenced_assets,
            chapter_title_hint=title_hint,
            carry_in_images=orphan_plate_images,
        )
        orphan_plate_images = []

        if not sentences:
            # Skip carrying cover-wrapper HTML images if already extracted as book cover
            if trailing_imgs and "cover" not in doc_ident_lower:
                orphan_plate_images.extend(trailing_imgs)
            continue

        ch_title = title_hint or heading or f"Chapter {len(chapters) + 1}"

        chapters.append(
            ParsedChapter(
                chapter_idx=len(chapters),
                title=ch_title,
                sentences=sentences,
                toc_level=toc_level,
                trailing_images=trailing_imgs,
            )
        )

    if orphan_plate_images and chapters:
        chapters[-1].trailing_images.extend(orphan_plate_images)

    if not chapters:
        raise EpubParseError("No readable text chapters found in EPUB.")

    if raw_language:
        language = raw_language
    else:
        sample_text = " ".join(
            s.text for ch in chapters[:2] for s in ch.sentences[:25]
        )
        language = detect_language_hint(sample_text, default="en")

    return ParsedBook(
        title=title,
        author=author,
        language=language,
        chapters=chapters,
        source_format="epub",
        page_count=None,
        cover_bytes=cover_bytes,
        cover_ext=cover_ext,
        cover_mime=cover_mime,
        assets=referenced_assets,
    )
