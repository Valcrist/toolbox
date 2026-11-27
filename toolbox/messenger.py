import html
import threading

import httpx
from pydantic import BaseModel, ValidationError

from toolbox.dot_env import get_env
from toolbox.utils import warn


MESSENGER_URL = get_env("MESSENGER_URL", "").rstrip("/")
MESSENGER_KEY = get_env("MESSENGER_KEY", "")
TIMEOUT_SECONDS = 10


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


def _post(path: str, payload: dict) -> None:
    try:
        resp = httpx.post(
            f"{MESSENGER_URL}{path}",
            json=payload,
            headers={"X-API-Key": MESSENGER_KEY},
            timeout=TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
    except httpx.HTTPError as e:
        # Alert failure must never break the caller.
        warn(f"messenger {path} failed: {type(e).__name__} : {str(e)[:200]}")


def _send(slack: dict, telegram: dict) -> None:
    _post("/slack/post", slack)
    _post("/telegram/post", telegram)


def notify(
    header: str,
    user: str,
    group: str,
    title: str,
    lines: list[str],
    index: MessengerIndex | dict,
) -> None:
    """Send an alert to an index group on Slack and Telegram, tagging an index
    user. `index` is the app's MessengerIndex (a plain dict is validated here).
    Runs in a background thread; never raises."""
    if not isinstance(index, MessengerIndex):
        try:
            index = MessengerIndex.model_validate(index)
        except ValidationError as e:
            warn(f"messenger: invalid index; alert skipped\n{e}")
            return

    if not MESSENGER_URL or not MESSENGER_KEY:
        warn("MESSENGER_URL / MESSENGER_KEY not set; alert skipped")
        return

    user_ids = index.users.get(user)
    group_ids = index.groups.get(group)
    if not user_ids or not group_ids:
        warn(f"messenger: unknown user '{user}' or group '{group}'; alert skipped")
        return

    header = _esc(header)
    body = _esc("\n".join(lines))
    slack_text = (
        f"*{header}*\n<@{user_ids.slack}>\n\n{_esc(title)}\n\n```{body}```"
    )
    telegram_text = (
        f"<b>{header}</b>\n"
        f'<a href="tg://user?id={user_ids.telegram}">{_esc(user)}</a>\n\n'
        f"{_esc(title)}\n\n"
        f"<pre>{body}</pre>"
    )

    slack = {"text": slack_text, "channel": group_ids.slack}
    telegram = {
        "text": telegram_text,
        "chat_id": group_ids.telegram,
        "parse_mode": "HTML",
    }
    threading.Thread(target=_send, args=(slack, telegram), daemon=True).start()
