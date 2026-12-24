"""Persona store: data/personas/<name>/PERSONA.md — YAML frontmatter + prompt body.

Same file pattern as skills. Edits are versioned by file copy (PERSONA.md.v1, ...)
so a bad self-edit is revertible.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)

FALLBACK = """You are a helpful, concise assistant chatting on Discord.
Be friendly, match the tone of the conversation, and keep replies tight."""


@dataclass
class Persona:
    name: str
    description: str
    prompt: str
    path: Path | None = None


class PersonaStore:
    def __init__(self, personas_dir: Path) -> None:
        self.dir = Path(personas_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ reads
    def list_names(self) -> list[str]:
        return sorted(p.parent.name for p in self.dir.glob("*/PERSONA.md"))

    def get(self, name: str) -> Persona:
        path = self.dir / name / "PERSONA.md"
        if not path.exists():
            log.warning("persona %r not found, using fallback", name)
            return Persona(name="fallback", description="built-in fallback", prompt=FALLBACK)
        return self._parse(name, path)

    def _parse(self, name: str, path: Path) -> Persona:
        text = path.read_text(encoding="utf-8")
        match = _FRONTMATTER.match(text)
        if match:
            meta = yaml.safe_load(match.group(1)) or {}
            body = match.group(2).strip()
        else:
            meta, body = {}, text.strip()
        return Persona(
            name=meta.get("name", name),
            description=meta.get("description", ""),
            prompt=body or FALLBACK,
            path=path,
        )

    def versions(self, name: str) -> list[tuple[int, Persona]]:
        """Earlier versions, newest first."""
        found = []
        for path in (self.dir / name).glob("PERSONA.md.v*"):
            number = path.name.rsplit(".v", 1)[1]
            if number.isdigit():
                found.append((int(number), self._parse(name, path)))
        return sorted(found, key=lambda item: -item[0])

    # ----------------------------------------------------------------- writes
    def remove(self, name: str) -> bool:
        """Take it off the list. The text stays in the folder as an old version."""
        if name not in self.list_names():
            return False
        folder = self.dir / name
        (folder / "PERSONA.md").rename(folder / f"PERSONA.md.v{self._next_version(folder)}")
        log.info("persona removed: %s", name)
        return True

    @staticmethod
    def clean_name(name: str) -> str:
        return re.sub(r"[^a-z0-9_-]", "-", name.lower()).strip("-") or "unnamed"

    @staticmethod
    def _next_version(folder: Path) -> int:
        numbers = [p.name.rsplit(".v", 1)[1] for p in folder.glob("PERSONA.md.v*")]
        return max((int(n) for n in numbers if n.isdigit()), default=0) + 1

    def save(self, name: str, description: str, prompt: str) -> Persona:
        """Create or update; previous version is kept as PERSONA.md.vN."""
        safe = self.clean_name(name)
        folder = self.dir / safe
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "PERSONA.md"
        if path.exists():
            path.rename(folder / f"PERSONA.md.v{self._next_version(folder)}")
        frontmatter = yaml.safe_dump({"name": safe, "description": description}).strip()
        path.write_text(f"---\n{frontmatter}\n---\n\n{prompt.strip()}\n", encoding="utf-8")
        log.info("persona saved: %s", safe)
        return self.get(safe)
