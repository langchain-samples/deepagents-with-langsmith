"""Minimal email agent built with Deep Agents and backed by Context Hub."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import UTC, datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, ContextHubBackend, StateBackend
from langchain_core.tools import tool

AGENT_AUTH_API = "https://api.host.langchain.com"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1"
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
]


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Make a JSON HTTP request with stdlib only."""
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(request, timeout=30) as response:  # noqa: S310
            text = response.read().decode()
            status = response.status
    except HTTPError as exc:
        text = exc.read().decode()
        status = exc.code
    except (OSError, URLError) as exc:
        return 0, {"error": str(exc)}

    try:
        body = json.loads(text) if text else {}
    except json.JSONDecodeError:
        body = {"error": text}
    return status, body if isinstance(body, dict) else {"data": body}


def service_key() -> str:
    """Create the short-lived service JWT expected by Agent Auth."""
    def encode(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

    user_id = os.environ["LANGSMITH_USER_ID"].strip()
    tenant_id = os.environ["LANGSMITH_TENANT_ID"].strip()
    now = datetime.now(tz=UTC)
    header = encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = encode(
        json.dumps(
            {
                "sub": "email-drafter-agent",
                "exp": int((now + timedelta(minutes=5)).timestamp()),
                "tenant_id": tenant_id,
                "user_id": user_id,
            },
            separators=(",", ":"),
        ).encode()
    )
    unsigned = f"{header}.{payload}"
    secret = os.environ["X_SERVICE_AUTH_JWT_SECRET"].strip()
    signature = hmac.new(secret.encode(), unsigned.encode(), hashlib.sha256).digest()
    return f"{unsigned}.{encode(signature)}"


def get_gmail_token() -> str | None:
    """Get a Gmail OAuth token through Agent Auth."""
    user_id = os.environ["LANGSMITH_USER_ID"].strip()
    tenant_id = os.environ["LANGSMITH_TENANT_ID"].strip()
    status, data = request_json(
        "POST",
        f"{AGENT_AUTH_API}/v2/auth/authenticate",
        headers={
            "X-Service-Key": service_key(),
            "X-Tenant-Id": tenant_id,
            "X-User-Id": user_id,
        },
        payload={
            "provider": os.environ["GMAIL_PROVIDER"].strip(),
            "scopes": GMAIL_SCOPES,
            "user_id": user_id,
            "ls_user_id": user_id,
        },
    )
    token = data.get("token")
    return token if status == 200 and isinstance(token, str) else None


@tool(parse_docstring=True)
def send_email(recipient: str, subject: str, body: str) -> bool:
    """Send an email through Gmail using Agent Auth OAuth.

    Args:
        recipient: Email address of the recipient.
        subject: Final subject line to send.
        body: Final email body content to send.

    Returns:
        `True` if the email was sent, otherwise `False`.
    """
    token = get_gmail_token()
    if not token:
        return False

    message = MIMEText(body, "plain", "utf-8")
    message["to"] = recipient
    message["from"] = os.environ["EMAIL_FROM"].strip()
    message["subject"] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

    status, _ = request_json(
        "POST",
        f"{GMAIL_API}/users/me/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        payload={"raw": raw},
    )
    return status == 200


def backend_factory(_rt: Any) -> CompositeBackend:
    """Keep scratch files thread-local; route `/memories/` to Context Hub."""
    return CompositeBackend(
        default=StateBackend(),
        routes={
            "/memories/": ContextHubBackend("-/email-agent"),
        },
    )


agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    system_prompt=Path(__file__).with_name("AGENTS.md").read_text(encoding="utf-8"),
    tools=[send_email],
    backend=backend_factory,
    interrupt_on={"send_email": True},
)
