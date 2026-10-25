"""``python -m forge_servers.comfy`` — run the forge-comfy MCP server over stdio."""

from forge_servers.comfy.server import app

if __name__ == "__main__":
    app.run()
