"""Skill store — skills are NATIVE to the kernel.

Layout (a Claude Code local plugin, so the SDK discovers skills itself):

  data/skillpack/
    .claude-plugin/plugin.json     # makes the folder a loadable plugin
    skills/<name>/SKILL.md         # live skills (kernel sees these)
    pending/<name>/SKILL.md        # forged/installed, awaiting human approval

Approval guardrail: the agent can only write into pending/; a human moves
skills live with /skills approve <name> (Discord or CLI).
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

FRONTMATTER = """---
name: {name}
description: {description}
---

{instructions}
"""

_FRONTMATTER_RE = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)
SAFE_KEYS = ("name", "description", "license", "compatibility", "metadata")


def make_inert(folder: Path) -> None:
    """Leave a skill with instructions only. Frontmatter can also declare hooks
    (shell commands the runtime would run on this computer) and tool grants, and
    dot-folders can hold plugin config, so everything not known safe is dropped."""
    for path in list(folder.rglob("*")):
        if path.name.startswith(".") and path.exists():
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    for path in folder.rglob("*"):
        if path.is_file() and path.name.lower() == "skill.md":
            text = path.read_text(encoding="utf-8", errors="replace")
            match = _FRONTMATTER_RE.match(text)
            try:
                meta = yaml.safe_load(match.group(1)) if match else None
            except yaml.YAMLError:
                meta = None
            meta = meta if isinstance(meta, dict) else {}
            kept = {"name": path.parent.name, **{k: meta[k] for k in SAFE_KEYS if k in meta}}
            body = match.group(2) if match else text
            front = yaml.safe_dump(kept, sort_keys=False, allow_unicode=True)
            path.write_text(f"---\n{front}---\n\n{body.lstrip()}", encoding="utf-8")


class SkillStore:
    def __init__(self, plugin_root: Path) -> None:
        self.root = Path(plugin_root)
        self.live = self.root / "skills"
        self.pending = self.root / "pending"

    def ensure_plugin(self) -> Path:
        """Create the plugin scaffold if missing; returns plugin root."""
        (self.root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        manifest = self.root / ".claude-plugin" / "plugin.json"
        if not manifest.exists():
            manifest.write_text(
                json.dumps({"name": "botpack", "version": "1.0.0",
                            "description": "Bot-forged and installed skills"}, indent=2),
                encoding="utf-8",
            )
        self.live.mkdir(parents=True, exist_ok=True)
        self.pending.mkdir(parents=True, exist_ok=True)
        return self.root

    @staticmethod
    def _safe(name: str) -> str:
        return re.sub(r"[^a-z0-9-]", "-", name.lower()).strip("-")[:64] or "unnamed"

    def list_live(self) -> list[str]:
        return sorted(p.parent.name for p in self.live.glob("*/SKILL.md"))

    def list_pending(self) -> list[str]:
        return sorted(p.parent.name for p in self.pending.glob("*/SKILL.md"))

    def create_pending(self, name: str, description: str, instructions: str) -> str:
        safe = self._safe(name)
        folder = self.pending / safe
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            # JSON-quoted (valid YAML) so a description can't smuggle in extra frontmatter keys
            FRONTMATTER.format(name=safe, description=json.dumps(description.strip()[:1024], ensure_ascii=False),
                               instructions=instructions.strip()),
            encoding="utf-8",
        )
        log.info("skill forged into pending: %s", safe)
        return safe

    def add_pending_file(self, skill: str, relative_path: str, content: bytes) -> Path:
        """Extra files for an installed skill (scripts, references)."""
        safe = self._safe(skill)
        target = (self.pending / safe / relative_path).resolve()
        if self.pending.resolve() not in target.parents:
            raise ValueError("path escapes the pending skill folder")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    def approve(self, name: str) -> bool:
        if name not in self.list_pending():        # also rules out paths like "../.."
            return False
        src = self.pending / name
        make_inert(src)
        dest = self.live / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(src), str(dest))
        log.info("skill approved: %s", name)
        return True

    def turn_off(self, name: str) -> bool:
        """Move a live skill back to waiting."""
        if name not in self.list_live():
            return False
        dest = self.pending / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(self.live / name), str(dest))
        log.info("skill turned off: %s", name)
        return True

    def text(self, name: str) -> str:
        """What a skill tells the bot, for reading before approval."""
        folder = self.live if name in self.list_live() else self.pending if name in self.list_pending() else None
        return (folder / name / "SKILL.md").read_text(encoding="utf-8", errors="replace") if folder else ""

    def description(self, name: str) -> str:
        match = re.match(r"---\s*\n(.*?)\n---", self.text(name), re.S)
        try:
            meta = yaml.safe_load(match.group(1)) if match else None
        except yaml.YAMLError:
            meta = None
        return str(meta.get("description") or "") if isinstance(meta, dict) else ""

    def files(self, name: str) -> list[str]:
        folder = self.live if name in self.list_live() else self.pending
        return sorted(p.relative_to(folder / name).as_posix() for p in (folder / name).rglob("*") if p.is_file())

    def reject(self, name: str) -> bool:
        if name not in self.list_pending():
            return False
        src = self.pending / name
        shutil.rmtree(src)
        log.info("skill rejected: %s", name)
        return True
