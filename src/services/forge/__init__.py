"""Skill Forge (planned — ARCHITECTURE.md §6).

Skills themselves are NATIVE to the kernel: drop SKILL.md folders into
data/skills/ and pass skills=... via ClaudeAgentOptions. The forge is the
self-authoring service on top.

TODO(v4.x):
  1. search-first pipeline: query github.com/anthropics/skills + agentskills.io
     registry + GitHub before writing anything new (project rule: copy tested code)
  2. sandbox-test a candidate skill in a throwaway kernel session
  3. land new skills in data/skills/pending/ — a PreToolUse hook blocks
     unapproved skills until /skills approve
  4. expose forge_search / forge_create as SDK tools via kernel.register_sdk_tools()
"""
