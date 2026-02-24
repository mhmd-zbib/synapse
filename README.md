# Synapse: The Agentic Mesh

> A lightweight, protocol-first framework for building networks of collaborating AI agents.

Synapse lets AI agents **find each other, delegate work, and exchange results** — without any agent needing to know in advance who else is out there. You describe what you need (a skill), and the mesh finds who can do it.

---

## Why Synapse exists

Modern AI systems are increasingly multi-agent: one agent plans, another searches the web, another writes code, another reviews it. But there's no standard way for these agents to _discover_ and _talk to_ each other at runtime.

Today the typical solution is hardwired: Agent A is coded to call Agent B at a fixed URL. This breaks the moment you want to:

- swap in a better agent without changing the caller
- scale to dozens of agents with overlapping capabilities
- compose agents from different teams or vendors
- route tasks to the best available agent, not just the first one you knew about

**Synapse solves the discovery and communication layer** so agent authors can focus on what their agent _does_, not how it finds collaborators.

The long-term vision is a fully decentralised, self-organising mesh — think of it as a peer-to-peer network where agents are first-class citizens. The MVP validates the core interaction pattern before building that infrastructure.

---

## Core concepts

```
┌─────────────────────────────────────────────────────────┐
│                      Synapse Mesh                       │
│                                                         │
│   ┌─────────┐   discover("text_reverser")   ┌────────┐  │
│   │ Agent A │ ──────────────────────────▶  │ Server │  │
│   │(Manager)│ ◀──────────── "AgentB" ────── │Registry│  │
│   └────┬────┘                               └────────┘  │
│        │  relay task {"text_to_reverse": "hello"}        │
│        ▼                                                │
│   ┌─────────┐                                           │
│   │ Agent B │  skill: text_reverser                     │
│   │ (Worker)│  result: {"reversed_text": "olleh"}       │
│   └─────────┘                                           │
└─────────────────────────────────────────────────────────┘
```

| Concept | Description |
|---|---|
| **Skill** | A string label an agent advertises (e.g. `text_reverser`, `web_search`, `code_review`) |
| **Registry** | The server's live index of `agent_id → skills` for all connected agents |
| **Discovery** | Asking the mesh "who can do X?" and getting back a peer's address |
| **Relay** | The server forwarding a message from one agent to another during MVP; direct P2P in future |
| **ARI** | Agent Runtime Interface — the client library every agent imports to join the mesh |

---

## Architecture

### Components

```
synapse/
├── config.py       Configuration from environment variables
├── protocol.py     SNP message types (typed dataclasses + JSON serialisation)
├── registry.py     Thread-safe in-memory AgentRegistry
├── server.py       SynapseServer — WebSocket hub
└── ari.py          AgentARI — client library for agents
```

### Message protocol (SNP v0)

All messages are JSON objects with a `type` field. The current message types are:

| Direction | Type | Purpose |
|---|---|---|
| Agent → Server | `register` | Announce agent ID and skills |
| Server → Agent | `registration_ack` | Confirm registration |
| Agent → Server | `discover` | Find an agent with a given skill |
| Server → Agent | `discovery_response` | Return matched agent ID and address |
| Agent → Server | `relay` | Ask server to forward a message to a peer |
| Server → Agent | `relayed` | A forwarded peer message |
| Either | `error` | Structured error with `code` and `message` |

### How a task flows

```
Agent A                  Server                   Agent B
   │                       │                         │
   │── register([]) ──────▶│                         │
   │◀─ registration_ack ───│                         │
   │                       │◀── register(["skill"]) ─│
   │                       │─── registration_ack ───▶│
   │                       │                         │
   │── discover("skill") ──▶│                         │
   │◀─ discovery_response ─│                         │
   │                       │                         │
   │── relay(target=B, ...) ▶│                         │
   │                       │──── relayed(from=A) ───▶│
   │                       │                         │
   │                       │◀─── relay(target=A) ────│
   │◀──── relayed(from=B) ─│                         │
   │                       │                         │
```

---

## MVP scope

This release proves the three foundational capabilities of Synapse:

1. **Agent Discovery** — find a peer by skill at runtime, not by hardcoded address
2. **Task Delegation** — send a structured task payload to that peer
3. **Result Communication** — receive the result back asynchronously

Everything beyond this (persistence, decentralisation, semantic routing, authentication) is deliberately deferred.

---

## Getting started

### Requirements

- Python 3.11+
- `websockets` 12–14

### Install

```bash
git clone https://github.com/your-org/synapse.git
cd synapse
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### Run the demo

Open three terminals (all from the project root with the venv active):

**Terminal 1 — Start the server**
```bash
python server.py
```
```
2024-01-01 00:00:00  INFO  synapse.server: Synapse server is ready. Waiting for agents...
```

**Terminal 2 — Start the worker agent**
```bash
python agents/agent_b.py
```
```
2024-01-01 00:00:01  INFO  AgentB: Ready. Waiting for tasks...
```

**Terminal 3 — Run the manager agent**
```bash
python agents/agent_a.py
```
```
2024-01-01 00:00:02  INFO  AgentA: Sending task to 'AgentB': {'text_to_reverse': 'hello world'}
2024-01-01 00:00:02  INFO  AgentA: Task complete. "hello world" → "dlrow olleh"
```

### Configuration

All defaults can be overridden with environment variables:

| Variable | Default | Description |
|---|---|---|
| `SYNAPSE_HOST` | `localhost` | Server bind address |
| `SYNAPSE_PORT` | `8765` | Server bind port |
| `SYNAPSE_SERVER_URI` | `ws://localhost:8765` | URI used by agents to connect |
| `SYNAPSE_CONNECT_TIMEOUT` | `10` | Seconds before a connect attempt times out |
| `SYNAPSE_RESPONSE_TIMEOUT` | `30` | Seconds to wait for a server response |
| `SYNAPSE_MAX_RECONNECT_ATTEMPTS` | `5` | Reconnect retries before giving up |
| `SYNAPSE_RECONNECT_BASE_DELAY` | `1.0` | Base seconds for exponential back-off |

---

## Writing your own agent

Import `AgentARI` and use it as an async context manager:

```python
from synapse.ari import AgentARI

async def run():
    async with AgentARI("MyAgent") as ari:
        # Register with your capabilities
        await ari.register(["my_skill"])

        # Discover a peer
        peer_id, _ = await ari.discover("some_other_skill")

        # Send a task
        await ari.send_message(peer_id, {"input": "data"})

        # Wait for the result
        response = await ari.receive_message(timeout=15.0)
        print(response["content"])
```

The ARI handles connection retries, message routing, and clean shutdown automatically.

---

## Roadmap

The MVP establishes the protocol and interaction model. Future milestones:

- **v0.2 — Persistence**: Agent registrations survive server restarts (Redis or SQLite backend)
- **v0.3 — Multi-skill routing**: Smarter discovery — rank agents by load, latency, or reputation
- **v0.4 — Direct P2P**: Agents communicate directly after initial introduction; server steps aside
- **v0.5 — Semantic routing**: Match tasks to agents by meaning, not just exact skill labels (embeddings)
- **v1.0 — Decentralised mesh**: No central server; DHT-based discovery, gossip-protocol propagation
- **Long term**: Security model (agent identity, capability attestation, encrypted channels)

---

## Contributing

Contributions are welcome. Please open an issue before starting significant work so we can discuss the approach.

1. Fork the repository
2. Create a feature branch (`git checkout -b feat/my-feature`)
3. Make your changes with tests
4. Open a pull request

---

## License

MIT
