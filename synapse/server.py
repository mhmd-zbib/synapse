"""
Synapse Central Server — WebSocket hub for agent registration, discovery, and
message relay.

Responsibilities:
  • Accept incoming WebSocket connections from agents.
  • Maintain an AgentRegistry of who is connected and what they can do.
  • Handle REGISTER, DISCOVER, and RELAY message types.
  • Forward RELAY payloads to target agents (server-side relay, MVP pattern).
  • Shut down gracefully on SIGINT / SIGTERM.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Any

import websockets
import websockets.exceptions

from synapse.protocol import (
    DiscoveryResponseMessage,
    ErrorMessage,
    MessageType,
    ProtocolError,
    RegistrationAckMessage,
    RelayedMessage,
    parse_message,
)
from synapse.registry import AgentRegistry

logger = logging.getLogger(__name__)


class SynapseServer:
    """
    The central Synapse server.

    Usage::

        server = SynapseServer(host="localhost", port=8765)
        asyncio.run(server.start())
    """

    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._registry = AgentRegistry()

    # ── Message handlers ──────────────────────────────────────────────────────

    async def _handle_register(
        self,
        websocket: Any,
        data: dict[str, Any],
    ) -> None:
        agent_id: str | None = data.get("agent_id")
        skills: Any = data.get("skills", [])

        if not agent_id or not isinstance(agent_id, str):
            await websocket.send(
                ErrorMessage(
                    code="INVALID_REGISTER",
                    message="'agent_id' must be a non-empty string",
                ).to_json()
            )
            return

        if not isinstance(skills, list) or not all(isinstance(s, str) for s in skills):
            await websocket.send(
                ErrorMessage(
                    code="INVALID_REGISTER",
                    message="'skills' must be a list of strings",
                ).to_json()
            )
            return

        await self._registry.register(agent_id, skills, websocket)
        await websocket.send(RegistrationAckMessage(status="success").to_json())

    async def _handle_discover(
        self,
        websocket: Any,
        data: dict[str, Any],
    ) -> None:
        requesting_id: str | None = data.get("agent_id")
        skill_needed: str | None = data.get("skill_needed")

        if not skill_needed or not isinstance(skill_needed, str):
            await websocket.send(
                ErrorMessage(
                    code="INVALID_DISCOVER",
                    message="'skill_needed' must be a non-empty string",
                ).to_json()
            )
            return

        record = await self._registry.find_by_skill(skill_needed, exclude=requesting_id)

        if record:
            logger.info(
                "Discovery  requester=%r  skill=%r  matched=%r",
                requesting_id,
                skill_needed,
                record.agent_id,
            )
            await websocket.send(
                DiscoveryResponseMessage(
                    status="found",
                    agent_id=record.agent_id,
                    address=record.agent_id,  # MVP: agent_id doubles as relay address
                ).to_json()
            )
        else:
            logger.info(
                "Discovery  requester=%r  skill=%r  matched=None",
                requesting_id,
                skill_needed,
            )
            await websocket.send(DiscoveryResponseMessage(status="not_found").to_json())

    async def _handle_relay(self, data: dict[str, Any]) -> None:
        sender_id: str | None = data.get("sender_id")
        target_id: str | None = data.get("target_id")
        content: Any = data.get("content")

        if not sender_id or not target_id:
            logger.warning("Relay message missing sender_id or target_id — dropped")
            return

        target = await self._registry.get(target_id)
        if target is None:
            logger.warning(
                "Relay failed: target agent_id=%r is not connected", target_id
            )
            return

        try:
            await target.websocket.send(
                RelayedMessage(sender_id=sender_id, content=content).to_json()
            )
            logger.info("Relayed  from=%r  to=%r", sender_id, target_id)
        except websockets.exceptions.ConnectionClosed:
            logger.warning(
                "Relay failed: target agent_id=%r connection was closed", target_id
            )
            await self._registry.unregister(target_id)

    # ── Connection lifecycle ───────────────────────────────────────────────────

    async def _connection_handler(self, websocket: Any) -> None:
        """
        Entry-point for each new WebSocket connection.

        Reads messages in a loop, dispatches to the appropriate handler, and
        ensures the agent is removed from the registry on disconnect.
        """
        peer = websocket.remote_address
        agent_id: str | None = None
        logger.info("New connection  peer=%s", peer)

        try:
            async for raw in websocket:
                try:
                    data = parse_message(raw)
                except ProtocolError as exc:
                    logger.warning("Parse error  peer=%s  error=%s", peer, exc)
                    await websocket.send(
                        ErrorMessage(code="PARSE_ERROR", message=str(exc)).to_json()
                    )
                    continue

                msg_type: str = data.get("type", "")

                if msg_type == MessageType.REGISTER:
                    agent_id = data.get("agent_id")
                    await self._handle_register(websocket, data)

                elif msg_type == MessageType.DISCOVER:
                    await self._handle_discover(websocket, data)

                elif msg_type == MessageType.RELAY:
                    await self._handle_relay(data)

                else:
                    logger.warning(
                        "Unknown message type=%r  peer=%s", msg_type, peer
                    )
                    await websocket.send(
                        ErrorMessage(
                            code="UNKNOWN_TYPE",
                            message=f"Unrecognised message type: {msg_type!r}",
                        ).to_json()
                    )

        except websockets.exceptions.ConnectionClosedOK:
            logger.info("Clean disconnect  agent_id=%r  peer=%s", agent_id, peer)
        except websockets.exceptions.ConnectionClosedError as exc:
            logger.warning("Unclean disconnect  agent_id=%r  peer=%s  error=%s", agent_id, peer, exc)
        except Exception:
            logger.exception("Unexpected error  agent_id=%r  peer=%s", agent_id, peer)
        finally:
            if agent_id:
                await self._registry.unregister(agent_id)

    # ── Server lifecycle ──────────────────────────────────────────────────────

    async def start(self) -> None:
        """
        Start the WebSocket server and block until SIGINT or SIGTERM is received.
        """
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop_event.set)

        logger.info("Starting Synapse server on ws://%s:%d", self.host, self.port)

        async with websockets.serve(self._connection_handler, self.host, self.port):
            logger.info("Synapse server is ready. Waiting for agents...")
            await stop_event.wait()

        logger.info("Synapse server shut down gracefully.")
