"""End-to-end unit and integration tests for KokoRead v1.1 multi-model server (port 8881)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from ebooklib import epub
from fastapi.testclient import TestClient

from config import (
    DEFAULT_PORT,
    DEFAULT_SERVER_URL,
    Settings,
    calibrate_speed,
    pair_voices_file_for_model,
    resolve_kokoro_model_path,
    resolve_kokoro_voices_path,
)
from database import Database
from main import create_app
from tts.kokoro_engine import KokoroTTSEngine, ModelCatalogEntry

_TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def build_sample_epub_bytes() -> bytes:
    """Programmatically build a valid multi-chapter EPUB with cover, headings, and paragraphs."""
    book = epub.EpubBook()
    book.set_identifier("kokoread-test-epub-001")
    book.set_title("The Time Machine")
    book.set_language("en")
    book.add_author("H. G. Wells")

    book.set_cover("cover.png", _TINY_PNG_BYTES)

    ch1 = epub.EpubHtml(title="I. Introduction", file_name="chap_01.xhtml", lang="en")
    ch1.content = (
        "<html><body><div class='chapter'>"
        "<h1>I. Introduction</h1>"
        "<p>The Time Traveller was expounding a recondite matter to us. "
        "Mr. Filby argued every point with H. G. Wells beside the fire! "
        "\"Can an instantaneous cube exist?\" asked the Psychologist.</p>"
        "<p>* * *</p>"
        "<blockquote><p>Sentence five continues inside a blockquote. "
        "Sentence six shares the blockquote paragraph.</p></blockquote>"
        "<div>Sentence seven lives in a div block.</div>"
        "<ul><li>Sentence eight is a list item.</li></ul>"
        "</div></body></html>"
    ).encode("utf-8")

    ch2 = epub.EpubHtml(title="II. The Machine", file_name="chap_02.xhtml", lang="en")
    ch2.content = (
        "<html><body>"
        "<h2>II. The Machine</h2>"
        "<p>The thing the Time Traveller held in his hand was a glittering metallic framework. "
        "Parts were made of nickel, parts of ivory, and parts had certainly been filed or sawn out of rock crystal.</p>"
        "</body></html>"
    ).encode("utf-8")

    book.add_item(ch1)
    book.add_item(ch2)
    book.toc = (
        epub.Link("chap_01.xhtml", "I. Introduction", "ch1"),
        epub.Link("chap_02.xhtml", "II. The Machine", "ch2"),
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", ch1, ch2]

    buf = io.BytesIO()
    epub.write_epub(buf, book)
    return buf.getvalue()


def _write_fake_voices_archive(path: Path, voice_ids: list[str]) -> None:
    vecs = {vid: np.zeros((2, 1, 4), dtype=np.float32) for vid in voice_ids}
    with open(path, "wb") as fh:
        np.savez(fh, **vecs)


def test_port_8881_and_speed_calibration_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify default port 8881 migration and TUITTS_SPEED_SCALE=0.88 calibration."""
    assert DEFAULT_PORT == 8881
    assert DEFAULT_SERVER_URL == "http://100.77.26.23:8881"
    monkeypatch.delenv("KOKOREAD_PORT", raising=False)
    assert Settings.from_env().port == 8881

    monkeypatch.setenv("TUITTS_SPEED_SCALE", "0.88")
    assert calibrate_speed(1.0) == pytest.approx(0.88)
    assert calibrate_speed(1.25) == pytest.approx(1.10)
    assert calibrate_speed(0.5) == pytest.approx(0.5)
    assert calibrate_speed(2.5) == pytest.approx(2.0)


