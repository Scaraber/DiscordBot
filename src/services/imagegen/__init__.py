"""Image generation service (planned — ARCHITECTURE.md §6, §8).

ImageAction already flows through the composer; the Discord renderer currently
degrades it to text until this service lands.

TODO(v4.x):
  1. JobQueue: SQLite-backed asyncio queue (generation never blocks chat)
  2. worker calls the LiteLLM proxy image route (deployments tagged image-gen
     in config/models.yaml: Gemini image models, Flux/SDXL via fal/Together)
  3. publish Topics.IMAGE_FINISHED with the file path; the Discord adapter
     uploads it as an attachment (note: never in the same message as a poll)
  4. per-user daily quota from config
"""
