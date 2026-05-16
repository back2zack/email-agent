# email-agent

A personal Gmail summarizer built as a hands-on MCP learning project.
Claude Code reads and summarizes your emails through two tools exposed via a local MCP server.

---

## How MCP works — the mental model

```
You type: "summarize my unread emails"
        │
        ▼
Claude Code (the LLM)
  — receives your message
  — sees it has a tool called get_unread_emails
  — decides to call it
        │
        │  JSON-RPC 2.0 over stdio
        ▼
mcp_server.py  (child process spawned by Claude Code)
  — receives tools/call
  — runs the matching Python function
        │
        ▼
gmail_client.py  →  Gmail API
  — OAuth token loaded from token.json
  — fetches emails, parses MIME tree
  — returns structured data
        │
        ▼
JSON result flows back up to Claude Code
        │
        ▼
Claude writes a natural language response to you
```

**The key insight:** you never call the tools directly. Claude decides when and how to use them based on your natural language. MCP is just the protocol that gives the LLM hands to reach external systems.

---

## What's in the box

| File | What it does |
|---|---|
| `mcp_server.py` | Registers tools with FastMCP, handles the stdio JSON-RPC handshake |
| `gmail_client.py` | Gmail OAuth 2.0 flow, fetches + parses emails |
| `requirements.txt` | Python dependencies |
| `credentials.json` | Your OAuth client ID/secret from Google Cloud Console — **not committed** |
| `token.json` | Your personal access + refresh tokens — **auto-generated, not committed** |

---

## Tools exposed to Claude

### `get_unread_emails(max_results: int = 10)`
Returns a JSON array of unread emails with `id`, `subject`, `sender`, `date`, `snippet`.

### `get_email_by_id(email_id: str)`
Returns the full decoded body of a specific email by its Gmail message ID.

---

## Setup

### 1. Google Cloud credentials
- Create a project in Google Cloud Console
- Enable the Gmail API
- Create an OAuth client ID (Desktop app) → download as `credentials.json`
- Add your Gmail address as a test user in the OAuth consent screen

### 2. Install dependencies
```bash
python -m venv .venv
.venv\Scripts\Activate.ps1      # Windows
pip install -r requirements.txt
```

### 3. First-time Gmail auth (opens browser once)
```bash
python -c "from gmail_client import fetch_unread_emails; import json; print(json.dumps(fetch_unread_emails(3), indent=2))"
```
Approve access in the browser → `token.json` is written → done. All future runs are silent.

### 4. Register the MCP server with Claude Code
```bash
claude mcp add --scope local email-agent -- \
  /path/to/.venv/Scripts/python.exe \
  /path/to/mcp_server.py
```
`--scope local` keeps the server scoped to this project only (stored in `.claude/settings.local.json`, not committed).

---

## What happens at startup

Every time you open Claude Code in this directory:

1. Claude Code reads `.claude/settings.local.json` and spawns `mcp_server.py`
2. Sends `initialize` → server responds with its name and protocol version
3. Sends `tools/list` → server returns the two tool schemas (names, descriptions, input types)
4. Claude now knows the tools exist and will call them when relevant

---

## Usage

This is not just a summarizer — it's a conversational interface to your inbox.
Claude fetches the raw data through the tools and then reasons over it, so you can ask anything.

**Overview**
> "Summarize my unread emails"
> "What came in today that actually needs my attention?"

**Targeted search**
> "Did I get any email about the AI Summit in Munich next year?"
> "Is there anything from my bank in the last few emails?"

**Deep reads**
> "What does the email from Company X say exactly?"
> "Read me the full body of the Xoom transaction"

**Action-oriented**
> "Is there anything I need to reply to urgently?"
> "Any job offers worth applying to?"

The pattern: Claude calls `get_unread_emails` to scan the inbox, then calls `get_email_by_id`
on specific messages when it needs more detail — all driven by how you phrase your question.

Check server status anytime with `/mcp` inside Claude Code.
