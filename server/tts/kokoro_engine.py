# SPDX-License-Identifier: AGPL-3.0-or-later
"""Multi-model Kokoro ONNX synthesis, speed calibration, ffmpeg Opus caching, and pre-generation."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import subprocess
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

from config import (
    DEFAULT_MODEL_ID,
    FALLBACK_VOICES,
    MAX_PREGEN_COUNT,
    MIN_PREGEN_COUNT,
    Settings,
    calibrate_speed,
    model_id_from_onnx_path,
    pair_voices_file_for_model,
    voice_to_lang,
)
from database import Database

logger = logging.getLogger("kokoread.tts")

SAMPLE_RATE_DEFAULT = 24000
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SAFE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class TTSUnavailableError(RuntimeError):
    """Raised when TTS synthesis is requested but ONNX models are not loaded."""


class InvalidModelError(ValueError):
    """Raised when an unknown or unsafe model identifier is requested."""


class InvalidVoiceError(ValueError):
    """Raised when an unknown or unsafe voice identifier is requested."""


@dataclass(slots=True)
class ModelCatalogEntry:
    """Metadata and paired paths for a discovered Kokoro ONNX model."""

    id: str
    filename: str
    onnx_path: Path
    voices_file: str
    voices_path: Path
    voices: list[str]

    def to_api_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "voices_file": self.voices_file,
            "voice_count": len(self.voices),
            "voices": list(self.voices),
        }


@dataclass(slots=True)
class SynthesisResult:
    """Result of synthesizing or retrieving cached Opus sentence audio."""

    model_id: str
    opus_path: Path
    duration_ms: int
    effective_speed: float
    cache_hit: bool


def read_voices_archive_keys(voices_path: Path) -> list[str]:
    """Read voice IDs from a Kokoro voices-*.bin numpy archive without loading ONNX."""
    try:
        archive = np.load(str(voices_path), allow_pickle=False)
        try:
            if hasattr(archive, "files"):
                return sorted(str(k) for k in archive.files)
            if isinstance(archive, dict):
                return sorted(str(k) for k in archive.keys())
        finally:
            if hasattr(archive, "close"):
                archive.close()
    except Exception as exc:
        logger.warning("Failed reading voice keys from %s: %s", voices_path, exc)
    return list(FALLBACK_VOICES)


def encode_pcm_to_opus(
    samples: np.ndarray,
    sample_rate: int,
    output_opus_path: Path,
    bitrate: str = "48k",
) -> None:
    """Encode mono float32 PCM samples into an Ogg Opus (.opus) file atomically via ffmpeg."""
    pcm = np.asarray(samples, dtype=np.float32).reshape(-1)
    if pcm.size == 0:
        pcm = np.zeros(max(1, int(sample_rate * 0.15)), dtype=np.float32)
    else:
        pcm = np.clip(pcm, -1.0, 1.0)

    output_opus_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_opus_path.parent / f".{output_opus_path.stem}.tmp.{uuid.uuid4().hex}.opus"

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sample_rate),
        "-ac",
        "1",
        "-i",
        "pipe:0",
        "-c:a",
        "libopus",
        "-b:a",
        bitrate,
        "-vbr",
        "on",
        "-application",
        "voip",
        str(tmp_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            input=pcm.tobytes(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.is_file():
            err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg Opus encoding failed (exit {proc.returncode}): {err_msg}")
        os.replace(tmp_path, output_opus_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def measure_opus_duration_ms(opus_path: Path, fallback_ms: int | None = None) -> int:
    """Measure exact duration_ms of an encoded .opus file via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(opus_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            raw = proc.stdout.strip()
            if raw and raw.upper() != "N/A":
                seconds = float(raw)
                if seconds > 0:
                    return max(1, int(round(seconds * 1000.0)))
    except (OSError, ValueError) as exc:
        logger.warning("ffprobe failed on %s: %s", opus_path, exc)

    if fallback_ms is not None and fallback_ms > 0:
        return int(fallback_ms)
    raise RuntimeError(f"Unable to determine audio duration for {opus_path}")


class KokoroTTSEngine:
    """Manages dynamic multi-model Kokoro ONNX discovery, session caching, and Opus disk cache."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        *,
        synth_fn: Callable[..., tuple[np.ndarray, int]] | None = None,
        voices_override: list[str] | None = None,
        models_override: list[ModelCatalogEntry] | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self._synth_fn = synth_fn
        self._synth_accepts_model = False
        if synth_fn is not None:
            params = list(inspect.signature(synth_fn).parameters.values())
            self._synth_accepts_model = len(params) >= 5 or any(
                p.kind == inspect.Parameter.VAR_POSITIONAL for p in params
            )

        self._voices_override = sorted(voices_override) if voices_override else None
        self._models_override = list(models_override) if models_override is not None else None

        self._catalog: dict[str, ModelCatalogEntry] = {}
        self._kokoro_sessions: dict[str, Any] = {}
        self._default_model_id: str | None = None
        self._models_loaded = False

        self._session_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._key_locks: dict[tuple[str, str, str, int, int], asyncio.Lock] = {}
        self._pregen_semaphore = asyncio.Semaphore(1)
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._closed = False

    @property
    def models_loaded(self) -> bool:
        """True if at least one Kokoro ONNX model (or test synth_fn) is ready."""
        return self._models_loaded or (self._synth_fn is not None)

    def _model_sort_priority(self, entry: ModelCatalogEntry) -> tuple[int, str]:
        """Order discovered models with Kokoro v1.1 primary first, then v1.1 variants, then v1.0."""
        mid = entry.id.lower()
        if mid == "kokoro-v1.1":
            return (0, mid)
        if mid.startswith("kokoro-v1.1"):
            return (1, mid)
        if mid == "kokoro-v1.0":
            return (2, mid)
        if mid.startswith("kokoro-v1.0"):
            return (3, mid)
        return (4, mid)

    def discover_models(self) -> list[ModelCatalogEntry]:
        """Scan models_dir for all *.onnx files and pair each with its matching voices-*.bin."""
        if self._models_override is not None:
            ordered = sorted(self._models_override, key=self._model_sort_priority)
            self._catalog = {m.id: m for m in ordered}
            return ordered

        models_dir = self.settings.models_dir or self.settings.model_path.parent
        onnx_files: list[Path] = []
        if models_dir.is_dir():
            onnx_files.extend(sorted(p for p in models_dir.glob("*.onnx") if p.is_file()))

        if self.settings.model_path.is_file() and self.settings.model_path not in onnx_files:
            onnx_files.append(self.settings.model_path)

        voices_files: list[Path] = []
        if models_dir.is_dir():
            voices_files.extend(sorted(p for p in models_dir.glob("*.bin") if p.is_file()))
        if self.settings.voices_path.is_file() and self.settings.voices_path not in voices_files:
            voices_files.append(self.settings.voices_path)

        discovered: list[ModelCatalogEntry] = []
        seen_ids: set[str] = set()

        for onnx_path in onnx_files:
            model_id = model_id_from_onnx_path(onnx_path)
            if model_id in seen_ids:
                continue

            explicit_voices = (
                self.settings.voices_path
                if onnx_path == self.settings.model_path and self.settings.voices_path.is_file()
                else None
            )
            paired_voices = pair_voices_file_for_model(
                onnx_path=onnx_path,
                voices_candidates=voices_files,
                explicit_voices_path=explicit_voices,
            )
            if paired_voices is None or not paired_voices.is_file():
                logger.warning(
                    "Skipping ONNX model %s because no voices-*.bin archive was found.",
                    onnx_path.name,
                )
                continue

            voices = (
                list(self._voices_override)
                if self._voices_override is not None
                else read_voices_archive_keys(paired_voices)
            )
            seen_ids.add(model_id)
            discovered.append(
                ModelCatalogEntry(
                    id=model_id,
                    filename=onnx_path.name,
                    onnx_path=onnx_path,
                    voices_file=paired_voices.name,
                    voices_path=paired_voices,
                    voices=voices,
                )
            )

        if not discovered and self._synth_fn is not None:
            # Provide a deterministic virtual catalog entry when synth_fn is injected in tests.
            fallback_voices = (
                list(self._voices_override)
                if self._voices_override is not None
                else list(FALLBACK_VOICES)
            )
            discovered.append(
                ModelCatalogEntry(
                    id=DEFAULT_MODEL_ID,
                    filename=f"{DEFAULT_MODEL_ID}.onnx",
                    onnx_path=self.settings.model_path,
                    voices_file="voices-v1.1.bin",
                    voices_path=self.settings.voices_path,
                    voices=fallback_voices,
                )
            )

        discovered.sort(key=self._model_sort_priority)
        self._catalog = {m.id: m for m in discovered}

        # Pick default model
        preferred_id = self.settings.default_model
        if preferred_id and preferred_id in self._catalog:
            self._default_model_id = preferred_id
        elif self.settings.model_path.is_file():
            primary_id = model_id_from_onnx_path(self.settings.model_path)
            if primary_id in self._catalog:
                self._default_model_id = primary_id
            elif discovered:
                self._default_model_id = discovered[0].id
        elif discovered:
            self._default_model_id = discovered[0].id
        else:
            self._default_model_id = None

        return discovered

    def load_models(self) -> bool:
        """Discover all models in server/models/ and warm up the default model session."""
        discovered = self.discover_models()
        if self._synth_fn is not None:
            self._models_loaded = True
            return True

        if not discovered:
            logger.info(
                "No Kokoro *.onnx + voices-*.bin pairs found in %s; starting with models_loaded=False",
                self.settings.models_dir,
            )
            self._models_loaded = False
            return False

        target_id = self._default_model_id or discovered[0].id
        self._get_or_load_session(target_id)
        self._models_loaded = True
        logger.info(
            "Discovered %d Kokoro model(s): %s (default=%s)",
            len(discovered),
            [m.id for m in discovered],
            target_id,
        )
        return True

    def _get_or_load_session(self, model_id: str) -> Any:
        """Return cached Kokoro ONNX session for `model_id`, loading on demand if needed."""
        with self._session_lock:
            existing = self._kokoro_sessions.get(model_id)
            if existing is not None:
                return existing

            entry = self._catalog.get(model_id)
            if entry is None:
                raise InvalidModelError(f"Model {model_id!r} not found.")

            from kokoro_onnx import Kokoro

            session = Kokoro(str(entry.onnx_path), str(entry.voices_path))
            self._kokoro_sessions[model_id] = session
            # Refresh authoritative voice list from loaded archive
            entry.voices = sorted(session.get_voices())
            logger.info(
                "Initialized Kokoro ONNX session for model=%s (%s + %s)",
                model_id,
                entry.filename,
                entry.voices_file,
            )
            return session

    def list_models_payload(self) -> dict[str, Any]:
        """Refresh non-override model catalog from disk and return GET /models payload."""
        if self._models_override is None and not self._catalog:
            self.discover_models()
        ordered = sorted(self._catalog.values(), key=self._model_sort_priority)
        return {
            "models": [m.to_api_dict() for m in ordered],
            "default_model": self.resolve_default_model_id(),
        }

    def resolve_default_model_id(self) -> str | None:
        """Return the active default model_id, or None if no models exist."""
        if self._default_model_id and self._default_model_id in self._catalog:
            return self._default_model_id
        if self._catalog:
            ordered = sorted(self._catalog.values(), key=self._model_sort_priority)
            return ordered[0].id
        return DEFAULT_MODEL_ID if self._synth_fn is not None else None

    def validate_model_id(self, model_id: str | None) -> str:
        """Resolve and validate `model_id` against path traversal and discovered models."""
        resolved = (model_id or "").strip() or self.resolve_default_model_id()
        if not resolved:
            if not self.models_loaded:
                raise TTSUnavailableError(
                    "No Kokoro ONNX models are loaded in server/models/."
                )
            resolved = DEFAULT_MODEL_ID

        if ".." in resolved or not _SAFE_MODEL_RE.match(resolved):
            raise InvalidModelError(f"Invalid model identifier: {model_id!r}")

        if self._catalog and resolved not in self._catalog:
            available = sorted(self._catalog.keys())
            raise InvalidModelError(
                f"Model {resolved!r} not found in available models: {available}"
            )
        return resolved

    def get_voices(self, model_id: str | None = None) -> list[str]:
        """Return voices for `model_id` (or union for model='all', or default model)."""
        if model_id is not None and model_id.strip().lower() in {"all", "*"}:
            if self._catalog:
                union: set[str] = set()
                for entry in self._catalog.values():
                    union.update(entry.voices)
                return sorted(union)
            return list(self._voices_override or FALLBACK_VOICES)

        if model_id is not None and model_id.strip():
            valid_id = self.validate_model_id(model_id)
            entry = self._catalog.get(valid_id)
            if entry is not None:
                return list(entry.voices)

        default_mid = self.resolve_default_model_id()
        if default_mid and default_mid in self._catalog:
            return list(self._catalog[default_mid].voices)

        if self._voices_override is not None:
            return list(self._voices_override)
        return list(FALLBACK_VOICES)

    def resolve_default_voice(self, model_id: str | None = None) -> str:
        """Return configured default_voice if supported by `model_id`, else best English voice."""
        voices = self.get_voices(model_id)
        if not voices:
            return self.settings.default_voice
        if self.settings.default_voice in voices:
            return self.settings.default_voice
        for candidate in ("af_maple", "af_heart", "af_sol", "bf_vale", "af_bella", "af_sarah"):
            if candidate in voices:
                return candidate
        for v in voices:
            if v.startswith(("af_", "am_", "bf_", "bm_")):
                return v
        return voices[0]

    def validate_voice(self, voice: str, model_id: str | None = None) -> str:
        """Validate voice identifier against path traversal and the chosen model's voices."""
        cleaned = (voice or "").strip()
        if not cleaned or not _SAFE_TOKEN_RE.match(cleaned):
            raise InvalidVoiceError(f"Invalid voice identifier: {voice!r}")
        available = self.get_voices(model_id)
        if cleaned not in available:
            raise InvalidVoiceError(
                f"Voice {cleaned!r} not found in model {model_id or self.resolve_default_model_id()!r} "
                f"({len(available)} voices available)."
            )
        return cleaned

    def compute_effective_speed(self, requested_speed: float) -> float:
        """Apply TUITTS_SPEED_SCALE calibration and clamp to [0.5, 2.0]."""
        return calibrate_speed(requested_speed, self.settings.speed_scale)

    def get_opus_cache_path(
        self,
        book_id: str,
        model_id: str,
        voice: str,
        chapter_idx: int,
        sentence_idx: int,
    ) -> Path:
        """Return model-isolated Opus path: storage/cache/{book_id}/{model_id}/{voice}/{chapter_idx}_{sentence_idx}.opus."""
        if not _SAFE_TOKEN_RE.match(book_id):
            raise ValueError(f"Unsafe book_id: {book_id!r}")
        if ".." in model_id or not _SAFE_MODEL_RE.match(model_id):
            raise InvalidModelError(f"Unsafe model_id: {model_id!r}")
        if not _SAFE_TOKEN_RE.match(voice):
            raise InvalidVoiceError(f"Unsafe voice identifier: {voice!r}")
        return (
            self.settings.cache_dir
            / book_id
            / model_id
            / voice
            / f"{int(chapter_idx)}_{int(sentence_idx)}.opus"
        )

    def _get_key_lock(
        self,
        book_id: str,
        model_id: str,
        voice: str,
        chapter_idx: int,
        sentence_idx: int,
    ) -> asyncio.Lock:
        key = (book_id, model_id, voice, chapter_idx, sentence_idx)
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
        return lock

    def _synthesize_and_encode_sync(
        self,
        *,
        model_id: str,
        text: str,
        voice: str,
        effective_speed: float,
        opus_path: Path,
    ) -> int:
        """Run blocking Kokoro inference for `model_id` + ffmpeg Opus encoding + duration measurement."""
        if self._synth_fn is None and not self._catalog:
            raise TTSUnavailableError(
                "No Kokoro ONNX models are available in server/models/."
            )

        lang = voice_to_lang(voice)
        if self._synth_fn is not None:
            with self._infer_lock:
                if self._synth_accepts_model:
                    samples, sample_rate = self._synth_fn(
                        text, voice, effective_speed, lang, model_id
                    )
                else:
                    samples, sample_rate = self._synth_fn(text, voice, effective_speed, lang)
        else:
            kokoro = self._get_or_load_session(model_id)
            with self._infer_lock:
                try:
                    samples, sample_rate = kokoro.create(
                        text,
                        voice=voice,
                        speed=effective_speed,
                        lang=lang,
                    )
                except ValueError as exc:
                    if "Nothing to synthesize" in str(exc) or "No phonemes" in str(exc):
                        samples = np.zeros(int(SAMPLE_RATE_DEFAULT * 0.15), dtype=np.float32)
                        sample_rate = SAMPLE_RATE_DEFAULT
                    else:
                        raise

        pcm_fallback_ms = max(
            1, int(round((np.asarray(samples).size / float(sample_rate)) * 1000.0))
        )
        encode_pcm_to_opus(samples, sample_rate, opus_path)
        return measure_opus_duration_ms(opus_path, fallback_ms=pcm_fallback_ms)

    async def ensure_sentence_audio(
        self,
        *,
        book_id: str,
        chapter_idx: int,
        sentence_idx: int,
        text: str,
        voice: str,
        model_id: str | None = None,
        requested_speed: float = 1.0,
    ) -> SynthesisResult:
        """Return cached .opus audio for (book, model, voice, ch, sent) or synthesize and cache."""
        if not self.models_loaded and not self._catalog:
            raise TTSUnavailableError(
                "Kokoro ONNX models are not loaded. Place *.onnx and voices-*.bin in server/models/."
            )

        validated_model = self.validate_model_id(model_id)
        validated_voice = self.validate_voice(voice, model_id=validated_model)
        effective_speed = self.compute_effective_speed(requested_speed)
        opus_path = self.get_opus_cache_path(
            book_id=book_id,
            model_id=validated_model,
            voice=validated_voice,
            chapter_idx=chapter_idx,
            sentence_idx=sentence_idx,
        )

        lock = self._get_key_lock(
            book_id, validated_model, validated_voice, chapter_idx, sentence_idx
        )
        async with lock:
            cached = self.db.get_cached_audio(
                book_id, validated_model, validated_voice, chapter_idx, sentence_idx
            )
            if (
                cached is not None
                and opus_path.is_file()
                and opus_path.stat().st_size > 0
                and abs(float(cached["effective_speed"]) - effective_speed) < 1e-4
            ):
                return SynthesisResult(
                    model_id=validated_model,
                    opus_path=opus_path,
                    duration_ms=int(cached["duration_ms"]),
                    effective_speed=effective_speed,
                    cache_hit=True,
                )

            if not self.models_loaded:
                raise TTSUnavailableError(
                    "Kokoro ONNX models are not loaded in server/models/."
                )

            duration_ms = await asyncio.to_thread(
                self._synthesize_and_encode_sync,
                model_id=validated_model,
                text=text,
                voice=validated_voice,
                effective_speed=effective_speed,
                opus_path=opus_path,
            )

            self.db.record_cached_audio(
                book_id=book_id,
                model_id=validated_model,
                voice=validated_voice,
                chapter_idx=chapter_idx,
                sentence_idx=sentence_idx,
                effective_speed=effective_speed,
                duration_ms=duration_ms,
                opus_path=str(opus_path),
            )

            return SynthesisResult(
                model_id=validated_model,
                opus_path=opus_path,
                duration_ms=duration_ms,
                effective_speed=effective_speed,
                cache_hit=False,
            )

    async def pregenerate_next_sentences(
        self,
        *,
        book_id: str,
        chapter_idx: int,
        after_sentence_idx: int,
        voice: str,
        model_id: str | None = None,
        requested_speed: float = 1.0,
        count: int | None = None,
    ) -> int:
        """Synthesize and cache the next 3-5 sentences in the chapter asynchronously."""
        if self._closed or not self.models_loaded:
            return 0

        window = self.settings.pregen_count if count is None else count
        window = max(MIN_PREGEN_COUNT, min(MAX_PREGEN_COUNT, int(window)))

        upcoming = self.db.get_sentences_range(
            book_id=book_id,
            chapter_idx=chapter_idx,
            start_sentence_idx=after_sentence_idx + 1,
            count=window,
        )
        if not upcoming:
            return 0

        generated = 0
        async with self._pregen_semaphore:
            for row in upcoming:
                if self._closed or self.db.get_book(book_id) is None:
                    break
                try:
                    await self.ensure_sentence_audio(
                        book_id=book_id,
                        chapter_idx=chapter_idx,
                        sentence_idx=int(row["sentence_idx"]),
                        text=str(row["text"]),
                        voice=voice,
                        model_id=model_id,
                        requested_speed=requested_speed,
                    )
                    generated += 1
                except Exception as exc:
                    logger.warning(
                        "Background pre-generation failed for book=%s model=%s ch=%s s=%s: %s",
                        book_id,
                        model_id,
                        chapter_idx,
                        row["sentence_idx"],
                        exc,
                    )
                    break
        return generated

    def schedule_pregeneration(
        self,
        *,
        book_id: str,
        chapter_idx: int,
        after_sentence_idx: int,
        voice: str,
        model_id: str | None = None,
        requested_speed: float = 1.0,
        count: int | None = None,
    ) -> asyncio.Task[int] | None:
        """Spawn a tracked background task to pre-generate the next 3-5 sentences."""
        if self._closed or not self.models_loaded:
            return None

        task = asyncio.create_task(
            self.pregenerate_next_sentences(
                book_id=book_id,
                chapter_idx=chapter_idx,
                after_sentence_idx=after_sentence_idx,
                voice=voice,
                model_id=model_id,
                requested_speed=requested_speed,
                count=count,
            )
        )
        self._bg_tasks.add(task)  # type: ignore[arg-type]
        task.add_done_callback(self._bg_tasks.discard)  # type: ignore[arg-type]
        return task

    async def wait_for_pregeneration(self, timeout: float = 15.0) -> None:
        """Await all currently scheduled background pre-generation tasks."""
        while self._bg_tasks:
            pending = list(self._bg_tasks)
            await asyncio.wait_for(
                asyncio.gather(*pending, return_exceptions=True),
                timeout=timeout,
            )

    async def aclose(self) -> None:
        """Cancel and drain any pending background pre-generation tasks on shutdown."""
        self._closed = True
        if self._bg_tasks:
            pending = list(self._bg_tasks)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            self._bg_tasks.clear()
        self._kokoro_sessions.clear()
