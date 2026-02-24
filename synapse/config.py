"""
Runtime configuration sourced from environment variables with safe defaults.

Override any value at launch:
    SYNAPSE_HOST=0.0.0.0 SYNAPSE_PORT=9000 python server.py
"""

import os

# ── Server ───────────────────────────────────────────────────────────────────

SERVER_HOST: str = os.getenv("SYNAPSE_HOST", "localhost")
SERVER_PORT: int = int(os.getenv("SYNAPSE_PORT", "8765"))

# ── Client (ARI) ─────────────────────────────────────────────────────────────

SERVER_URI: str = os.getenv(
    "SYNAPSE_SERVER_URI",
    f"ws://{SERVER_HOST}:{SERVER_PORT}",
)

# ── Timeouts (seconds) ────────────────────────────────────────────────────────

CONNECT_TIMEOUT: float = float(os.getenv("SYNAPSE_CONNECT_TIMEOUT", "10"))
RESPONSE_TIMEOUT: float = float(os.getenv("SYNAPSE_RESPONSE_TIMEOUT", "30"))

# ── Retry ─────────────────────────────────────────────────────────────────────

MAX_RECONNECT_ATTEMPTS: int = int(os.getenv("SYNAPSE_MAX_RECONNECT_ATTEMPTS", "5"))
RECONNECT_BASE_DELAY: float = float(os.getenv("SYNAPSE_RECONNECT_BASE_DELAY", "1.0"))
