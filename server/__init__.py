# SPDX-License-Identifier: AGPL-3.0-or-later
"""KokoRead FastAPI backend package."""

from __future__ import annotations

import sys
from pathlib import Path

_SERVER_DIR = str(Path(__file__).resolve().parent)
if _SERVER_DIR not in sys.path:
    sys.path.insert(0, _SERVER_DIR)
