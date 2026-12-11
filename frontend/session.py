"""Browser-cookie and account session helpers.

The CookieController JS bridge isn't ready on the first render (it raises until
the browser hydrates it), so every cookie op is wrapped here. Centralizing the
guards means no caller can forget one — an unguarded write has broken login before.
"""

from collections.abc import MutableMapping
from typing import Any

_BROWSER_STATE = {"landing_story_seen", "_restore_tries", "_ignore_auth_cookie"}
_CREDENTIALS = {"token", "refresh_token"}


def _clear_account_state(
    state: MutableMapping[str, Any], *, keep_credentials: bool = False
) -> None:
    # Preserve only known browser-level state so new workspace state is cleared by default.
    keep = _BROWSER_STATE | _CREDENTIALS if keep_credentials else _BROWSER_STATE
    for key in list(state):
        if key not in keep:
            del state[key]


def start_session(state: MutableMapping[str, Any], token: str, refresh_token: str | None) -> None:
    """Start a clean workspace after sign-in while the account profile loads."""
    _clear_account_state(state)
    state.pop("_ignore_auth_cookie", None)
    state["token"] = token
    state["refresh_token"] = refresh_token


def bind_account(state: MutableMapping[str, Any], user: dict[str, Any]) -> None:
    """Attach a verified profile and discard workspace data if the identity changed."""
    previous = state.get("user") or {}
    if (previous.get("id") or previous.get("email")) != (user.get("id") or user.get("email")):
        _clear_account_state(state, keep_credentials=True)
        if previous:
            state.pop("refresh_token", None)
    state["user"] = user


def end_session(state: MutableMapping[str, Any]) -> None:
    """Clear account data and stop restoring the old cookie during bridge hydration."""
    _clear_account_state(state)
    state["_ignore_auth_cookie"] = True
    state["_remove_auth_cookie"] = True


def cookie_get(manager, key: str):
    """Read a cookie value; None if the bridge isn't ready yet."""
    try:
        return manager.get(key)
    except Exception:
        return None


def cookie_set(manager, key: str, value: str, max_age: int = 3600) -> None:
    """Best-effort cookie write; a no-op if the bridge isn't ready."""
    try:
        manager.set(key, value, max_age=max_age)
    except Exception:
        pass


def cookie_remove(manager, key: str) -> None:
    """Best-effort cookie delete; a no-op if the bridge isn't ready."""
    try:
        manager.remove(key)
    except Exception:
        pass
