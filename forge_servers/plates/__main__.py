"""``python -m forge_servers.plates`` — run the forge-plates MCP server over stdio."""

from forge_servers.plates.server import app

if __name__ == "__main__":
    app.run()
