"""Convenience script to start the SAR MCP server on port 8001."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from app.services.mcp_server import mcp

if __name__ == "__main__":
    print("Starting SAR MCP server on http://localhost:8001/mcp")
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8001)
