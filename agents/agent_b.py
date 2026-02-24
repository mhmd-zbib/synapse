"""
Agent B — Worker agent.

Skill advertised: ``text_reverser``
Accepts tasks of the form::

    {"text_to_reverse": "<some string>"}

Replies with::

    {"original_text": "<some string>", "reversed_text": "<reversed>"}

Usage:
    python agents/agent_b.py
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path
from typing import Any

# Allow running from the project root without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synapse.ari import AgentARI, SynapseConnectionError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("AgentB")

AGENT_ID = "AgentB"
SKILLS = ["text_reverser"]


# ── Domain logic ──────────────────────────────────────────────────────────────


def reverse_text(text: str) -> str:
    return text[::-1]


def process_task(content: Any) -> dict[str, str] | None:
    """
    Validate and execute a text_reverser task.

    Returns the result dict, or ``None`` if the content is malformed.
    """
    if not isinstance(content, dict):
        return None
    text = content.get("text_to_reverse")
    if not isinstance(text, str):
        return None
    return {"original_text": text, "reversed_text": reverse_text(text)}


# ── Agent lifecycle ───────────────────────────────────────────────────────────


async def run() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    try:
        async with AgentARI(AGENT_ID) as ari:
            if not await ari.register(SKILLS):
                logger.error("Registration failed — exiting.")
                return

            logger.info("Ready. Waiting for tasks...")

            while not stop_event.is_set():
                try:
                    message = await ari.receive_message(timeout=1.0)
                except asyncio.TimeoutError:
                    # Poll stop_event once per second.
                    continue

                sender_id: str | None = message.get("sender_id")
                content: Any = message.get("content")

                result = process_task(content)
                if result is None:
                    logger.warning(
                        "Malformed task from %r — expected {text_to_reverse: str}, got: %r",
                        sender_id,
                        content,
                    )
                    continue

                logger.info(
                    "Task from %r: %r → %r",
                    sender_id,
                    result["original_text"],
                    result["reversed_text"],
                )
                await ari.send_message(sender_id, result)

    except SynapseConnectionError as exc:
        logger.error("Cannot connect to Synapse server: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(run())
