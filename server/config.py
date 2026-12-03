# SPDX-License-Identifier: AGPL-3.0-or-later
"""Central configuration, multi-model discovery, and speed calibration for KokoRead."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
MODELS_DIR = SERVER_DIR / "models"

DEFAULT_SERVER_URL = "http://100.77.26.23:8881"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8881
DEFAULT_VOICE = "af_maple"
DEFAULT_MODEL_ID = "kokoro-v1.1"

DEFAULT_SPEED_SCALE = 0.88
MIN_EFFECTIVE_SPEED = 0.5
MAX_EFFECTIVE_SPEED = 2.0

DEFAULT_PREGEN_COUNT = 4
MIN_PREGEN_COUNT = 3
MAX_PREGEN_COUNT = 5

# Deterministic fallback voice IDs used when no voice archive files exist on disk.
FALLBACK_VOICES: list[str] = [
    "af_alloy",
    "af_aoede",
    "af_bella",
    "af_heart",
    "af_jessica",
    "af_kore",
    "af_maple",
    "af_nicole",
    "af_nova",
    "af_river",
    "af_sarah",
    "af_sky",
    "af_sol",
    "am_adam",
    "am_echo",
    "am_eric",
    "am_fenrir",
    "am_liam",
    "am_michael",
    "am_onyx",
    "am_puck",
    "am_santa",
    "bf_alice",
    "bf_emma",
    "bf_isabella",
    "bf_lily",
    "bf_vale",
    "bm_daniel",
    "bm_fable",
    "bm_george",
    "bm_lewis",
]

_VOICE_PREFIX_LANG_MAP: dict[str, str] = {
    "a": "en-us",
    "b": "en-gb",
    "e": "es",
    "f": "fr-fr",
    "h": "hi",
    "i": "it",
    "j": "ja",
    "p": "pt-br",
    "z": "cmn",
}

_QUANT_SUFFIX_RE = re.compile(r"(?:[._-](?:fp16|int8|fp32|q8|q4|gpu))+$", re.IGNORECASE)


def get_speed_scale_from_env() -> float:
    """Read TUITTS_SPEED_SCALE from environment, defaulting to 0.88."""
    raw = os.getenv("TUITTS_SPEED_SCALE", str(DEFAULT_SPEED_SCALE))
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_SPEED_SCALE
    return value if value > 0 else DEFAULT_SPEED_SCALE


def calibrate_speed(requested_speed: float, speed_scale: float | None = None) -> float:
    """Scale requested playback speed by TUITTS_SPEED_SCALE and clamp to [0.5, 2.0]."""
    scale = get_speed_scale_from_env() if speed_scale is None else speed_scale
    effective = requested_speed * scale
    clamped = max(MIN_EFFECTIVE_SPEED, min(MAX_EFFECTIVE_SPEED, effective))
    return round(clamped, 4)


def voice_to_lang(voice: str) -> str:
    """Map Kokoro voice prefix to espeak-ng language code."""
    prefix = (voice or "").strip().lower()[:1]
    return _VOICE_PREFIX_LANG_MAP.get(prefix, "en-us")


def model_id_from_onnx_path(onnx_path: Path) -> str:
    """Derive clean URL/filesystem-safe model_id from an ONNX filename."""
    name = onnx_path.name
    stem = name[:-5] if name.lower().endswith(".onnx") else onnx_path.stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", stem).strip("._-")
    return cleaned or "kokoro"


def pair_voices_file_for_model(
    onnx_path: Path,
    voices_candidates: list[Path],
    explicit_voices_path: Path | None = None,
) -> Path | None:
    """Pair a discovered *.onnx model with its best-matching voices-*.bin archive."""
    if explicit_voices_path is not None and explicit_voices_path.is_file():
        return explicit_voices_path
    if not voices_candidates:
        return None

    by_name = {p.name.lower(): p for p in voices_candidates}
    stem = onnx_path.name[:-5] if onnx_path.name.lower().endswith(".onnx") else onnx_path.stem
    lower_stem = stem.lower()

    suffix = lower_stem[7:] if lower_stem.startswith("kokoro-") else lower_stem
    base_suffix = _QUANT_SUFFIX_RE.sub("", suffix)

    # 1. Exact suffix matches (e.g. kokoro-v1.1-zh.onnx -> voices-v1.1-zh.bin)
    for candidate_name in (
        f"voices-{suffix}.bin",
        f"voices_{suffix}.bin",
        f"{lower_stem}-voices.bin",
        f"{lower_stem}.bin",
    ):
        if candidate_name in by_name:
            return by_name[candidate_name]

    # 2. Quantization-stripped base suffix matches (e.g. kokoro-v1.0.fp16.onnx -> voices-v1.0.bin)
    if base_suffix != suffix:
        for candidate_name in (
            f"voices-{base_suffix}.bin",
            f"voices_{base_suffix}.bin",
        ):
            if candidate_name in by_name:
                return by_name[candidate_name]

    # 3. Version family prefix match (e.g. v1.1* -> voices-v1.1*.bin, v1.0* -> voices-v1.0*.bin)
    version_match = re.search(r"v\d+(?:[._]\d+)?", base_suffix)
    if version_match:
        ver_tag = version_match.group(0)
        family_matches = [p for p in voices_candidates if ver_tag in p.name.lower()]
        if family_matches:
            exact_ver = f"voices-{ver_tag}.bin"
            for p in family_matches:
                if p.name.lower() == exact_ver:
                    return p
            return family_matches[0]

    # 4. General fallback: prefer voices-v1.1.bin -> voices-v1.1*.bin -> voices-v1.0.bin -> first .bin
    for preferred in ("voices-v1.1.bin", "voices-v1.1-zh.bin", "voices-v1.0.bin", "voices.bin"):
        if preferred in by_name:
            return by_name[preferred]

    voices_prefixed = [p for p in voices_candidates if p.name.lower().startswith("voices")]
    return voices_prefixed[0] if voices_prefixed else voices_candidates[0]


def resolve_kokoro_model_path(candidate: Path) -> Path:
    """Resolve candidate model path with auto-fallback to kokoro-v1.1*.onnx or any *.onnx."""
    candidate = Path(candidate)
    if candidate.is_file():
        return candidate
    parent = candidate.parent
    if parent.is_dir():
        for pattern in ("kokoro-v1.1*.onnx", "*.onnx"):
            matches = sorted(p for p in parent.glob(pattern) if p.is_file())
            if matches:
                full_prec = [
                    p for p in matches if not p.name.endswith((".fp16.onnx", ".int8.onnx"))
                ]
                return full_prec[0] if full_prec else matches[0]
    return candidate


def resolve_kokoro_voices_path(candidate: Path) -> Path:
    """Resolve candidate voices path with auto-fallback to voices-v1.1*.bin or any voices*.bin."""
    candidate = Path(candidate)
    if candidate.is_file():
        return candidate
    parent = candidate.parent
    if parent.is_dir():
        for pattern in ("voices-v1.1*.bin", "voices*.bin", "*.bin"):
            matches = sorted(p for p in parent.glob(pattern) if p.is_file())
            if matches:
                return matches[0]
    return candidate


@dataclass(slots=True)
class Settings:
    """Resolved server filesystem paths and runtime parameters."""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    models_dir: Path | None = None
    model_path: Path = field(default_factory=lambda: MODELS_DIR / "kokoro-v1.1.onnx")
    voices_path: Path = field(default_factory=lambda: MODELS_DIR / "voices-v1.1.bin")
    default_model: str | None = None
    storage_dir: Path = field(default_factory=lambda: SERVER_DIR / "storage")
    db_path: Path | None = None
    default_voice: str = DEFAULT_VOICE
    speed_scale: float = DEFAULT_SPEED_SCALE
    pregen_count: int = DEFAULT_PREGEN_COUNT

    def __post_init__(self) -> None:
        raw_model_path = Path(self.model_path)
        raw_voices_path = Path(self.voices_path)
        if self.models_dir is None:
            self.models_dir = raw_model_path.parent
        else:
            self.models_dir = Path(self.models_dir)

        self.model_path = resolve_kokoro_model_path(raw_model_path)
        self.voices_path = resolve_kokoro_voices_path(raw_voices_path)
        self.storage_dir = Path(self.storage_dir)
        if self.db_path is None:
            self.db_path = self.storage_dir / "kokoread.db"
        else:
            self.db_path = Path(self.db_path)
        self.pregen_count = max(MIN_PREGEN_COUNT, min(MAX_PREGEN_COUNT, int(self.pregen_count)))

    @property
    def books_dir(self) -> Path:
        return self.storage_dir / "books"

    @property
    def covers_dir(self) -> Path:
        return self.storage_dir / "covers"

    @property
    def cache_dir(self) -> Path:
        return self.storage_dir / "cache"

    def ensure_directories(self) -> None:
        """Create required model and storage directories if absent."""
        assert self.models_dir is not None
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        self.voices_path.parent.mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.books_dir.mkdir(parents=True, exist_ok=True)
        self.covers_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        assert self.db_path is not None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> Settings:
        """Construct Settings from environment variables with port 8881 and multi-model defaults."""
        storage_dir = Path(os.getenv("KOKOREAD_STORAGE_DIR", str(SERVER_DIR / "storage")))
        db_env = os.getenv("KOKOREAD_DB_PATH")
        db_path = Path(db_env) if db_env else (storage_dir / "kokoread.db")

        models_dir_env = os.getenv("KOKOREAD_MODELS_DIR")
        models_dir = Path(models_dir_env) if models_dir_env else MODELS_DIR

        raw_model = (
            os.getenv("KOKORO_MODEL_PATH")
            or os.getenv("KOKOREAD_MODEL_PATH")
            or str(models_dir / "kokoro-v1.1.onnx")
        )
        raw_voices = (
            os.getenv("KOKORO_VOICES_PATH")
            or os.getenv("KOKOREAD_VOICES_PATH")
            or str(models_dir / "voices-v1.1.bin")
        )

        # If KOKORO_MODEL_PATH points to a custom folder and KOKOREAD_MODELS_DIR wasn't set,
        # scan that folder for sibling models.
        if not models_dir_env and (
            os.getenv("KOKORO_MODEL_PATH") or os.getenv("KOKOREAD_MODEL_PATH")
        ):
            models_dir = Path(raw_model).parent

        default_model = os.getenv("KOKOREAD_DEFAULT_MODEL") or None
        host = os.getenv("KOKOREAD_HOST", DEFAULT_HOST)
        port = int(os.getenv("KOKOREAD_PORT", str(DEFAULT_PORT)))
        default_voice = os.getenv("KOKOREAD_DEFAULT_VOICE", DEFAULT_VOICE)
        speed_scale = get_speed_scale_from_env()
        try:
            pregen_raw = int(os.getenv("KOKOREAD_PREGEN_COUNT", str(DEFAULT_PREGEN_COUNT)))
        except ValueError:
            pregen_raw = DEFAULT_PREGEN_COUNT

        return cls(
            host=host,
            port=port,
            models_dir=models_dir,
            model_path=resolve_kokoro_model_path(Path(raw_model)),
            voices_path=resolve_kokoro_voices_path(Path(raw_voices)),
            default_model=default_model,
            storage_dir=storage_dir,
            db_path=db_path,
            default_voice=default_voice,
            speed_scale=speed_scale,
            pregen_count=pregen_raw,
        )
