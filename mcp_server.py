"""
MCP server — exposes Gmail tools to Claude Code via stdio transport.

Transport choice — stdio:
  Claude Code spawns this script as a subprocess. All communication
  happens through stdin/stdout as newline-delimited JSON-RPC 2.0 messages.
  stderr is safe to use for logging (Claude Code does not read it).

FastMCP wiring:
  @mcp.tool() introspects the function signature at import time:
    - Parameter names + type hints → JSON Schema "properties"
    - Default values → "required" list (params with defaults are optional)
    - Docstring → tool "description" (Claude reads this to decide when to call the tool)
  mcp.run(transport="stdio") starts the event loop and blocks forever,
  reading from sys.stdin and writing to sys.stdout.

What Claude Code "sees" for get_unread_emails after tools/list:
  {
    "name": "get_unread_emails",
    "description": "Fetch unread emails from Gmail...",
    "inputSchema": {
      "type": "object",
      "properties": {
        "max_results": {"type": "integer", "default": 10}
      },
      "required": []          ← empty because max_results has a default
    }
  }
"""

import sys
import json
import logging
from mcp.server.fastmcp import FastMCP
from gmail_client import fetch_unread_emails, fetch_email_by_id

# Log to stderr only — stdout is reserved for the JSON-RPC wire protocol.
# If anything accidentally prints to stdout it corrupts the message framing.
logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s [MCP] %(message)s")
log = logging.getLogger(__name__)

# FastMCP instance — "email-agent" becomes the server name in the initialize handshake.
# Claude Code displays this name in /mcp status output.
mcp = FastMCP("email-agent")


@mcp.tool()
def get_unread_emails(max_results: int = 10) -> str:
    """
    Fetch unread emails from Gmail and return a structured summary.

    Returns a JSON array where each element has:
      id       — opaque Gmail message ID, pass to get_email_by_id for the full body
      subject  — email subject line
      sender   — From header (name + address)
      date     — Date header as sent by the server
      snippet  — Gmail's auto-generated 200-char preview

    Use this tool first to get an overview, then get_email_by_id for details.
    """
    log.info("get_unread_emails called with max_results=%d", max_results)
    try:
        emails = fetch_unread_emails(max_results)
        log.info("Returning %d emails", len(emails))
        # Return as JSON string — MCP tool results are always strings or content blocks.
        # Claude will parse and reason over the JSON naturally.
        return json.dumps(emails, indent=2, ensure_ascii=False)
    except Exception as e:
        log.error("get_unread_emails failed: %s", e)
        # Raise so MCP surfaces an error result to Claude, not a silent empty response
        raise


@mcp.tool()
def get_email_by_id(email_id: str) -> str:
    """
    Fetch the full content of a specific email by its Gmail message ID.

    Returns a JSON object with:
      id       — the message ID you passed in
      subject  — subject line
      sender   — From header
      date     — Date header
      body     — decoded plain-text body (or HTML excerpt if no plain-text part)

    Prefer get_unread_emails first to get IDs, then call this for emails
    that need deeper reading (e.g., to summarize, extract action items, etc.).
    """
    log.info("get_email_by_id called with id=%s", email_id)
    try:
        email_data = fetch_email_by_id(email_id)
        return json.dumps(email_data, indent=2, ensure_ascii=False)
    except Exception as e:
        log.error("get_email_by_id failed: %s", e)
        raise


if __name__ == "__main__":
    log.info("Starting email-agent MCP server on stdio")
    # transport="stdio" tells FastMCP to use sys.stdin/sys.stdout for JSON-RPC.
    # This call blocks — it runs an asyncio event loop that processes messages
    # one at a time as they arrive from Claude Code.
    mcp.run(transport="stdio")
