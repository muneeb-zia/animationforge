"""forge-* MCP servers (architecture §10).

Each server is a small, independently runnable program (``python -m forge_servers.audio``) that exposes
engine capabilities as MCP tools over stdio. The gateway (``forge_gateway``) is the *host*: it spawns,
supervises and calls them. Keeping engines behind MCP means a crash, a memory leak or a GPL dependency in
one engine cannot take down the API process.
"""
