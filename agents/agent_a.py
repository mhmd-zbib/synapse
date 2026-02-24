"""
Agent A — Manager / orchestrator agent.

Demonstrates the full happy-path workflow:
  1. Connect to the Synapse server.
  2. Discover an agent that offers the ``text_reverser`` skill.
  3. Delegate a task and await the result.

Usage:
    python agents/agent_a.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any

# Allow running from the project root without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synapse.ari import AgentARI, SynapseConnectionError, SynapseTimeoutError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("AgentA")

AGENT_ID = "AgentA"
SKILL_NEEDED = "text_reverser"
TASK_TEXT = "hello world"
RESULT_TIMEOUT = 15.0  # seconds


async def run() -> None:
    try:
        async with AgentARI(AGENT_ID) as ari:
            # Agent A doesn't advertise any skills of its own.
            if not await ari.register([]):
                logger.error("Registration failed — exiting.")
                return

            # ── Step 1: Discover a worker ─────────────────────────────────────
            agent_id, _ = await ari.discover(SKILL_NEEDED)
            if agent_id is None:
                logger.error(
                    "No agent found offering skill=%r — is Agent B running?",
                    SKILL_NEEDED,
                )
                return

            # ── Step 2: Delegate the task ─────────────────────────────────────
            task: dict[str, Any] = {"text_to_reverse": TASK_TEXT}
            logger.info("Sending task to %r: %r", agent_id, task)
            await ari.send_message(agent_id, task)

            # ── Step 3: Await the result ──────────────────────────────────────
            logger.info("Waiting for result (timeout=%.0fs)…", RESULT_TIMEOUT)
            try:
                response = await ari.receive_message(timeout=RESULT_TIMEOUT)
            except asyncio.TimeoutError:
                logger.error(
                    "Timed out waiting for a response from %r.", agent_id
                )
                return

            result: Any = response.get("content", {})
            reversed_text: str = result.get("reversed_text", "<missing>")

            logger.info(
                'Task complete. "%s" → "%s"',
                TASK_TEXT,
                reversed_text,
            )

    except SynapseConnectionError as exc:
        logger.error("Cannot connect to Synapse server: %s", exc)
        sys.exit(1)
    except SynapseTimeoutError as exc:
        logger.error("Server response timed out: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(run())
