"""
Agent Registry — thread-safe, in-memory store of connected agents.

The registry is the single source of truth for which agents are online and
what skills they advertise.  All mutations are protected by an asyncio lock
so the server can safely call these methods from concurrent connection handlers.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    # Avoid a hard import of the websockets internals at module load time;
    # the actual socket objects are only stored, never constructed, here.
    pass

logger = logging.getLogger(__name__)


@dataclass
class AgentRecord:
    """Everything the registry knows about a single connected agent."""

    agent_id: str
    skills: frozenset[str]
    websocket: Any  # websockets.WebSocketServerProtocol (kept as Any for version flexibility)

    def has_skill(self, skill: str) -> bool:
        return skill in self.skills


class AgentRegistry:
    """
    Asyncio-safe in-memory registry of connected agents.

    Designed for single-process use; no persistence or cross-process
    coordination is required for the MVP.
    """

    def __init__(self) -> None:
        self._agents: dict[str, AgentRecord] = {}
        self._lock = asyncio.Lock()

    # ── Mutation ──────────────────────────────────────────────────────────────

    async def register(
        self,
        agent_id: str,
        skills: list[str],
        websocket: Any,
    ) -> None:
        """Add or replace an agent registration."""
        async with self._lock:
            self._agents[agent_id] = AgentRecord(
                agent_id=agent_id,
                skills=frozenset(skills),
                websocket=websocket,
            )
        logger.info("Registered  agent_id=%r  skills=%s", agent_id, skills)

    async def unregister(self, agent_id: str) -> None:
        """Remove an agent; silently ignores unknown IDs."""
        async with self._lock:
            removed = self._agents.pop(agent_id, None)
        if removed is not None:
            logger.info("Unregistered  agent_id=%r", agent_id)

    # ── Query ─────────────────────────────────────────────────────────────────

    async def get(self, agent_id: str) -> AgentRecord | None:
        """Return the record for *agent_id*, or ``None`` if not registered."""
        async with self._lock:
            return self._agents.get(agent_id)

    async def find_by_skill(
        self,
        skill: str,
        *,
        exclude: str | None = None,
    ) -> AgentRecord | None:
        """
        Return the first registered agent that advertises *skill*.

        Args:
            skill:   The capability being sought.
            exclude: Agent ID to skip (typically the requesting agent itself).
        """
        async with self._lock:
            for agent_id, record in self._agents.items():
                if agent_id != exclude and record.has_skill(skill):
                    return record
        return None

    async def count(self) -> int:
        """Return the number of currently connected agents."""
        async with self._lock:
            return len(self._agents)
