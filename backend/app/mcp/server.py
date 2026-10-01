from mcp.server.mcpserver import MCPServer

mcp_server = MCPServer("MerchantOp")

# Tools will be imported here to register them
from app.mcp import tools  # noqa: F401
