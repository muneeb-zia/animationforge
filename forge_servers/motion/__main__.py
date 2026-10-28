"""``python -m forge_servers.motion`` — run the forge-motion MCP server over stdio."""

from forge_servers.motion.server import app

if __name__ == "__main__":
    app.run()
