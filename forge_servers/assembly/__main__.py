"""``python -m forge_servers.assembly`` — run the forge-assembly MCP server over stdio."""

from forge_servers.assembly.server import app

if __name__ == "__main__":
    app.run()
