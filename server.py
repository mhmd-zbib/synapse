"""
Synapse Central Server — entry point.

Usage:
    python server.py

Environment variables (see synapse/config.py):
    SYNAPSE_HOST  — bind address  (default: localhost)
    SYNAPSE_PORT  — bind port     (default: 8765)
"""

import asyncio
import logging

from synapse import config
from synapse.server import SynapseServer


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


if __name__ == "__main__":
    _configure_logging()
    server = SynapseServer(host=config.SERVER_HOST, port=config.SERVER_PORT)
    asyncio.run(server.start())
