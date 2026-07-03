"""Skill Forge + web tools the agent calls itself (ARCHITECTURE.md §6).

The search-first rule is baked into the tool descriptions: find existing
skills on the registries (skills.sh, SkillsMP, agentskills.io,
github.com/anthropics/skills) and install them; only write from scratch
when nothing exists. New skills always land in pending/ until a human runs
/skills approve.
"""
from __future__ import annotations

import logging

import aiohttp

from ..websearch import search as web_search_impl
from .store import SkillStore

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com/repos/{repo}/contents/{path}"
MAX_FILE_BYTES = 200_000
MAX_FILES = 20


def _text(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}]}


def build_web_tools() -> list:
    from claude_agent_sdk import tool

    @tool(
        "web_search",
        "Search the web for current info (news, weather, facts, prices). Returns "
        "titles + snippets that usually already contain the answer — read them and "
        "reply in ONE step. There is no page-fetch tool; do not try to open URLs.",
        {"query": str},
    )
    async def web_search(args: dict) -> dict:
        query = str(args.get("query", "")).strip()
        if not query:
            return _text("Empty query.")
        log.info("web_search: %r", query[:80])
        return _text(await web_search_impl(query))

    return [web_search]


def build_skill_tools(store: SkillStore) -> list:
    from claude_agent_sdk import tool

    @tool(
        "skill_status",
        "List installed (live) skills and pending ones awaiting human approval.",
        {},
    )
    async def skill_status(args: dict) -> dict:
        return _text(
            f"live: {', '.join(store.list_live()) or '(none)'}\n"
            f"pending approval: {', '.join(store.list_pending()) or '(none)'}"
        )

    @tool(
        "skill_find",
        "STEP 1 when asked for a new capability: search for an EXISTING skill "
        "before building anything. Searches the skill registries (skills.sh, "
        "skillsmp.com, agentskills.io, github.com/anthropics/skills). Returns "
        "candidates with GitHub locations you can pass to skill_install_github.",
        {"query": str},
    )
    async def skill_find(args: dict) -> dict:
        query = str(args.get("query", "")).strip()
        results = await web_search_impl(
            f"SKILL.md agent skill {query} "
            "site:skills.sh OR site:skillsmp.com OR site:github.com"
        )
        return _text(
            "Skill search results (prefer installing one of these over writing "
            "your own; use skill_install_github with the repo + folder path):\n" + results
        )

    @tool(
        "skill_install_github",
        "STEP 2: install an existing skill from a GitHub repo into pending/. "
        "repo like 'anthropics/skills', path = folder containing SKILL.md "
        "(e.g. 'skills/pdf'). Copies the whole folder. A human must then run "
        "/skills approve <name>.",
        {"repo": str, "path": str, "name": str},
    )
    async def skill_install_github(args: dict) -> dict:
        repo = str(args.get("repo", "")).strip().strip("/")
        path = str(args.get("path", "")).strip().strip("/")
        name = str(args.get("name", "")).strip() or path.rsplit("/", 1)[-1]
        try:
            files = await _fetch_github_folder(repo, path)
        except Exception as exc:  # noqa: BLE001
            return _text(f"Install failed: {exc}. Check repo/path (repo='owner/name').")
        if not any(f[0].lower() == "skill.md" for f in files):
            return _text(f"No SKILL.md found in {repo}/{path} — that folder isn't a skill.")
        safe = store._safe(name)
        for rel, content in files:
            store.add_pending_file(safe, rel, content)
        log.info("skill installed from github into pending: %s (%s/%s)", safe, repo, path)
        return _text(
            f"Installed '{safe}' from {repo}/{path} into pending ({len(files)} files). "
            "Tell the user to run /skills approve " + safe + " to activate it."
        )

    @tool(
        "skill_create",
        "LAST RESORT (only after skill_find found nothing usable): write a new "
        "skill yourself. Provide a clear description (when to use it, <1024 chars) "
        "and complete markdown instructions. Lands in pending/ for human approval.",
        {"name": str, "description": str, "instructions": str},
    )
    async def skill_create(args: dict) -> dict:
        safe = store.create_pending(
            str(args.get("name", "")), str(args.get("description", "")),
            str(args.get("instructions", "")),
        )
        return _text(
            f"Skill '{safe}' written to pending. Tell the user to run "
            f"/skills approve {safe} to activate it (applies to new sessions)."
        )

    return [skill_status, skill_find, skill_install_github, skill_create]


async def _fetch_github_folder(repo: str, path: str) -> list[tuple[str, bytes]]:
    """Download a folder's files via the GitHub contents API (anonymous)."""
    out: list[tuple[str, bytes]] = []
    async with aiohttp.ClientSession(headers={"User-Agent": "discord-ai-bot"}) as http:

        async def walk(sub: str, prefix: str) -> None:
            if len(out) >= MAX_FILES:
                return
            url = GITHUB_API.format(repo=repo, path=sub)
            async with http.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"GitHub API HTTP {resp.status} for {sub}")
                items = await resp.json()
            if isinstance(items, dict):
                items = [items]
            for item in items:
                if len(out) >= MAX_FILES:
                    return
                rel = f"{prefix}{item['name']}"
                if item["type"] == "dir":
                    await walk(item["path"], f"{rel}/")
                elif item["type"] == "file" and item.get("download_url"):
                    if int(item.get("size", 0)) > MAX_FILE_BYTES:
                        continue
                    async with http.get(item["download_url"]) as f:
                        out.append((rel, await f.read()))

        await walk(path, "")
    return out
