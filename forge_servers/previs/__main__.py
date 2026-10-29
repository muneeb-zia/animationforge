"""``python -m forge_servers.previs`` — run the forge-previs MCP server over stdio."""

from forge_servers.previs.server import app

if __name__ == "__main__":
    app.run()