def test_multi_model_discovery_and_voices_pairing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify automatic discovery and pairing of multiple *.onnx models with voices-*.bin files."""
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)

    # Create 3 distinct ONNX files + 2 voices archives (3rd model tests fallback pairing!)
    (models_dir / "kokoro-v1.1.onnx").write_bytes(b"fake-onnx-v11")
    (models_dir / "kokoro-v1.1-zh.onnx").write_bytes(b"fake-onnx-v11-zh")
    (models_dir / "kokoro-custom.onnx").write_bytes(b"fake-onnx-custom")

    _write_fake_voices_archive(models_dir / "voices-v1.1.bin", ["af_heart", "af_maple"])
    _write_fake_voices_archive(models_dir / "voices-v1.1-zh.bin", ["af_maple", "zf_001"])

    assert resolve_kokoro_model_path(models_dir / "kokoro-v1.1.onnx") == (
        models_dir / "kokoro-v1.1.onnx"
    )
    assert resolve_kokoro_voices_path(models_dir / "voices-v1.1.bin") == (
        models_dir / "voices-v1.1.bin"
    )

    voices_bins = sorted(models_dir.glob("*.bin"))
    paired_custom = pair_voices_file_for_model(models_dir / "kokoro-custom.onnx", voices_bins)
    assert paired_custom == models_dir / "voices-v1.1.bin"

    settings = Settings(
        models_dir=models_dir,
        model_path=models_dir / "kokoro-v1.1.onnx",
        voices_path=models_dir / "voices-v1.1.bin",
        storage_dir=tmp_path / "storage",
    )
    db = Database(tmp_path / "storage" / "kokoread.db")
    db.init_db()
    engine = KokoroTTSEngine(settings=settings, db=db)
    discovered = engine.discover_models()

    by_id = {m.id: m for m in discovered}
    assert set(by_id.keys()) == {"kokoro-v1.1", "kokoro-v1.1-zh", "kokoro-custom"}
    assert by_id["kokoro-v1.1"].voices_file == "voices-v1.1.bin"
    assert by_id["kokoro-v1.1"].voices == ["af_heart", "af_maple"]
    assert by_id["kokoro-v1.1-zh"].voices_file == "voices-v1.1-zh.bin"
    assert by_id["kokoro-v1.1-zh"].voices == ["af_maple", "zf_001"]
    assert by_id["kokoro-custom"].voices_file == "voices-v1.1.bin"

    # Verify GET /models and GET /voices?model=... endpoints
    app = create_app(settings=settings, tts_engine=engine)
    # Prevent lifespan from trying to open fake ONNX bytes with onnxruntime by overriding load_models
    monkeypatch.setattr(engine, "load_models", lambda: True)

    with TestClient(app) as client:
        models_resp = client.get("/models")
        assert models_resp.status_code == 200
        m_json = models_resp.json()
        assert m_json["default_model"] == "kokoro-v1.1"
        assert len(m_json["models"]) == 3

        v_zh = client.get("/voices", params={"model": "kokoro-v1.1-zh"}).json()
        assert v_zh["model"] == "kokoro-v1.1-zh"
        assert v_zh["voices"] == ["af_maple", "zf_001"]

        v_all = client.get("/voices", params={"model": "all"}).json()
        assert v_all["voices"] == ["af_heart", "af_maple", "zf_001"]

        bad_model = client.get("/voices", params={"model": "nonexistent-model"})
        assert bad_model.status_code == 400


def test_sqlite_wal_schema_and_formatting_columns(tmp_path: Path) -> None:
    """Verify SQLite WAL mode and sentences / progress / audio_cache columns."""
    db_path = tmp_path / "storage" / "kokoread.db"
    db = Database(db_path)
    db.init_db()

    assert db.get_journal_mode() == "wal"

    with db.connect() as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        table_names = {r["name"] for r in rows}
        sentence_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(sentences);").fetchall()
        }
        cache_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(audio_cache);").fetchall()
        }

    assert {"books", "chapters", "sentences", "progress", "audio_cache"}.issubset(table_names)
    assert {"paragraph_id", "is_heading", "text", "duration_ms"}.issubset(sentence_cols)
    assert "model_id" in cache_cols


def test_epub_upload_paragraph_heading_metadata_and_progress(tmp_path: Path) -> None:
    """Upload generated .epub and verify cover, paragraph_id, is_heading, and progress sync."""
    empty_models_dir = tmp_path / "empty_models"
    settings = Settings(
        models_dir=empty_models_dir,
        storage_dir=tmp_path / "storage",
        model_path=empty_models_dir / "kokoro-v1.1.onnx",
        voices_path=empty_models_dir / "voices-v1.1.bin",
        pregen_count=4,
    )
    app = create_app(settings=settings)
    epub_bytes = build_sample_epub_bytes()

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "models_loaded": False}

        models_empty = client.get("/models").json()
        assert models_empty == {"models": [], "default_model": None}

        upload_resp = client.post(
            "/books/upload",
            files={"file": ("time_machine.epub", epub_bytes, "application/epub+zip")},
        )
        assert upload_resp.status_code == 200, upload_resp.text
        uploaded = upload_resp.json()
        book_id = uploaded["book_id"]

        assert uploaded["title"] == "The Time Machine"
        assert uploaded["author"] == "H. G. Wells"
        assert uploaded["chapter_count"] == 2
        assert uploaded["cover_url"] == f"/books/{book_id}/cover"

        cover_resp = client.get(uploaded["cover_url"])
        assert cover_resp.status_code == 200
        assert cover_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

        ch0 = client.get(f"/books/{book_id}/chapters/0").json()
        sentences = ch0["sentences"]

        assert sentences[0]["text"] == "I. Introduction"
        assert sentences[0]["is_heading"] is True
        assert sentences[0]["paragraph_id"] == 0

        assert sentences[1]["paragraph_id"] == 1
        assert sentences[2]["paragraph_id"] == 1
        assert sentences[3]["paragraph_id"] == 1
        assert all(sentences[i]["is_heading"] is False for i in (1, 2, 3))
        assert "Mr. Filby argued every point with H. G. Wells beside the fire!" == sentences[2]["text"]

        assert sentences[4]["paragraph_id"] == 2
        assert sentences[5]["paragraph_id"] == 2
        assert sentences[6]["paragraph_id"] == 3
        assert sentences[7]["paragraph_id"] == 4

        prog_resp = client.post(
            "/progress",
            json={
                "book_id": book_id,
                "chapter_idx": 1,
                "sentence_idx": 1,
                "model": "kokoro-v1.1",
                "voice": "af_maple",
            },
        )
        assert prog_resp.status_code == 200
        books_after = client.get("/books").json()["books"]
        assert books_after[0]["progress"]["chapter_idx"] == 1
        assert books_after[0]["progress"]["sentence_idx"] == 1
        assert books_after[0]["progress"]["model"] == "kokoro-v1.1"


async def test_model_scoped_opus_cache_isolation_and_pregeneration(tmp_path: Path) -> None:
    """Verify storage/cache/{book_id}/{model_id}/{voice}/{ch}_{sent}.opus isolation and pre-gen."""
    models_dir = tmp_path / "models"
    settings = Settings(
        models_dir=models_dir,
        storage_dir=tmp_path / "storage",
        model_path=models_dir / "kokoro-v1.1.onnx",
        voices_path=models_dir / "voices-v1.1.bin",
        speed_scale=0.88,
        pregen_count=4,
    )
    settings.ensure_directories()
    assert settings.db_path is not None
    db = Database(settings.db_path, default_voice=settings.default_voice)
    db.init_db()

    synth_calls: list[dict[str, Any]] = []

    def fake_multi_model_synth(
        text: str, voice: str, effective_speed: float, lang: str, model_id: str
    ) -> tuple[np.ndarray, int]:
        synth_calls.append(
            {
                "model_id": model_id,
                "text": text,
                "voice": voice,
                "effective_speed": effective_speed,
                "lang": lang,
            }
        )
        sample_rate = 24000
        duration_sec = (0.55 if model_id == "kokoro-v1.1" else 0.70) / effective_speed
        t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
        samples = (0.25 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
        return samples, sample_rate

    fake_catalog = [
        ModelCatalogEntry(
            id="kokoro-v1.1",
            filename="kokoro-v1.1.onnx",
            onnx_path=models_dir / "kokoro-v1.1.onnx",
            voices_file="voices-v1.1.bin",
            voices_path=models_dir / "voices-v1.1.bin",
            voices=["af_maple", "bf_vale"],
        ),
        ModelCatalogEntry(
            id="kokoro-v1.0",
            filename="kokoro-v1.0.onnx",
            onnx_path=models_dir / "kokoro-v1.0.onnx",
            voices_file="voices-v1.0.bin",
            voices_path=models_dir / "voices-v1.0.bin",
            voices=["af_heart", "bf_emma"],
        ),
    ]

    engine = KokoroTTSEngine(
        settings=settings,
        db=db,
        synth_fn=fake_multi_model_synth,
        models_override=fake_catalog,
    )
    app = create_app(settings=settings, tts_engine=engine)
    epub_bytes = build_sample_epub_bytes()

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/books/upload",
                files={"file": ("sample.epub", epub_bytes, "application/epub+zip")},
            )
            assert up.status_code == 200
            book_id = up.json()["book_id"]

            # 1. Stream sentence 0 with model=kokoro-v1.1, voice=bf_vale
            r1 = await client.get(
                f"/audio/{book_id}/0/0",
                params={"model": "kokoro-v1.1", "voice": "bf_vale", "speed": 1.0},
            )
            assert r1.status_code == 200
            assert r1.headers["x-audio-model"] == "kokoro-v1.1"
            assert r1.headers["x-audio-cache"] == "MISS"
            assert r1.content[:4] == b"OggS"

            await engine.wait_for_pregeneration(timeout=15.0)

            for idx in range(5):
                p11 = settings.cache_dir / book_id / "kokoro-v1.1" / "bf_vale" / f"0_{idx}.opus"
                assert p11.is_file(), f"Missing model-scoped cache file {p11}"

            # 2. Stream sentence 0 with model=kokoro-v1.0, voice=af_heart -> isolated cache tree
            r2 = await client.get(
                f"/audio/{book_id}/0/0",
                params={"model": "kokoro-v1.0", "voice": "af_heart", "speed": 1.0},
            )
            assert r2.status_code == 200
            assert r2.headers["x-audio-model"] == "kokoro-v1.0"
            assert r2.headers["x-audio-cache"] == "MISS"

            await engine.wait_for_pregeneration(timeout=15.0)

            p10 = settings.cache_dir / book_id / "kokoro-v1.0" / "af_heart" / "0_0.opus"
            assert p10.is_file()

            # Verify voice incompatible with kokoro-v1.0 is rejected cleanly with 400
            bad_voice = await client.get(
                f"/audio/{book_id}/0/0",
                params={"model": "kokoro-v1.0", "voice": "af_maple"},
            )
            assert bad_voice.status_code == 400


async def test_real_multi_model_kokoro_onnx_synthesis_when_present(tmp_path: Path) -> None:
    """Verify real discovery and synthesis across multiple ONNX models in server/models/."""
    default_settings = Settings.from_env()
    assert default_settings.models_dir is not None
    onnx_count = len(list(default_settings.models_dir.glob("*.onnx")))
    if onnx_count == 0:
        pytest.skip("No real Kokoro ONNX models present on disk")

    settings = Settings(
        models_dir=default_settings.models_dir,
        model_path=default_settings.model_path,
        voices_path=default_settings.voices_path,
        storage_dir=tmp_path / "storage",
        speed_scale=0.88,
        pregen_count=3,
    )
    settings.ensure_directories()
    assert settings.db_path is not None
    db = Database(settings.db_path)
    db.init_db()
    db.create_book(
        book_id="real-multimodel-check",
        title="Multi-Model Check",
        author="KokoRead",
        language="en",
        epub_path=str(tmp_path / "dummy.epub"),
        cover_path=None,
        cover_mime=None,
        chapters=[
            {
                "chapter_idx": 0,
                "title": "Chapter 1",
                "sentences": [
                    {
                        "text": "Testing dynamic multi-model Kokoro synthesis.",
                        "paragraph_id": 0,
                        "is_heading": True,
                    }
                ],
            }
        ],
    )

    engine = KokoroTTSEngine(settings=settings, db=db)
    assert engine.load_models() is True
    payload = engine.list_models_payload()
    discovered_ids = {m["id"] for m in payload["models"]}
    assert len(discovered_ids) >= 1

    # Synthesize with default model
    default_mid = payload["default_model"]
    assert default_mid is not None
    res1 = await engine.ensure_sentence_audio(
        book_id="real-multimodel-check",
        chapter_idx=0,
        sentence_idx=0,
        text="Testing dynamic multi-model Kokoro synthesis.",
        model_id=default_mid,
        voice=engine.resolve_default_voice(default_mid),
        requested_speed=1.0,
    )
    assert res1.opus_path.is_file()
    assert res1.model_id == default_mid
    assert default_mid in res1.opus_path.parts

    # If kokoro-v1.0 is also present, synthesize with it too and verify separate cache path
    if "kokoro-v1.0" in discovered_ids and default_mid != "kokoro-v1.0":
        res2 = await engine.ensure_sentence_audio(
            book_id="real-multimodel-check",
            chapter_idx=0,
            sentence_idx=0,
            text="Testing dynamic multi-model Kokoro synthesis.",
            model_id="kokoro-v1.0",
            voice="af_heart",
            requested_speed=1.0,
        )
        assert res2.opus_path.is_file()
        assert res2.opus_path != res1.opus_path
        assert "kokoro-v1.0" in res2.opus_path.parts
