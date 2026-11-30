"""SQLite (WAL) database schema and persistence layer for KokoRead."""

from __future__ import annotations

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
            # Check if legacy audio_cache lacks model_id; rebuild cache metadata table if so.
            cache_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(audio_cache);").fetchall()
            }
            if cache_cols and "model_id" not in cache_cols:
                conn.execute("DROP TABLE audio_cache;")

            conn.executescript(SCHEMA_SQL)
            conn.execute("PRAGMA journal_mode=WAL;")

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
        initial_model: str | None = None,
        initial_voice: str | None = None,
    ) -> dict[str, Any]:
        """Insert a parsed book, its chapters, sentences, and initial progress."""
        now = utc_now_iso()
        chapter_count = len(chapters)
        total_sentences = sum(len(ch["sentences"]) for ch in chapters)
        model_to_save = initial_model if initial_model is not None else self.default_model
        voice_to_save = initial_voice or self.default_voice

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO books (
                    book_id, title, author, language, epub_path,
                    cover_path, cover_mime, chapter_count, total_sentences, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    book_id,
                    title,
                    author,
                    language,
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
                raw_sentences: list[Any] = ch["sentences"]
                conn.execute(
                    """
                    INSERT INTO chapters (book_id, chapter_idx, title, sentence_count)
                    VALUES (?, ?, ?, ?)
                    """,
                    (book_id, chapter_idx, ch_title, len(raw_sentences)),
                )

                rows_to_insert: list[tuple[str, int, int, int, int, str]] = []
                for s_idx, item in enumerate(raw_sentences):
                    if isinstance(item, dict):
                        s_text = str(item["text"])
                        paragraph_id = int(item.get("paragraph_id", s_idx))
                        is_heading = 1 if bool(item.get("is_heading", False)) else 0
                    else:
                        s_text = str(item)
                        paragraph_id = s_idx
                        is_heading = 0
                    rows_to_insert.append(
                        (book_id, chapter_idx, s_idx, paragraph_id, is_heading, s_text)
                    )

                conn.executemany(
                    """
                    INSERT INTO sentences (
                        book_id, chapter_idx, sentence_idx, paragraph_id, is_heading, text, duration_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, NULL)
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
            "cover_url": f"/books/{book_id}/cover" if cover_path else None,
            "chapter_count": chapter_count,
            "total_sentences": total_sentences,
            "created_at": now,
        }

    def list_books(self) -> list[dict[str, Any]]:
        """Return all books with chapter summaries and latest reading progress."""
        with self.connect() as conn:
            book_rows = conn.execute(
                """
                SELECT
                    b.book_id, b.title, b.author, b.language, b.cover_path,
                    b.chapter_count, b.total_sentences, b.created_at,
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
                SELECT book_id, chapter_idx, title, sentence_count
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
                    "sentence_count": ch["sentence_count"],
                }
            )

        results: list[dict[str, Any]] = []
        for row in book_rows:
            book_id = row["book_id"]
            results.append(
                {
                    "book_id": book_id,
                    "title": row["title"],
                    "author": row["author"],
                    "language": row["language"],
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

    def get_chapter(
        self,
        book_id: str,
        chapter_idx: int,
        voice: str | None = None,
        model_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch chapter metadata and ordered sentences with paragraph_id, is_heading, and duration_ms."""
        with self.connect() as conn:
            ch_row = conn.execute(
                """
                SELECT book_id, chapter_idx, title, sentence_count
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
                    SELECT sentence_idx, paragraph_id, is_heading, text, duration_ms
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
            "sentence_count": ch_row["sentence_count"],
            "sentences": [
                {
                    "sentence_idx": int(r["sentence_idx"]),
                    "paragraph_id": int(r["paragraph_id"]),
                    "is_heading": bool(r["is_heading"]),
                    "text": r["text"],
                    "duration_ms": r["duration_ms"],
                }
                for r in s_rows
            ],
        }

    def get_sentence(
        self, book_id: str, chapter_idx: int, sentence_idx: int
    ) -> dict[str, Any] | None:
        """Fetch a single sentence row."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT book_id, chapter_idx, sentence_idx, paragraph_id, is_heading, text, duration_ms
                FROM sentences
                WHERE book_id = ? AND chapter_idx = ? AND sentence_idx = ?
                """,
                (book_id, chapter_idx, sentence_idx),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["is_heading"] = bool(result["is_heading"])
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
                SELECT book_id, chapter_idx, sentence_idx, paragraph_id, is_heading, text, duration_ms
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
