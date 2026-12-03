# SPDX-License-Identifier: AGPL-3.0-or-later
"""SQLite (WAL) database schema and persistence layer for KokoRead."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DEFAULT_MODEL_ID, DEFAULT_VOICE


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS books (
    book_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'Unknown Author',
    language TEXT NOT NULL DEFAULT 'en',
    format TEXT NOT NULL DEFAULT 'epub',
    page_count INTEGER,
    epub_path TEXT NOT NULL,
    cover_path TEXT,
    cover_mime TEXT,
    chapter_count INTEGER NOT NULL DEFAULT 0,
    total_sentences INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id TEXT NOT NULL,
    chapter_idx INTEGER NOT NULL,
    title TEXT NOT NULL,
    toc_level INTEGER NOT NULL DEFAULT 0,
    trailing_images_json TEXT,
    sentence_count INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE,
    UNIQUE (book_id, chapter_idx)
);

CREATE TABLE IF NOT EXISTS sentences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id TEXT NOT NULL,
    chapter_idx INTEGER NOT NULL,
    sentence_idx INTEGER NOT NULL,
    paragraph_id INTEGER NOT NULL DEFAULT 0,
    is_heading INTEGER NOT NULL DEFAULT 0,
    heading_level INTEGER,
    is_blockquote INTEGER NOT NULL DEFAULT 0,
    is_bold INTEGER NOT NULL DEFAULT 0,
    is_italic INTEGER NOT NULL DEFAULT 0,
    spans_json TEXT,
    image_asset TEXT,
    image_assets_json TEXT,
    page_num INTEGER,
    text TEXT NOT NULL,
    duration_ms INTEGER,
    FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE,
    FOREIGN KEY (book_id, chapter_idx) REFERENCES chapters(book_id, chapter_idx) ON DELETE CASCADE,
    UNIQUE (book_id, chapter_idx, sentence_idx)
);

CREATE TABLE IF NOT EXISTS progress (
    book_id TEXT PRIMARY KEY,
    chapter_idx INTEGER NOT NULL DEFAULT 0,
    sentence_idx INTEGER NOT NULL DEFAULT 0,
    model TEXT,
    voice TEXT NOT NULL DEFAULT 'af_maple',
    speed REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audio_cache (
    book_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    voice TEXT NOT NULL,
    chapter_idx INTEGER NOT NULL,
    sentence_idx INTEGER NOT NULL,
    effective_speed REAL NOT NULL,
    duration_ms INTEGER NOT NULL,
    opus_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (book_id, model_id, voice, chapter_idx, sentence_idx),
    FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chapters_book ON chapters(book_id, chapter_idx);
CREATE INDEX IF NOT EXISTS idx_sentences_lookup ON sentences(book_id, chapter_idx, sentence_idx);
"""


def _decode_json_list(raw: Any) -> list[Any]:
    if not raw or not isinstance(raw, str):
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


