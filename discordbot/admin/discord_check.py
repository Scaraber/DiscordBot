"""Asks Discord whether a bot token works, and what is still missing before the bot can chat."""
from __future__ import annotations

import logging

import aiohttp

log = logging.getLogger(__name__)

URL = "https://discord.com/api/v10/applications/@me"
PORTAL = "https://discord.com/developers/applications"
TIMEOUT = aiohttp.ClientTimeout(total=10)
# The two switches channels/discord/bot.py needs. Each has a second flag for bots in 100 or more servers.
INTENTS = {"Server Members Intent": 1 << 14 | 1 << 15, "Message Content Intent": 1 << 18 | 1 << 19}
# See channels, send messages (also in threads), read history, react, create threads, embed links, attach files, polls.
PERMISSIONS = 563259191184448

REFUSED = ("Discord doesn't accept this token, so it was not saved. In the developer portal, open your app, "
           "then Bot, then Reset Token, and copy the new one. The client secret and public key don't work here.")


async def check(token: str) -> dict:
    """state: "works", "refused" or "unknown" (Discord gave no clear answer)."""
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT, trust_env=True) as http, \
                http.get(URL, headers={"Authorization": f"Bot {token}"}, allow_redirects=False) as response:
            if response.status == 401:
                return {"state": "refused", "portal": PORTAL}
            response.raise_for_status()
            app = await response.json()
            app_id, flags = int(app["id"]), int(app.get("flags") or 0)
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        log.warning("could not check the Discord token: %s", type(exc).__name__)
        return {"state": "unknown"}
    return {
        "state": "works",
        "name": str((app.get("bot") or {}).get("username") or app.get("name") or "your bot"),
        "servers": app.get("approximate_guild_count"),
        "missing": [name for name, either in INTENTS.items() if not flags & either],
        "settings": f"{PORTAL}/{app_id}/bot",
        "invite": f"https://discord.com/oauth2/authorize?client_id={app_id}"
                  f"&scope=bot+applications.commands&permissions={PERMISSIONS}",
    }
