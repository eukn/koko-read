"""KokoRead (v1.1) FastAPI application and HTTP endpoints (default port 8881)."""

from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

_SERVER_DIR = str(Path(__file__).resolve().parent)
if _SERVER_DIR not in sys.path:
    sys.path.insert(0, _SERVER_DIR)

import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from config import Settings
from database import Database
from parsers.epub_parser import EpubParseError, parse_epub
from tts.kokoro_engine import (
    InvalidModelError,
    InvalidVoiceError,
    KokoroTTSEngine,
    TTSUnavailableError,
)

logger = logging.getLogger("kokoread.api")


class HealthResponse(BaseModel):
    status: str = "ok"
    models_loaded: bool


class ModelInfoDto(BaseModel):
    id: str
    filename: str
    voices_file: str
    voice_count: int
    voices: list[str]


class ModelsResponse(BaseModel):
    models: list[ModelInfoDto]
    default_model: str | None


class VoicesResponse(BaseModel):
    model: str | None = None
    voices: list[str]
    default_voice: str


class BookUploadResponse(BaseModel):
    book_id: str
    title: str
    author: str
    language: str
    cover_url: str | None
    chapter_count: int
    total_sentences: int
    created_at: str


class ProgressUpdateRequest(BaseModel):
    book_id: str = Field(..., min_length=1)
    chapter_idx: int = Field(..., ge=0)
    sentence_idx: int = Field(..., ge=0)
    model: str | None = None
    voice: str | None = None
    speed: float | None = Field(default=None, gt=0.0, le=4.0)


class ProgressUpdateResponse(BaseModel):
    status: str = "ok"
    book_id: str
    chapter_idx: int
    sentence_idx: int
    model: str | None = None
    voice: str
    speed: float
    updated_at: str