class Database:
    """Thread-safe SQLite database wrapper configured in WAL journal mode."""

    def __init__(
        self,
        db_path: Path | str,
        default_voice: str = DEFAULT_VOICE,
        default_model: str | None = DEFAULT_MODEL_ID,
    ) -> None:
        self.db_path = Path(db_path)
        self.default_voice = default_voice
        self.default_model = default_model

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a WAL-enabled SQLite connection with foreign keys and busy timeout."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Initialize WAL mode, create tables, and migrate legacy columns if needed."""
        with self.connect() as conn:
            cache_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(audio_cache);").fetchall()
            }
            if cache_cols and "model_id" not in cache_cols:
                conn.execute("DROP TABLE audio_cache;")

            conn.executescript(SCHEMA_SQL)
            conn.execute("PRAGMA journal_mode=WAL;")

            book_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(books);").fetchall()
            }
            if "format" not in book_cols:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN format TEXT NOT NULL DEFAULT 'epub';"
                )
                conn.execute(
                    "UPDATE books SET format = 'pdf' WHERE lower(epub_path) LIKE '%.pdf';"
                )
            if "page_count" not in book_cols:
                conn.execute("ALTER TABLE books ADD COLUMN page_count INTEGER;")

            chapter_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(chapters);").fetchall()
            }
            if "toc_level" not in chapter_cols:
                conn.execute(
                    "ALTER TABLE chapters ADD COLUMN toc_level INTEGER NOT NULL DEFAULT 0;"
                )
            if "trailing_images_json" not in chapter_cols:
                conn.execute("ALTER TABLE chapters ADD COLUMN trailing_images_json TEXT;")

            sentence_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(sentences);").fetchall()
            }
            if "paragraph_id" not in sentence_cols:
                conn.execute(
                    "ALTER TABLE sentences ADD COLUMN paragraph_id INTEGER NOT NULL DEFAULT 0;"
                )
            if "is_heading" not in sentence_cols:
                conn.execute(
                    "ALTER TABLE sentences ADD COLUMN is_heading INTEGER NOT NULL DEFAULT 0;"
                )
            if "heading_level" not in sentence_cols:
                conn.execute("ALTER TABLE sentences ADD COLUMN heading_level INTEGER;")
                conn.execute(
                    "UPDATE sentences SET heading_level = 1 WHERE is_heading = 1 AND heading_level IS NULL;"
                )
            if "is_blockquote" not in sentence_cols:
                conn.execute(
                    "ALTER TABLE sentences ADD COLUMN is_blockquote INTEGER NOT NULL DEFAULT 0;"
                )
            if "is_bold" not in sentence_cols:
                conn.execute(
                    "ALTER TABLE sentences ADD COLUMN is_bold INTEGER NOT NULL DEFAULT 0;"
                )
            if "is_italic" not in sentence_cols:
                conn.execute(
                    "ALTER TABLE sentences ADD COLUMN is_italic INTEGER NOT NULL DEFAULT 0;"
                )
            if "spans_json" not in sentence_cols:
                conn.execute("ALTER TABLE sentences ADD COLUMN spans_json TEXT;")
            if "image_asset" not in sentence_cols:
                conn.execute("ALTER TABLE sentences ADD COLUMN image_asset TEXT;")
            if "image_assets_json" not in sentence_cols:
                conn.execute("ALTER TABLE sentences ADD COLUMN image_assets_json TEXT;")
            if "page_num" not in sentence_cols:
                conn.execute("ALTER TABLE sentences ADD COLUMN page_num INTEGER;")

            progress_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(progress);").fetchall()
            }
            if "model" not in progress_cols:
                conn.execute("ALTER TABLE progress ADD COLUMN model TEXT;")

    def get_journal_mode(self) -> str:
        """Return active SQLite journal mode (expected: 'wal')."""
        with self.connect() as conn:
            row = conn.execute("PRAGMA journal_mode;").fetchone()
            return str(row[0]).lower() if row else ""

    def create_book(
        self,
        *,
        book_id: str,
        title: str,
        author: str,
        language: str,
        epub_path: str,
        cover_path: str | None,
        cover_mime: str | None,
        chapters: list[dict[str, Any]],
        book_format: str | None = None,
        page_count: int | None = None,
        initial_model: str | None = None,
        initial_voice: str | None = None,
    ) -> dict[str, Any]:
        """Insert a parsed book, its chapters, rich sentences, and initial progress."""
        now = utc_now_iso()
        chapter_count = len(chapters)
        total_sentences = sum(len(ch["sentences"]) for ch in chapters)
        model_to_save = initial_model if initial_model is not None else self.default_model
        voice_to_save = initial_voice or self.default_voice
        resolved_format = (
            book_format.lower().strip()
            if book_format
            else ("pdf" if str(epub_path).lower().endswith(".pdf") else "epub")
        )

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO books (
                    book_id, title, author, language, format, page_count, epub_path,
                    cover_path, cover_mime, chapter_count, total_sentences, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    book_id,
                    title,
                    author,
                    language,
                    resolved_format,
                    page_count,
                    epub_path,
                    cover_path,
                    cover_mime,
                    chapter_count,
                    total_sentences,
                    now,
                ),
            )

            for ch in chapters:
                chapter_idx = int(ch["chapter_idx"])
                ch_title = str(ch["title"])
                toc_level = int(ch.get("toc_level", 0) or 0)
                trailing_imgs = ch.get("trailing_images") or []
                trailing_imgs_json = json.dumps(trailing_imgs) if trailing_imgs else None
                raw_sentences: list[Any] = ch["sentences"]
                conn.execute(
                    """
                    INSERT INTO chapters (
                        book_id, chapter_idx, title, toc_level, trailing_images_json, sentence_count
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        book_id,
                        chapter_idx,
                        ch_title,
                        toc_level,
                        trailing_imgs_json,
                        len(raw_sentences),
                    ),
                )

                rows_to_insert: list[tuple[Any, ...]] = []
                for s_idx, item in enumerate(raw_sentences):
                    if isinstance(item, dict):
                        s_text = str(item["text"])
                        paragraph_id = int(item.get("paragraph_id", s_idx))
                        raw_hl = item.get("heading_level")
                        is_heading_bool = bool(item.get("is_heading", False)) or (raw_hl is not None)
                        is_heading = 1 if is_heading_bool else 0
                        if raw_hl is not None:
                            heading_level: int | None = int(raw_hl)
                        elif is_heading_bool:
                            heading_level = 1
                        else:
                            heading_level = None

                        is_blockquote = 1 if bool(item.get("is_blockquote", False)) else 0
                        raw_spans = item.get("spans") or []
                        spans_json = json.dumps(raw_spans) if raw_spans else None
                        is_bold = 1 if (bool(item.get("bold", False)) or is_heading_bool) else 0
                        is_italic = 1 if bool(item.get("italic", False)) else 0

                        raw_img_list: list[str] = list(item.get("image_assets") or [])
                        single_img = item.get("image_asset")
                        if single_img and single_img not in raw_img_list:
                            raw_img_list.insert(0, str(single_img))
                        primary_img = raw_img_list[0] if raw_img_list else None
                        img_assets_json = json.dumps(raw_img_list) if raw_img_list else None

                        raw_pnum = item.get("page_num")
                        page_num = int(raw_pnum) if raw_pnum is not None else None
                    else:
                        s_text = str(item)
                        paragraph_id = s_idx
                        is_heading = 0
                        heading_level = None
                        is_blockquote = 0
                        is_bold = 0
                        is_italic = 0
                        spans_json = None
                        primary_img = None
                        img_assets_json = None
                        page_num = None

                    rows_to_insert.append(
                        (
                            book_id,
                            chapter_idx,
                            s_idx,
                            paragraph_id,
                            is_heading,
                            heading_level,
                            is_blockquote,
                            is_bold,
                            is_italic,
                            spans_json,
                            primary_img,
                            img_assets_json,
                            page_num,
                            s_text,
                        )
                    )

                conn.executemany(
                    """
                    INSERT INTO sentences (
                        book_id, chapter_idx, sentence_idx, paragraph_id,
                        is_heading, heading_level, is_blockquote, is_bold, is_italic,
                        spans_json, image_asset, image_assets_json, page_num, text, duration_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    rows_to_insert,
                )

            conn.execute(
                """
                INSERT INTO progress (book_id, chapter_idx, sentence_idx, model, voice, speed, updated_at)
                VALUES (?, 0, 0, ?, ?, 1.0, ?)
                """,
                (book_id, model_to_save, voice_to_save, now),
            )

        return {
            "book_id": book_id,
            "title": title,
            "author": author,
            "language": language,
            "format": resolved_format,
            "page_count": page_count,
            "cover_url": f"/books/{book_id}/cover" if cover_path else None,
            "chapter_count": chapter_count,
            "total_sentences": total_sentences,
            "created_at": now,
        }

    def delete_book(self, book_id: str) -> dict[str, Any] | None:
        """Delete a book and all dependent SQLite rows; returns deleted row metadata or None."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT book_id, title, author, format, page_count, epub_path, cover_path
                FROM books
                WHERE book_id = ?
                """,
                (book_id,),
            ).fetchone()
            if row is None:
                return None

            deleted_info = dict(row)
            conn.execute("DELETE FROM audio_cache WHERE book_id = ?", (book_id,))
            conn.execute("DELETE FROM progress WHERE book_id = ?", (book_id,))
            conn.execute("DELETE FROM sentences WHERE book_id = ?", (book_id,))
            conn.execute("DELETE FROM chapters WHERE book_id = ?", (book_id,))
            conn.execute("DELETE FROM books WHERE book_id = ?", (book_id,))
            return deleted_info

    def list_books(self) -> list[dict[str, Any]]:
        """Return all books with chapter summaries and latest reading progress."""
        with self.connect() as conn:
            book_rows = conn.execute(
                """
                SELECT
                    b.book_id, b.title, b.author, b.language, b.format, b.page_count,
                    b.epub_path, b.cover_path, b.chapter_count, b.total_sentences, b.created_at,
                    p.chapter_idx AS prog_chapter_idx,
                    p.sentence_idx AS prog_sentence_idx,
                    p.model AS prog_model,
                    p.voice AS prog_voice,
                    p.speed AS prog_speed,
                    p.updated_at AS prog_updated_at
                FROM books b
                LEFT JOIN progress p ON p.book_id = b.book_id
                ORDER BY COALESCE(p.updated_at, b.created_at) DESC, b.rowid DESC
                """
            ).fetchall()

            chapter_rows = conn.execute(
                """
                SELECT book_id, chapter_idx, title, toc_level, sentence_count
                FROM chapters
                ORDER BY book_id, chapter_idx ASC
                """
            ).fetchall()

        chapters_by_book: dict[str, list[dict[str, Any]]] = {}
        for ch in chapter_rows:
            chapters_by_book.setdefault(ch["book_id"], []).append(
                {
                    "chapter_idx": ch["chapter_idx"],
                    "title": ch["title"],
                    "toc_level": int(ch["toc_level"] or 0),
                    "sentence_count": ch["sentence_count"],
                }
            )

        results: list[dict[str, Any]] = []
        for row in book_rows:
            book_id = row["book_id"]
            fmt = row["format"] or (
                "pdf" if str(row["epub_path"]).lower().endswith(".pdf") else "epub"
            )
            results.append(
                {
                    "book_id": book_id,
                    "title": row["title"],
                    "author": row["author"],
                    "language": row["language"],
                    "format": fmt,
                    "page_count": int(row["page_count"]) if row["page_count"] is not None else None,
                    "cover_url": f"/books/{book_id}/cover" if row["cover_path"] else None,
                    "chapter_count": row["chapter_count"],
                    "total_sentences": row["total_sentences"],
                    "chapters": chapters_by_book.get(book_id, []),
                    "progress": {
                        "chapter_idx": row["prog_chapter_idx"] if row["prog_chapter_idx"] is not None else 0,
                        "sentence_idx": row["prog_sentence_idx"] if row["prog_sentence_idx"] is not None else 0,
                        "model": row["prog_model"] or self.default_model,
                        "voice": row["prog_voice"] or self.default_voice,
                        "speed": float(row["prog_speed"]) if row["prog_speed"] is not None else 1.0,
                        "updated_at": row["prog_updated_at"] or row["created_at"],
                    },
                    "created_at": row["created_at"],
                }
            )
        return results

    def get_book(self, book_id: str) -> dict[str, Any] | None:
        """Fetch a single book record by book_id."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    b.*, p.chapter_idx AS prog_chapter_idx, p.sentence_idx AS prog_sentence_idx,
                    p.model AS prog_model, p.voice AS prog_voice, p.speed AS prog_speed,
                    p.updated_at AS prog_updated_at
                FROM books b
                LEFT JOIN progress p ON p.book_id = b.book_id
                WHERE b.book_id = ?
                """,
                (book_id,),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    @staticmethod
    def _row_to_sentence_dict(r: sqlite3.Row) -> dict[str, Any]:
        is_h = bool(r["is_heading"])
        img_primary = r["image_asset"]
        img_list = _decode_json_list(r["image_assets_json"])
        if not img_list and img_primary:
            img_list = [str(img_primary)]
        return {
            "sentence_idx": int(r["sentence_idx"]),
            "paragraph_id": int(r["paragraph_id"]),
            "is_heading": is_h,
            "heading_level": (
                int(r["heading_level"])
                if r["heading_level"] is not None
                else (1 if is_h else None)
            ),
            "is_blockquote": bool(r["is_blockquote"]),
            "bold": bool(r["is_bold"]) or is_h,
            "italic": bool(r["is_italic"]),
            "spans": _decode_json_list(r["spans_json"]),
            "image_asset": img_primary,
            "image_assets": img_list,
            "page_num": int(r["page_num"]) if r["page_num"] is not None else None,
            "text": r["text"],
            "duration_ms": r["duration_ms"],
        }

    def get_chapter(
        self,
        book_id: str,
        chapter_idx: int,
        voice: str | None = None,
        model_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch chapter metadata and ordered rich sentences with formatting, assets, and page_num."""
        with self.connect() as conn:
            ch_row = conn.execute(
                """
                SELECT book_id, chapter_idx, title, toc_level, trailing_images_json, sentence_count
                FROM chapters
                WHERE book_id = ? AND chapter_idx = ?
                """,
                (book_id, chapter_idx),
            ).fetchone()
            if ch_row is None:
                return None

            if voice and model_id:
                s_rows = conn.execute(
                    """
                    SELECT
                        s.sentence_idx,
                        s.paragraph_id,
                        s.is_heading,
                        s.heading_level,
                        s.is_blockquote,
                        s.is_bold,
                        s.is_italic,
                        s.spans_json,
                        s.image_asset,
                        s.image_assets_json,
                        s.page_num,
                        s.text,
                        COALESCE(ac.duration_ms, s.duration_ms) AS duration_ms
                    FROM sentences s
                    LEFT JOIN audio_cache ac
                        ON ac.book_id = s.book_id
                       AND ac.chapter_idx = s.chapter_idx
                       AND ac.sentence_idx = s.sentence_idx
                       AND ac.model_id = ?
                       AND ac.voice = ?
                    WHERE s.book_id = ? AND s.chapter_idx = ?
                    ORDER BY s.sentence_idx ASC
                    """,
                    (model_id, voice, book_id, chapter_idx),
                ).fetchall()
            elif voice:
                s_rows = conn.execute(
                    """
                    SELECT
                        s.sentence_idx,
                        s.paragraph_id,
                        s.is_heading,
                        s.heading_level,
                        s.is_blockquote,
                        s.is_bold,
                        s.is_italic,
                        s.spans_json,
                        s.image_asset,
                        s.image_assets_json,
                        s.page_num,
                        s.text,
                        COALESCE(
                            (
                                SELECT ac.duration_ms
                                FROM audio_cache ac
                                WHERE ac.book_id = s.book_id
                                  AND ac.chapter_idx = s.chapter_idx
                                  AND ac.sentence_idx = s.sentence_idx
                                  AND ac.voice = ?
                                ORDER BY ac.created_at DESC
                                LIMIT 1
                            ),
                            s.duration_ms
                        ) AS duration_ms
                    FROM sentences s
                    WHERE s.book_id = ? AND s.chapter_idx = ?
                    ORDER BY s.sentence_idx ASC
                    """,
                    (voice, book_id, chapter_idx),
                ).fetchall()
            else:
                s_rows = conn.execute(
                    """
                    SELECT
                        sentence_idx, paragraph_id, is_heading, heading_level,
                        is_blockquote, is_bold, is_italic, spans_json,
                        image_asset, image_assets_json, page_num, text, duration_ms
                    FROM sentences
                    WHERE book_id = ? AND chapter_idx = ?
                    ORDER BY sentence_idx ASC
                    """,
                    (book_id, chapter_idx),
                ).fetchall()

        return {
            "book_id": ch_row["book_id"],
            "chapter_idx": ch_row["chapter_idx"],
            "title": ch_row["title"],
            "toc_level": int(ch_row["toc_level"] or 0),
            "trailing_images": _decode_json_list(ch_row["trailing_images_json"]),
            "sentence_count": ch_row["sentence_count"],
            "sentences": [self._row_to_sentence_dict(r) for r in s_rows],
        }

    def get_sentence(
        self, book_id: str, chapter_idx: int, sentence_idx: int
    ) -> dict[str, Any] | None:
        """Fetch a single sentence row."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    book_id, chapter_idx, sentence_idx, paragraph_id,
                    is_heading, heading_level, is_blockquote, is_bold, is_italic,
                    spans_json, image_asset, image_assets_json, page_num, text, duration_ms
                FROM sentences
                WHERE book_id = ? AND chapter_idx = ? AND sentence_idx = ?
                """,
                (book_id, chapter_idx, sentence_idx),
            ).fetchone()
            if row is None:
                return None
            result = self._row_to_sentence_dict(row)
            result["book_id"] = row["book_id"]
            result["chapter_idx"] = int(row["chapter_idx"])
            return result

    def get_sentences_range(
        self, book_id: str, chapter_idx: int, start_sentence_idx: int, count: int
    ) -> list[dict[str, Any]]:
        """Fetch up to `count` consecutive sentences starting at `start_sentence_idx`."""
        if count <= 0:
            return []
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT book_id, chapter_idx, sentence_idx, paragraph_id,
                       is_heading, heading_level, page_num, text, duration_ms
                FROM sentences
                WHERE book_id = ? AND chapter_idx = ? AND sentence_idx >= ?
                ORDER BY sentence_idx ASC
                LIMIT ?
                """,
                (book_id, chapter_idx, start_sentence_idx, count),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_cached_audio(
        self,
        book_id: str,
        model_id: str,
        voice: str,
        chapter_idx: int,
        sentence_idx: int,
    ) -> dict[str, Any] | None:
        """Fetch cached Opus metadata for (book_id, model_id, voice, chapter_idx, sentence_idx)."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT effective_speed, duration_ms, opus_path
                FROM audio_cache
                WHERE book_id = ? AND model_id = ? AND voice = ?
                  AND chapter_idx = ? AND sentence_idx = ?
                """,
                (book_id, model_id, voice, chapter_idx, sentence_idx),
            ).fetchone()
            return dict(row) if row else None

    def record_cached_audio(
        self,
        *,
        book_id: str,
        model_id: str,
        voice: str,
        chapter_idx: int,
        sentence_idx: int,
        effective_speed: float,
        duration_ms: int,
        opus_path: str,
    ) -> None:
        """Persist Opus cache metadata and update sentences.duration_ms."""
        now = utc_now_iso()
        with self.connect() as conn:
            has_book = conn.execute(
                "SELECT 1 FROM books WHERE book_id = ?", (book_id,)
            ).fetchone()
            if has_book is None:
                return
            conn.execute(
                """
                INSERT INTO audio_cache (
                    book_id, model_id, voice, chapter_idx, sentence_idx,
                    effective_speed, duration_ms, opus_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (book_id, model_id, voice, chapter_idx, sentence_idx) DO UPDATE SET
                    effective_speed = excluded.effective_speed,
                    duration_ms = excluded.duration_ms,
                    opus_path = excluded.opus_path,
                    created_at = excluded.created_at
                """,
                (
                    book_id,
                    model_id,
                    voice,
                    chapter_idx,
                    sentence_idx,
                    effective_speed,
                    duration_ms,
                    opus_path,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE sentences
                SET duration_ms = ?
                WHERE book_id = ? AND chapter_idx = ? AND sentence_idx = ?
                """,
                (duration_ms, book_id, chapter_idx, sentence_idx),
            )

    def upsert_progress(
        self,
        *,
        book_id: str,
        chapter_idx: int,
        sentence_idx: int,
        model: str | None = None,
        voice: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any] | None:
        """Upsert reading progress for a book; returns None if book does not exist."""
        now = utc_now_iso()
        with self.connect() as conn:
            book_exists = conn.execute(
                "SELECT 1 FROM books WHERE book_id = ?", (book_id,)
            ).fetchone()
            if book_exists is None:
                return None

            existing = conn.execute(
                "SELECT model, voice, speed FROM progress WHERE book_id = ?", (book_id,)
            ).fetchone()
            resolved_model = (
                model
                if model is not None
                else ((existing["model"] if existing else None) or self.default_model)
            )
            resolved_voice = voice or (existing["voice"] if existing else self.default_voice)
            resolved_speed = (
                float(speed)
                if speed is not None
                else (float(existing["speed"]) if existing else 1.0)
            )

            conn.execute(
                """
                INSERT INTO progress (
                    book_id, chapter_idx, sentence_idx, model, voice, speed, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (book_id) DO UPDATE SET
                    chapter_idx = excluded.chapter_idx,
                    sentence_idx = excluded.sentence_idx,
                    model = excluded.model,
                    voice = excluded.voice,
                    speed = excluded.speed,
                    updated_at = excluded.updated_at
                """,
                (
                    book_id,
                    chapter_idx,
                    sentence_idx,
                    resolved_model,
                    resolved_voice,
                    resolved_speed,
                    now,
                ),
            )

        return {
            "status": "ok",
            "book_id": book_id,
            "chapter_idx": chapter_idx,
            "sentence_idx": sentence_idx,
            "model": resolved_model,
            "voice": resolved_voice,
            "speed": resolved_speed,
            "updated_at": now,
        }
