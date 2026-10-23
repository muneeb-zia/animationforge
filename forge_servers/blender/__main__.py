"""``python -m forge_servers.blender`` — run the forge-blender MCP server over stdio."""

from forge_servers.blender.server import app

if __name__ == "__main__":
    app.run()
