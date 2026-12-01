import html
import threading

import httpx
from pydantic import BaseModel, ValidationError

from toolbox.dot_env import get_env
from toolbox.exceptions import ToolboxError
from toolbox.utils import warn


MESSENGER_URL = get_env("MESSENGER_URL", "").rstrip("/")
MESSENGER_KEY = get_env("MESSENGER_KEY", "")
TIMEOUT_SECONDS = 10


class MessengerError(ToolboxError):
    """Raised by notify(strict=True) when an alert cannot be sent."""


class Recipient(BaseModel):
    """Slack + Telegram ids for one user or group."""

    slack: str
    telegram: str | int


class MessengerIndex(BaseModel):
    """Per-app lookup of user and group names to their ids."""

    users: dict[str, Recipient]
    groups: dict[str, Recipient]


def _esc(text: str) -> str:
    """Escape & < > for both Slack mrkdwn and Telegram HTML."""
    return html.escape(str(text), quote=False)


def _fail(msg: str, strict: bool) -> None:
    if strict:
        raise MessengerError(msg)
    warn(msg)


def _post(path: str, payload: dict, strict: bool = False) -> None:
    try:
        resp = httpx.post(
            f"{MESSENGER_URL}{path}",
            json=payload,
            headers={"X-API-Key": MESSENGER_KEY},
            timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
    except httpx.HTTPError as e:
        # Non-strict: alert failure must never break the caller.
        _fail(
            f"messenger {path} failed: {type(e).__name__} : {str(e)[:200]}", strict
        )


def _send(slack: dict, telegram: dict, strict: bool = False) -> None:
    _post("/slack/post", slack, strict)
    _post("/telegram/post", telegram, strict)


def notify(
    header: str,
    user: str | list[str],
    group: str,
    title: str,
    lines: list[str],
    index: MessengerIndex | dict,
    footer: str | None = None,
    strict: bool = False,
) -> None:
    """Send an alert to an index group on Slack and Telegram, tagging one or more
    index users. `index` is the app's MessengerIndex (a plain dict is validated
    here). `footer` is added after the code block.

    strict=False (default): runs in a background thread and never raises.
    strict=True: sends in the caller's thread and raises MessengerError on any
    failure (bad index, missing config, unknown user/group, HTTP error)."""
    if not isinstance(index, MessengerIndex):
        try:
            index = MessengerIndex.model_validate(index)
        except ValidationError as e:
            _fail(f"messenger: invalid index; alert skipped\n{e}", strict)
            return

    if not MESSENGER_URL or not MESSENGER_KEY:
        _fail("MESSENGER_URL / MESSENGER_KEY not set; alert skipped", strict)
        return

    users = [user] if isinstance(user, str) else list(user)
    missing = [u for u in users if u not in index.users]
    group_ids = index.groups.get(group)
    if not users or missing or not group_ids:
        _fail(
            f"messenger: unknown user(s) {missing or users} or group '{group}'; "
            "alert skipped",
            strict,
        )
        return

    header = _esc(header)
    body = _esc("\n".join(lines))
    slack_tags = " ".join(f"<@{index.users[u].slack}>" for u in users)
    telegram_tags = " ".join(
        f'<a href="tg://user?id={index.users[u].telegram}">{_esc(u)}</a>'
        for u in users
    )
    slack_text = f"*{header}*\n{slack_tags}\n\n{_esc(title)}\n\n```{body}```"
    telegram_text = (
        f"<b>{header}</b>\n{telegram_tags}\n\n{_esc(title)}\n\n<pre>{body}</pre>"
    )
    if footer:
        slack_text += f"\n\n{_esc(footer)}"
        telegram_text += f"\n\n{_esc(footer)}"

    slack = {"text": slack_text, "channel": group_ids.slack}
    telegram = {
        "text": telegram_text,
        "chat_id": group_ids.telegram,
        "parse_mode": "HTML",
    }
    if strict:
        _send(slack, telegram, strict=True)
        return
    threading.Thread(target=_send, args=(slack, telegram), daemon=True).start()