def create_app(
    settings: Settings | None = None,
    tts_engine: KokoroTTSEngine | None = None,
) -> FastAPI:
    """Create and configure the KokoRead FastAPI application."""

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        resolved_settings = settings or Settings.from_env()
        resolved_settings.ensure_directories()

        assert resolved_settings.db_path is not None
        db = Database(
            db_path=resolved_settings.db_path,
            default_voice=resolved_settings.default_voice,
            default_model=resolved_settings.default_model,
        )
        db.init_db()

        engine = tts_engine or KokoroTTSEngine(settings=resolved_settings, db=db)
        await asyncio.to_thread(engine.load_models)
        db.default_model = engine.resolve_default_model_id()
        db.default_voice = engine.resolve_default_voice(db.default_model)

        app_instance.state.settings = resolved_settings
        app_instance.state.db = db
        app_instance.state.tts_engine = engine
        try:
            yield
        finally:
            await engine.aclose()

    application = FastAPI(
        title="KokoRead Server",
        version="1.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Audio-Model",
            "X-Audio-Duration-Ms",
            "X-Effective-Speed",
            "X-Audio-Cache",
        ],
    )

    @application.get("/health", response_model=HealthResponse)
    async def get_health(request: Request) -> HealthResponse:
        engine: KokoroTTSEngine = request.app.state.tts_engine
        return HealthResponse(status="ok", models_loaded=engine.models_loaded)

    @application.get("/models", response_model=ModelsResponse)
    async def get_models(request: Request) -> ModelsResponse:
        engine: KokoroTTSEngine = request.app.state.tts_engine
        payload = engine.list_models_payload()
        return ModelsResponse(**payload)

    @application.get("/voices", response_model=VoicesResponse)
    async def get_voices(
        request: Request,
        model: str | None = Query(default=None),
    ) -> VoicesResponse:
        engine: KokoroTTSEngine = request.app.state.tts_engine
        try:
            if model is not None and model.strip().lower() in {"all", "*"}:
                voices = engine.get_voices("all")
                def_voice = engine.resolve_default_voice("all")
                resolved_model: str | None = "all"
            elif model is not None and model.strip():
                resolved_model = engine.validate_model_id(model)
                voices = engine.get_voices(resolved_model)
                def_voice = engine.resolve_default_voice(resolved_model)
            else:
                resolved_model = engine.resolve_default_model_id()
                voices = engine.get_voices(resolved_model)
                def_voice = engine.resolve_default_voice(resolved_model)
        except InvalidModelError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return VoicesResponse(
            model=resolved_model,
            voices=voices,
            default_voice=def_voice,
        )

    @application.post("/books/upload", response_model=BookUploadResponse)
    async def upload_book(
        request: Request,
        file: Annotated[UploadFile, File(...)],
    ) -> BookUploadResponse:
        cfg: Settings = request.app.state.settings
        db: Database = request.app.state.db
        engine: KokoroTTSEngine = request.app.state.tts_engine

        filename = (file.filename or "uploaded.epub").strip()
        if not filename.lower().endswith(".epub"):
            raise HTTPException(status_code=400, detail="Uploaded file must have a .epub extension.")

        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Uploaded EPUB file is empty.")

        book_id = str(uuid.uuid4())
        epub_path = cfg.books_dir / f"{book_id}.epub"
        epub_path.parent.mkdir(parents=True, exist_ok=True)
        epub_path.write_bytes(raw_bytes)

        try:
            parsed = await asyncio.to_thread(
                parse_epub,
                epub_path,
                fallback_title=Path(filename).stem,
            )
        except EpubParseError as exc:
            epub_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            epub_path.unlink(missing_ok=True)
            logger.exception("Unexpected failure parsing uploaded EPUB %s", filename)
            raise HTTPException(status_code=400, detail=f"Failed to parse EPUB: {exc}") from exc

        cover_path_str: str | None = None
        if parsed.cover_bytes and parsed.cover_ext:
            cover_file = cfg.covers_dir / f"{book_id}.{parsed.cover_ext}"
            cover_file.parent.mkdir(parents=True, exist_ok=True)
            cover_file.write_bytes(parsed.cover_bytes)
            cover_path_str = str(cover_file)

        default_model = engine.resolve_default_model_id()
        created = db.create_book(
            book_id=book_id,
            title=parsed.title,
            author=parsed.author,
            language=parsed.language,
            epub_path=str(epub_path),
            cover_path=cover_path_str,
            cover_mime=parsed.cover_mime,
            initial_model=default_model,
            initial_voice=engine.resolve_default_voice(default_model),
            chapters=[
                {
                    "chapter_idx": ch.chapter_idx,
                    "title": ch.title,
                    "sentences": [
                        {
                            "text": s.text,
                            "paragraph_id": s.paragraph_id,
                            "is_heading": s.is_heading,
                        }
                        for s in ch.sentences
                    ],
                }
                for ch in parsed.chapters
            ],
        )
        return BookUploadResponse(**created)

    @application.get("/books")
    async def list_books(request: Request) -> dict[str, Any]:
        db: Database = request.app.state.db
        return {"books": db.list_books()}

    @application.get("/books/{book_id}/cover")
    async def get_book_cover(book_id: str, request: Request) -> FileResponse:
        db: Database = request.app.state.db
        book = db.get_book(book_id)
        if book is None or not book.get("cover_path"):
            raise HTTPException(status_code=404, detail="Cover image not found.")
        cover_path = Path(str(book["cover_path"]))
        if not cover_path.is_file():
            raise HTTPException(status_code=404, detail="Cover file missing on disk.")
        return FileResponse(
            path=cover_path,
            media_type=book.get("cover_mime") or "image/jpeg",
        )

    @application.get("/books/{book_id}/chapters/{chapter_idx}")
    async def get_chapter(
        book_id: str,
        chapter_idx: int,
        request: Request,
        model: str | None = Query(default=None),
        voice: str | None = Query(default=None),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if chapter_idx < 0:
            raise HTTPException(status_code=404, detail="Chapter index must be non-negative.")

        chapter = db.get_chapter(
            book_id=book_id,
            chapter_idx=chapter_idx,
            voice=voice,
            model_id=model,
        )
        if chapter is None:
            raise HTTPException(status_code=404, detail="Book or chapter not found.")
        return chapter

    @application.get("/audio/{book_id}/{chapter_idx}/{sentence_idx}")
    async def get_sentence_audio(
        book_id: str,
        chapter_idx: int,
        sentence_idx: int,
        request: Request,
        model: str | None = Query(default=None),
        voice: str | None = Query(default=None),
        speed: float = Query(default=1.0, gt=0.0, le=4.0),
    ) -> FileResponse:
        db: Database = request.app.state.db
        engine: KokoroTTSEngine = request.app.state.tts_engine

        if chapter_idx < 0 or sentence_idx < 0:
            raise HTTPException(status_code=404, detail="Invalid chapter or sentence index.")

        sentence = db.get_sentence(book_id, chapter_idx, sentence_idx)
        if sentence is None:
            raise HTTPException(status_code=404, detail="Sentence not found.")

        try:
            resolved_model = engine.validate_model_id(model)
            resolved_voice = (voice or engine.resolve_default_voice(resolved_model)).strip()
            result = await engine.ensure_sentence_audio(
                book_id=book_id,
                chapter_idx=chapter_idx,
                sentence_idx=sentence_idx,
                text=str(sentence["text"]),
                voice=resolved_voice,
                model_id=resolved_model,
                requested_speed=speed,
            )
        except (InvalidModelError, InvalidVoiceError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except TTSUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        engine.schedule_pregeneration(
            book_id=book_id,
            chapter_idx=chapter_idx,
            after_sentence_idx=sentence_idx,
            voice=resolved_voice,
            model_id=resolved_model,
            requested_speed=speed,
        )

        return FileResponse(
            path=result.opus_path,
            media_type="audio/ogg",
            filename=f"{chapter_idx}_{sentence_idx}.opus",
            headers={
                "X-Audio-Model": result.model_id,
                "X-Audio-Duration-Ms": str(result.duration_ms),
                "X-Effective-Speed": f"{result.effective_speed:.4f}",
                "X-Audio-Cache": "HIT" if result.cache_hit else "MISS",
            },
        )

    @application.post("/progress", response_model=ProgressUpdateResponse)
    async def update_progress(
        payload: ProgressUpdateRequest,
        request: Request,
    ) -> ProgressUpdateResponse:
        db: Database = request.app.state.db
        engine: KokoroTTSEngine = request.app.state.tts_engine

        resolved_model_for_validation: str | None = None
        if payload.model is not None:
            try:
                resolved_model_for_validation = engine.validate_model_id(payload.model)
            except InvalidModelError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        if payload.voice is not None:
            try:
                engine.validate_voice(payload.voice, model_id=resolved_model_for_validation)
            except InvalidVoiceError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated = db.upsert_progress(
            book_id=payload.book_id,
            chapter_idx=payload.chapter_idx,
            sentence_idx=payload.sentence_idx,
            model=resolved_model_for_validation or payload.model,
            voice=payload.voice,
            speed=payload.speed,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Book not found.")
        return ProgressUpdateResponse(**updated)

    return application


app = create_app()


if __name__ == "__main__":
    runtime_settings = Settings.from_env()
    uvicorn.run(
        "main:app",
        host=runtime_settings.host,
        port=runtime_settings.port,
        reload=False,
    )
