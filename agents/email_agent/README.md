# email-agent

Minimal Deep Agent that drafts and sends emails.

## What this demonstrates

- Single-file `create_deep_agent(...)` setup
- `CompositeBackend` keeps scratch files thread-local and routes `/memories/` to Context Hub
- `interrupt_on={"send_email": True}` requires approval before the Gmail send tool runs
- One tool: `send_email(recipient, subject, body) -> bool`

## Flow

1. The agent calls `send_email` when the user asks to send.
2. The tool calls Agent Auth for `LANGSMITH_USER_ID`.
3. If Agent Auth returns a Gmail token, the tool calls Gmail `users/me/messages/send`.
4. The tool returns `True` only when Gmail confirms the send with HTTP 200.

## Config

Copy `agents/email_agent/.env.example` to `agents/email_agent/.env` and fill in the placeholders.

Required environment variables:

- `ANTHROPIC_API_KEY`: model API key.
- `LANGSMITH_API_KEY`: LangSmith key used by Context Hub.
- `EMAIL_FROM`: Gmail account or send-as alias accepted by Gmail.
- `GMAIL_PROVIDER`: LangSmith Agent Auth Google OAuth provider ID.
- `LANGSMITH_TENANT_ID`: tenant ID used in the Agent Auth service JWT.
- `LANGSMITH_USER_ID`: LangSmith user ID that owns the Gmail OAuth grant.
- `X_SERVICE_AUTH_JWT_SECRET`: service-auth JWT signing secret.

## LangSmith OAuth Provider

Before sending email, configure a Google OAuth provider in LangSmith Agent Auth.

This example expects:

- Provider ID: the value of `GMAIL_PROVIDER`
- Scope: `https://www.googleapis.com/auth/gmail.send`

The `LANGSMITH_USER_ID` in `.env` must complete the Gmail authorization flow for that provider.
If Agent Auth cannot return a Gmail token for that user, `send_email` returns `False`.

## Run locally

From the repo root:

```bash
cp agents/email_agent/.env.example agents/email_agent/.env
uv sync
uv run langgraph dev --config agents/email_agent/langgraph.json
```

Then open the Studio URL printed by `langgraph dev`.
