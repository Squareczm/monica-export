# Monica.im Conversation Exporter

Export your full conversation history from [Monica.im](https://monica.im) to Markdown and Word formats.

Monica.im does not provide an official data export. This tool reverse-engineers the private API to extract all your conversations.

## How It Works

1. **Playwright** launches a headless browser to log in and extract session cookies
2. **Cursor-based pagination** fetches the conversation list via Connect RPC protocol
3. **Cookie-authenticated requests** pull messages for each conversation
4. Messages are saved as JSON (one file per conversation) for resume support
5. All conversations are assembled into a single Markdown file
6. Optionally converted to a formatted Word document

## Setup

```bash
pip install playwright requests python-docx
playwright install chromium
```

## Usage

```bash
# Set your credentials
export MONICA_EMAIL="your@email.com"
export MONICA_PASSWORD="your_password"

# Run the export
python export.py

# (Optional) Convert to Word
python md_to_docx.py
```

## Output

```
data/
├── sessions.json          # Cached conversation list
└── messages/              # Per-conversation message JSON
monica_conversations_export.md    # Full export (Markdown)
monica_conversations_export.docx  # Full export (Word, optional)
```

## Resume Support

The exporter caches data at every step:
- `sessions.json` — skip re-fetching the conversation list
- `messages/{conv_id}.json` — skip re-downloading individual conversations

To do a full re-export, delete the `data/` directory.

## Technical Notes

### API Endpoints

| Endpoint | Purpose | Auth |
|----------|---------|------|
| `POST /agent_v1/session.v1.SessionService/ListSessions` | List conversations | Cookie + `connect-protocol-version: 1` |
| `POST /api/custom_bot/get_chat_item_list_v2` | Get messages | Cookie + `x-client-*` headers |

### Key Pitfalls (so you don't have to rediscover them)

- **Offset pagination loops forever.** The API wraps around instead of returning empty results. Use cursor-based pagination.
- **JWT token alone gets 403 on the message API.** Browser cookies (especially `session_id` and `oauth_session`) are required.
- **Message data is at `data.chat_item_list.item_list`**, not `data.chat_items`. The old path returns empty.
- **Required headers**: `x-client-id` (random UUID), `x-client-type: web`, `x-product-name: Monica`.

### Message Structure

```json
{
  "item_type": "reply",
  "seq": 5,
  "data": {
    "content": "The actual message text",
    "use_model": "gpt-5.4-pro",
    "type": "error"
  },
  "created_at": "2026-05-07T02:45:44Z"
}
```

- `item_type: "reply"` → AI response
- No `question_id` in `data` → User message
- `data.type: "error"` → Failed generation (Monica-side, not export-side)

## License

MIT
