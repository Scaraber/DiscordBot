"""Chooses which key answers, one request at a time.

Sits in front of LiteLLM inside the proxy process. For every request it walks
through the usable models, free ones first and then paid from cheap to dear, and
passes the request to LiteLLM for one of them. If that fails before anything was
sent back, it notes why and moves on to the next. The bot only sees an error when
nothing is left. LiteLLM does the translation between providers and the prices.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import secrets
from collections.abc import Callable

from .models import MODEL_NAME, Deployment
from .rotation import RestingKeys
from .usage import UsageLedger

log = logging.getLogger(__name__)

PATHS = ("/v1/messages", "/v1/messages/count_tokens")
FIRST_ANSWER_SECONDS = 45         # a provider that is silent for this long is skipped
NOTHING_LEFT = "No AI model can answer right now"


class _Failed(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status, self.text = status, text


class Rotator:
    """ASGI middleware."""

    def __init__(self, app, deployments: list[Deployment], master_key: str, may_spend: Callable[[], bool],
                 ledger: UsageLedger, resting: RestingKeys) -> None:
        self.app = app
        self.deployments = deployments
        self.master_key = master_key
        self.may_spend = may_spend
        self.ledger = ledger
        self.resting = resting

    async def __call__(self, scope, receive, send) -> None:
        # Requests without our key go straight on, and LiteLLM turns them away.
        if scope["type"] != "http" or scope["path"] not in PATHS or not self._is_ours(scope):
            await self.app(scope, receive, send)
            return
        body = b""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        try:
            request = json.loads(body)
            if not isinstance(request, dict) or request.get("model") != MODEL_NAME:
                raise ValueError
        except ValueError:
            await _reply(send, 404, "not_found_error", f"model_not_found: use {MODEL_NAME}")
            return

        for deployment in self.candidates(request):
            attempt = json.dumps({**request, "model": deployment.route}).encode()
            try:
                await self._try(scope, attempt, receive, send)
                self._note(self.resting.worked, deployment.id)
                return
            except _Failed as failure:
                rest = self._note(self.resting.failed, deployment.id, failure.status, failure.text)
                self._note(self.ledger.record, deployment.id, free=deployment.free, ok=False)
                log.info("%s failed (%s, %s)", deployment.id, failure.status, rest.reason if rest else "not the key")
        await _reply(send, 429, "rate_limit_error", NOTHING_LEFT)

    def _is_ours(self, scope) -> bool:
        headers = {k.lower(): v.decode("latin-1") for k, v in scope["headers"]}
        given = headers.get(b"authorization", "").removeprefix("Bearer ") or headers.get(b"x-api-key", "")
        return secrets.compare_digest(given.encode(), self.master_key.encode())

    @staticmethod
    def _note(action, *args, **kwargs):
        try:
            return action(*args, **kwargs)
        except Exception:  # noqa: BLE001 — bookkeeping must not break replies
            log.exception("could not write to usage.db")
            return None

    def candidates(self, request: dict):
        """In order of preference. Checked again before each one, since time passes."""
        # A quick estimate, slightly high. Counting exactly would take longer than a failed try.
        tokens = len(json.dumps([request.get(k) for k in ("system", "messages", "tools")], ensure_ascii=False)) // 4
        # keys of equal rank take turns
        for d in sorted(self.deployments, key=lambda d: (d.order, random.random())):
            if d.max_prompt_tokens and tokens > d.max_prompt_tokens:
                continue
            if self._note(self.resting.state, d.id):
                continue
            if not d.free and not self.may_spend():
                continue
            yield d

    async def _try(self, scope, body: bytes, receive, send) -> None:
        """Pass on one answer. Raises _Failed if it fails before its first part."""
        queue: asyncio.Queue = asyncio.Queue()
        sent = False

        async def inner_receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()                    # only a disconnect can follow

        async def run() -> None:
            try:
                await self.app({**scope, "headers": headers, "state": dict(scope.get("state") or {})},
                               inner_receive, queue.put)
            finally:
                await queue.put(None)

        headers = [(k, v) for k, v in scope["headers"] if k.lower() != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        task = asyncio.create_task(run())
        try:
            async with asyncio.timeout(FIRST_ANSWER_SECONDS):
                start = await queue.get()
                if start is None:
                    raise _Failed(500, "no answer")
                parts, text = [], b""
                while part := await queue.get():
                    parts.append(part)
                    text += part.get("body", b"")
                    if not part.get("more_body") or (start["status"] < 400 and _has_begun(text)):
                        break
                if start["status"] >= 400:
                    raise _Failed(start["status"], text.decode("utf-8", "replace"))
                if b"event: error" in text and not _ANSWER.search(text):
                    raise _Failed(_status_in(text), text.decode("utf-8", "replace"))
            for message in (start, *parts):
                await send(message)
            while (message := await queue.get()) is not None:
                await send(message)
        except TimeoutError:
            raise _Failed(504, "timed out") from None
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


# LiteLLM opens a stream before the provider has said anything, so wait for the first real piece.
_ANSWER = re.compile(rb"^event: (?:content_block_delta|message_delta|message_stop)", re.M)


def _has_begun(text: bytes) -> bool:
    return b"event: error" in text or bool(_ANSWER.search(text))


def _status_in(event: bytes) -> int:
    if code := re.search(rb'\\"code\\": ?(\d{3})\b', event):
        return int(code.group(1))
    kinds = {b"rate_limit_error": 429, b"authentication_error": 401, b"permission_error": 403}
    return next((status for kind, status in kinds.items() if kind in event), 500)


async def _reply(send, status: int, kind: str, message: str) -> None:
    body = json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
        (b"x-should-retry", b"false")]})
    await send({"type": "http.response.body", "body": body})
