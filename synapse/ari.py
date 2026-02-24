"""
Agent Runtime Interface (ARI) — client library for interacting with the Synapse mesh.

Provides a high-level, asyncio-native API so that agent code stays clean and
free of protocol/transport concerns:

    async with AgentARI("MyAgent") as ari:
        await ari.register(["my_skill"])
        peer_id, _ = await ari.discover("other_skill")
        await ari.send_message(peer_id, {"key": "value"})
        reply = await ari.receive_message(timeout=15.0)
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import websockets
import websockets.exceptions

from synapse import config
from synapse.protocol import (
    DiscoverMessage,
    MessageType,
    ProtocolError,
    RegisterMessage,
    RelayMessage,
    parse_message,
)

logger = logging.getLogger(__name__)


# ── Custom exceptions ─────────────────────────────────────────────────────────


class SynapseConnectionError(RuntimeError):
    """Raised when the ARI cannot establish or maintain a server connection."""


class SynapseTimeoutError(TimeoutError):
    """Raised when a server response does not arrive within the allowed time."""


# ── ARI ───────────────────────────────────────────────────────────────────────


class AgentARI:
    """
    Agent Runtime Interface.

    Thread-safety: designed for single-task, asyncio-based agents.
    Do *not* call public methods from multiple concurrent tasks without
    external synchronisation.

    Args:
        agent_id:   Unique identifier for this agent.
        server_uri: WebSocket URI of the Synapse server.
    """

    def __init__(
        self,
        agent_id: str,
        server_uri: str = config.SERVER_URI,
    ) -> None:
        self.agent_id = agent_id
        self.server_uri = server_uri

        self._ws: Any | None = None  # websockets.WebSocketClientProtocol
        self._listener: asyncio.Task[None] | None = None

        # Server responses (acks, discovery replies, errors)
        self._response_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        # Peer messages forwarded by the server
        self._message_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    # ── Connection management ─────────────────────────────────────────────────

    async def connect(self) -> None:
        """
        Open a WebSocket connection to the Synapse server.

        Retries with exponential back-off up to ``config.MAX_RECONNECT_ATTEMPTS``
        times before raising :exc:`SynapseConnectionError`.
        """
        last_exc: Exception | None = None

        for attempt in range(1, config.MAX_RECONNECT_ATTEMPTS + 1):
            try:
                logger.info(
                    "[%s] Connecting to %s (attempt %d/%d)",
                    self.agent_id,
                    self.server_uri,
                    attempt,
                    config.MAX_RECONNECT_ATTEMPTS,
                )
                self._ws = await asyncio.wait_for(
                    websockets.connect(self.server_uri),
                    timeout=config.CONNECT_TIMEOUT,
                )
                self._listener = asyncio.create_task(
                    self._listen_loop(),
                    name=f"synapse-listener-{self.agent_id}",
                )
                logger.info("[%s] Connected.", self.agent_id)
                return

            except (OSError, websockets.exceptions.WebSocketException, TimeoutError) as exc:
                last_exc = exc
                delay = config.RECONNECT_BASE_DELAY * (2 ** (attempt - 1))
                logger.warning(
                    "[%s] Connection attempt %d failed: %s — retrying in %.1fs",
                    self.agent_id,
                    attempt,
                    exc,
                    delay,
                )
                if attempt < config.MAX_RECONNECT_ATTEMPTS:
                    await asyncio.sleep(delay)

        raise SynapseConnectionError(
            f"[{self.agent_id}] Could not connect after "
            f"{config.MAX_RECONNECT_ATTEMPTS} attempts: {last_exc}"
        )

    async def disconnect(self) -> None:
        """Close the connection and cancel the background listener."""
        if self._listener and not self._listener.done():
            self._listener.cancel()
            try:
                await self._listener
            except asyncio.CancelledError:
                pass
            self._listener = None

        if self._ws:
            await self._ws.close()
            self._ws = None

        logger.info("[%s] Disconnected.", self.agent_id)

    # ── Context manager ───────────────────────────────────────────────────────

    async def __aenter__(self) -> "AgentARI":
        await self.connect()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.disconnect()

    # ── Internal listener ─────────────────────────────────────────────────────

    async def _listen_loop(self) -> None:
        """
        Background task: read every message from the server and dispatch it to
        the appropriate internal queue.

        • Server responses  → ``_response_queue``
        • Peer messages     → ``_message_queue``
        """
        assert self._ws is not None  # guaranteed by connect()
        try:
            async for raw in self._ws:
                try:
                    data = parse_message(raw)
                except ProtocolError as exc:
                    logger.warning("[%s] Received invalid message: %s", self.agent_id, exc)
                    continue

                msg_type: str = data.get("type", "")

                if msg_type in (
                    MessageType.REGISTRATION_ACK,
                    MessageType.DISCOVERY_RESPONSE,
                    MessageType.ERROR,
                ):
                    await self._response_queue.put(data)
                elif msg_type == MessageType.RELAYED:
                    await self._message_queue.put(data)
                else:
                    logger.debug(
                        "[%s] Ignoring unhandled message type: %r", self.agent_id, msg_type
                    )

        except websockets.exceptions.ConnectionClosedOK:
            logger.info("[%s] Server closed the connection.", self.agent_id)
        except websockets.exceptions.ConnectionClosedError as exc:
            logger.warning("[%s] Connection closed with error: %s", self.agent_id, exc)
        except asyncio.CancelledError:
            raise  # let the task system handle cancellation
        except Exception:
            logger.exception("[%s] Unexpected error in listener", self.agent_id)

    async def _await_server_response(
        self,
        timeout: float = config.RESPONSE_TIMEOUT,
    ) -> dict[str, Any]:
        """Block until the server sends a response (ack / discovery / error)."""
        try:
            return await asyncio.wait_for(self._response_queue.get(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise SynapseTimeoutError(
                f"[{self.agent_id}] No server response within {timeout}s"
            ) from exc

    # ── Public API ────────────────────────────────────────────────────────────

    async def register(self, skills: list[str]) -> bool:
        """
        Register this agent with its capabilities.

        Args:
            skills: List of skill identifiers this agent can fulfil.

        Returns:
            ``True`` on success; ``False`` if the server returned an error.

        Raises:
            SynapseConnectionError: if not connected.
            SynapseTimeoutError: if the server does not respond in time.
        """
        self._require_connection()
        await self._ws.send(
            RegisterMessage(agent_id=self.agent_id, skills=skills).to_json()
        )
        response = await self._await_server_response()

        if response.get("status") == "success":
            logger.info("[%s] Registered with skills: %s", self.agent_id, skills)
            return True

        logger.error("[%s] Registration failed: %s", self.agent_id, response)
        return False

    async def discover(
        self,
        skill_needed: str,
    ) -> tuple[str, str] | tuple[None, None]:
        """
        Ask the server to find an agent offering *skill_needed*.

        Returns:
            ``(agent_id, address)`` if a capable agent is found,
            ``(None, None)`` otherwise.

        Raises:
            SynapseConnectionError: if not connected.
            SynapseTimeoutError: if the server does not respond in time.
        """
        self._require_connection()
        await self._ws.send(
            DiscoverMessage(
                agent_id=self.agent_id, skill_needed=skill_needed
            ).to_json()
        )
        response = await self._await_server_response()

        if response.get("status") == "found":
            agent_id: str = response["agent_id"]
            address: str = response["address"]
            logger.info(
                "[%s] Discovered agent_id=%r for skill=%r",
                self.agent_id,
                agent_id,
                skill_needed,
            )
            return agent_id, address

        logger.info(
            "[%s] No agent found for skill=%r", self.agent_id, skill_needed
        )
        return None, None

    async def send_message(self, target_agent_id: str, content: Any) -> None:
        """
        Send *content* to *target_agent_id* via the server relay.

        Args:
            target_agent_id: The ID of the destination agent.
            content:         Any JSON-serialisable payload.

        Raises:
            SynapseConnectionError: if not connected.
        """
        self._require_connection()
        await self._ws.send(
            RelayMessage(
                sender_id=self.agent_id,
                target_id=target_agent_id,
                content=content,
            ).to_json()
        )
        logger.debug("[%s] Sent message to %r", self.agent_id, target_agent_id)

    async def receive_message(
        self,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """
        Wait for and return the next incoming peer message.

        Args:
            timeout: Maximum seconds to wait. ``None`` waits indefinitely.

        Returns:
            The full relayed message dict (keys: ``type``, ``sender_id``, ``content``).

        Raises:
            asyncio.TimeoutError: if *timeout* is set and elapses.
        """
        if timeout is not None:
            return await asyncio.wait_for(self._message_queue.get(), timeout=timeout)
        return await self._message_queue.get()

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _require_connection(self) -> None:
        if self._ws is None:
            raise SynapseConnectionError(
                f"[{self.agent_id}] Not connected — call connect() first"
            )
