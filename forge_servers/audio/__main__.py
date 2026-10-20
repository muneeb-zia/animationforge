"""``python -m forge_servers.audio`` — run the forge-audio MCP server over stdio."""

from forge_servers.audio.server import app

if __name__ == "__main__":
    app.run()
