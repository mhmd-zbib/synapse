"""
Synapse Network Protocol (SNP) — typed message definitions.

All messages are serialised as JSON objects with a mandatory ``type`` field.
Each concrete message class is a dataclass; call ``.to_json()`` to serialise
and ``parse_message()`` to turn raw bytes / str into a validated dict.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


# ── Message type registry ─────────────────────────────────────────────────────


class MessageType(str, Enum):
    """All recognised message types in SNP v0 (MVP)."""

    # Agent lifecycle
    REGISTER = "register"
    REGISTRATION_ACK = "registration_ack"

    # Discovery
    DISCOVER = "discover"
    DISCOVERY_RESPONSE = "discovery_response"

    # Message relay
    RELAY = "relay"
    RELAYED = "relayed"

    # Control / errors
    ERROR = "error"


# ── Message dataclasses ───────────────────────────────────────────────────────


def _serialise(obj: Any) -> str:
    """Serialise a dataclass to a compact JSON string, dropping None values."""
    return json.dumps(
        {k: v for k, v in asdict(obj).items() if v is not None},
        separators=(",", ":"),
    )


@dataclass(frozen=True)
class RegisterMessage:
    """Sent by an agent to announce itself and its capabilities."""

    agent_id: str
    skills: list[str]
    type: str = field(default=MessageType.REGISTER.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class RegistrationAckMessage:
    """Server acknowledgement for a REGISTER message."""

    status: str  # "success" | "error"
    message: str = ""
    type: str = field(default=MessageType.REGISTRATION_ACK.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class DiscoverMessage:
    """Sent by an agent to find a peer that offers a given skill."""

    agent_id: str
    skill_needed: str
    type: str = field(default=MessageType.DISCOVER.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class DiscoveryResponseMessage:
    """Server response to a DISCOVER message."""

    status: str  # "found" | "not_found"
    agent_id: str | None = None
    address: str | None = None  # MVP: agent_id used as relay address
    type: str = field(default=MessageType.DISCOVERY_RESPONSE.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class RelayMessage:
    """Sent by an agent to ask the server to forward content to a peer."""

    sender_id: str
    target_id: str
    content: Any
    type: str = field(default=MessageType.RELAY.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class RelayedMessage:
    """Forwarded peer message delivered by the server to the target agent."""

    sender_id: str
    content: Any
    type: str = field(default=MessageType.RELAYED.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


@dataclass(frozen=True)
class ErrorMessage:
    """Generic error envelope sent by either the server or an agent."""

    code: str
    message: str
    type: str = field(default=MessageType.ERROR.value, init=False)

    def to_json(self) -> str:
        return _serialise(self)


# ── Parser ────────────────────────────────────────────────────────────────────


class ProtocolError(ValueError):
    """Raised when an incoming message cannot be parsed or validated."""


def parse_message(raw: str | bytes) -> dict[str, Any]:
    """
    Decode and minimally validate a raw wire message.

    Returns a plain dict; callers inspect ``data["type"]`` to dispatch.

    Raises:
        ProtocolError: if the payload is not valid JSON or lacks a ``type`` field.
    """
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"Invalid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ProtocolError("Message payload must be a JSON object")

    if "type" not in data:
        raise ProtocolError("Message is missing the required 'type' field")

    return data  # type: ignore[return-value]
