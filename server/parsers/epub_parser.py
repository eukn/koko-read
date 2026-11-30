"""EPUB metadata, cover image, chapter, paragraph, heading, and sentence chunk parser."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import ebooklib
from bs4 import BeautifulSoup, NavigableString, Tag
from ebooklib import epub

MAX_SENTENCE_CHARS = 320

_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_CONTENT_BLOCK_TAGS = frozenset(
    {"p", "div", "blockquote", "li", "pre", "section", "article", "header"}
)
_ALL_BLOCK_TAGS = _HEADING_TAGS | _CONTENT_BLOCK_TAGS
_HEADING_CLASS_KEYWORDS = ("chapter-title", "chapter_title", "chaptertitle", "heading", "title")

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
_SENTENCE_SPLIT_PATTERN = re.compile(
    r'(?:(?<=[.!?…])|(?<=[.!?…]["\'”’)\]]))\s+(?=[^\sa-z])'
)
_ZERO_WIDTH_PATTERN = re.compile(r"[\u0000\u200b-\u200d\ufeff]")
_WHITESPACE_PATTERN = re.compile(r"\s+")


class EpubParseError(ValueError):
    """Raised when an uploaded EPUB cannot be parsed or contains no readable text."""


@dataclass(slots=True)
class ParsedSentence:
    """Single clean sentence with paragraph grouping and heading flag."""

    text: str
    paragraph_id: int
    is_heading: bool


@dataclass(slots=True)
class ParsedChapter:
    """Extracted chapter with ordered structured sentences."""

    chapter_idx: int
    title: str
    sentences: list[ParsedSentence]


@dataclass(slots=True)
class ParsedBook:
    """Extracted EPUB metadata, optional cover binary, and chapters."""

    title: str
    author: str
    language: str
    chapters: list[ParsedChapter]
    cover_bytes: bytes | None = None
    cover_ext: str | None = None
    cover_mime: str | None = None


def clean_text(raw: str) -> str:
    """Normalize whitespace and strip invisible control characters."""
    cleaned = _ZERO_WIDTH_PATTERN.sub("", raw.replace("\u00a0", " "))
    return _WHITESPACE_PATTERN.sub(" ", cleaned).strip()


def _split_long_sentence(sentence: str, max_chars: int = MAX_SENTENCE_CHARS) -> list[str]:
    """Break overly long clauses on natural punctuation or word boundaries for TTS."""
    if len(sentence) <= max_chars:
        return [sentence]

    clause_parts = re.split(r"(?<=[;:—])\s+", sentence)
    if len(clause_parts) > 1:
        merged: list[str] = []
        current = ""
        for part in clause_parts:
            candidate = f"{current} {part}".strip() if current else part
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    merged.extend(_split_long_sentence(current, max_chars))
                current = part
        if current:
            merged.extend(_split_long_sentence(current, max_chars))
        return merged

    comma_parts = re.split(r"(?<=,)\s+", sentence)
    if len(comma_parts) > 1:
        merged = []
        current = ""
        for part in comma_parts:
            candidate = f"{current} {part}".strip() if current else part
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    merged.append(current)
                if len(part) > max_chars:
                    merged.extend(_split_by_words(part, max_chars))
                    current = ""
                else:
                    current = part
        if current:
            merged.append(current)
        return merged

    return _split_by_words(sentence, max_chars)


def _split_by_words(text: str, max_chars: int) -> list[str]:
    words = text.split()
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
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


def split_into_sentences(paragraph: str) -> list[str]:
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
        restored = clean_text(raw.replace("\u0000", "."))
        if not restored or not any(ch.isalnum() for ch in restored):
            continue
        for chunk in _split_long_sentence(restored):
            if any(ch.isalnum() for ch in chunk):
                results.append(chunk)
    return results


def _detect_image_format(
    data: bytes, media_type: str | None, file_name: str | None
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

    mime = (media_type or "").lower().strip()
    if mime == "image/png":
        return ("png", "image/png")
    if mime in {"image/jpeg", "image/jpg"}:
        return ("jpg", "image/jpeg")
    if mime == "image/gif":
        return ("gif", "image/gif")
    if mime == "image/webp":
        return ("webp", "image/webp")

    ext = Path(file_name or "").suffix.lower().lstrip(".")
    if ext in {"png", "gif", "webp"}:
        return (ext, f"image/{ext}")
    return ("jpg", "image/jpeg")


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
        if "html" in media_type.lower() or "xml" in media_type.lower():
            continue
        ext, mime = _detect_image_format(content, media_type, item.get_name())
        return (content, ext, mime)

    return (None, None, None)


def _build_toc_title_map(toc: Any) -> dict[str, str]:
    """Flatten book.toc into a mapping of normalized file_name -> chapter title."""
    mapping: dict[str, str] = {}

    def _walk(node: Any) -> None:
        if node is None:
            return
        if isinstance(node, epub.Link):
            href = unquote((node.href or "").split("#", 1)[0]).strip()
            if href and node.title and href not in mapping:
                mapping[posixpath.normpath(href)] = clean_text(node.title)
        elif isinstance(node, epub.EpubHtml):
            name = (node.get_name() or "").split("#", 1)[0].strip()
            if name and node.title and name not in mapping:
                mapping[posixpath.normpath(name)] = clean_text(node.title)
        elif isinstance(node, (list, tuple)):
            if (
                len(node) == 2
                and isinstance(node[0], epub.Section)
                and isinstance(node[1], (list, tuple))
            ):
                section, children = node
                href = unquote((getattr(section, "href", "") or "").split("#", 1)[0]).strip()
                if href and section.title and href not in mapping:
                    mapping[posixpath.normpath(href)] = clean_text(section.title)
                for child in children:
                    _walk(child)
            else:
                for elem in node:
                    _walk(elem)

    _walk(toc)
    return mapping


def _tag_looks_like_title_block(tag: Tag, is_first_block: bool) -> bool:
    """Detect non-<h1..h6> chapter title blocks via epub:type, role, or CSS class."""
    name = (tag.name or "").lower()
    if name in _HEADING_TAGS:
        return True

    epub_type = str(tag.get("epub:type") or "").lower()
    role = str(tag.get("role") or "").lower()
    if "title" in epub_type or "heading" in role:
        return True

    if is_first_block:
        classes = tag.get("class") or []
        if isinstance(classes, str):
            classes = [classes]
        joined = " ".join(str(c).lower() for c in classes)
        if any(kw in joined for kw in _HEADING_CLASS_KEYWORDS):
            return True
    return False


def _collect_structured_blocks(container: Tag, inherited_heading: bool = False) -> list[tuple[str, bool]]:
    """Walk DOM container and emit ordered (block_text, is_heading) leaf blocks."""
    emitted: list[tuple[str, bool]] = []
    inline_parts: list[str] = []

    def flush_inline() -> None:
        if not inline_parts:
            return
        combined = clean_text(" ".join(inline_parts))
        inline_parts.clear()
        if combined and any(ch.isalnum() for ch in combined):
            emitted.append((combined, inherited_heading))

    for child in container.children:
        if isinstance(child, NavigableString):
            txt = str(child)
            if txt.strip():
                inline_parts.append(txt)
            continue

        if not isinstance(child, Tag):
            continue

        tag_name = (child.name or "").lower()
        if tag_name == "br":
            inline_parts.append(" ")
            continue

        if tag_name in _ALL_BLOCK_TAGS:
            flush_inline()
            is_first = len(emitted) == 0
            block_is_heading = inherited_heading or _tag_looks_like_title_block(child, is_first)

            has_nested_block = any(
                isinstance(desc, Tag) and (desc.name or "").lower() in _ALL_BLOCK_TAGS
                for desc in child.descendants
            )
            if has_nested_block:
                emitted.extend(_collect_structured_blocks(child, inherited_heading=block_is_heading))
            else:
                text = clean_text(child.get_text(" ", strip=True))
                if text and any(ch.isalnum() for ch in text):
                    emitted.append((text, block_is_heading))
        else:
            # Inline element (<em>, <strong>, <span>, <a>, etc.)
            txt = child.get_text(" ", strip=True)
            if txt:
                inline_parts.append(txt)

    flush_inline()
    return emitted


def _extract_html_sentences_and_heading(
    html_bytes: bytes, chapter_title_hint: str | None = None
) -> tuple[str | None, list[ParsedSentence]]:
    """Extract first heading and ordered ParsedSentence items with paragraph_id and is_heading."""
    soup = BeautifulSoup(html_bytes, "html.parser")

    for tag in soup.find_all(["script", "style", "noscript", "svg", "head", "nav"]):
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

    raw_blocks = _collect_structured_blocks(root, inherited_heading=False)

    parsed_sentences: list[ParsedSentence] = []
    paragraph_id = 0
    normalized_hint = clean_text(chapter_title_hint).lower() if chapter_title_hint else ""

    for blk_idx, (block_text, block_is_heading) in enumerate(raw_blocks):
        is_heading = block_is_heading or (
            blk_idx == 0
            and bool(normalized_hint)
            and clean_text(block_text).lower() == normalized_hint
        )
        if is_heading and len(block_text) <= MAX_SENTENCE_CHARS:
            cleaned_heading = clean_text(block_text)
            chunk_texts = (
                [cleaned_heading]
                if cleaned_heading and any(ch.isalnum() for ch in cleaned_heading)
                else []
            )
        else:
            chunk_texts = split_into_sentences(block_text)
        if not chunk_texts:
            continue

        for sentence_text in chunk_texts:
            parsed_sentences.append(
                ParsedSentence(
                    text=sentence_text,
                    paragraph_id=paragraph_id,
                    is_heading=is_heading,
                )
            )
        paragraph_id += 1

    return (first_heading, parsed_sentences)


def parse_epub(epub_path: Path | str, fallback_title: str | None = None) -> ParsedBook:
    """Parse an EPUB file into metadata, optional cover image, and structured chapters."""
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
    language = clean_text(str(languages[0][0])) if languages and languages[0][0] else "en"

    cover_bytes, cover_ext, cover_mime = _extract_cover(book)
    toc_titles = _build_toc_title_map(book.toc)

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
    for doc in ordered_docs:
        raw_html = doc.get_content()
        if not raw_html:
            continue

        norm_name = posixpath.normpath(doc.get_name() or "")
        doc_title_attr = clean_text(getattr(doc, "title", "") or "")
        title_hint = toc_titles.get(norm_name) or (
            doc_title_attr if doc_title_attr and doc_title_attr != norm_name else None
        )

        heading, sentences = _extract_html_sentences_and_heading(
            raw_html, chapter_title_hint=title_hint
        )
        if not sentences:
            continue

        ch_title = title_hint or heading or f"Chapter {len(chapters) + 1}"

        chapters.append(
            ParsedChapter(
                chapter_idx=len(chapters),
                title=ch_title,
                sentences=sentences,
            )
        )

    if not chapters:
        raise EpubParseError("No readable text chapters found in EPUB.")

    return ParsedBook(
        title=title,
        author=author,
        language=language,
        chapters=chapters,
        cover_bytes=cover_bytes,
        cover_ext=cover_ext,
        cover_mime=cover_mime,
    )
