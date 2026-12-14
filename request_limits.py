"""Admission controls for the standalone HTTP API."""

import asyncio
import hmac
import tempfile
import time
from collections import deque

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_UPLOAD_BYTES = 25_000_000
MAX_MULTIPART_BYTES = MAX_UPLOAD_BYTES + 65_536
MAX_JSON_BYTES = 1_048_576
MAX_CONCURRENT_REQUESTS = 4
REQUESTS_PER_MINUTE = 30
BODY_TIMEOUT_SECONDS = 30
CHUNK_BYTES = 65_536


class RequestLimits:
    def __init__(self, app, api_key: str):
        self.app = app
        self.api_key = api_key.encode()
        self.admitted = deque()
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if scope["method"] == "POST":
                    headers["Cache-Control"] = "no-store"
            await send(message)

        async def reject(status, message, **headers):
            await JSONResponse(
                {"detail": message}, status_code=status, headers=headers,
            )(scope, receive, send_headers)

        if scope["method"] != "POST":
            await self.app(scope, receive, send_headers)
            return

        headers = Headers(scope=scope)
        if len(self.api_key) < 32:
            await reject(503, "Processing API is not configured.")
            return
        scheme, _, token = headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), self.api_key):
            await reject(401, "A valid API key is required.", **{"WWW-Authenticate": "Bearer"})
            return

        media_type = headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        limit = MAX_MULTIPART_BYTES if media_type == "multipart/form-data" else MAX_JSON_BYTES
        length = headers.get("Content-Length")
        if length is not None:
            if not length.isascii() or not length.isdecimal() or len(length) > 16:
                await reject(400, "Invalid Content-Length.")
                return
            if int(length) > limit:
                await reject(413, "Request body is too large.")
                return

        now = time.monotonic()
        while self.admitted and self.admitted[0] <= now - 60:
            self.admitted.popleft()
        if len(self.admitted) >= REQUESTS_PER_MINUTE or self.active >= MAX_CONCURRENT_REQUESTS:
            await reject(429, "Processing limit reached. Try again later.", **{"Retry-After": "60"})
            return

        self.admitted.append(now)
        self.active += 1
        try:
            # Spool before parsing so a rejected or disconnected multipart upload
            # never reaches FastAPI with partially written form files.
            with tempfile.SpooledTemporaryFile(max_size=MAX_JSON_BYTES) as body:
                total = 0
                try:
                    async with asyncio.timeout(BODY_TIMEOUT_SECONDS):
                        while True:
                            request = await receive()
                            if request["type"] == "http.disconnect":
                                return
                            chunk = request.get("body", b"")
                            total += len(chunk)
                            if total > limit:
                                await reject(413, "Request body is too large.")
                                return
                            if total > MAX_JSON_BYTES:
                                await run_in_threadpool(body.write, chunk)
                            else:
                                body.write(chunk)
                            if not request.get("more_body", False):
                                break
                except TimeoutError:
                    await reject(408, "Request body timed out.")
                    return
                body.seek(0)
                remaining = total
                delivered = False

                async def bounded_receive():
                    nonlocal delivered, remaining
                    if delivered and remaining == 0:
                        return await receive()
                    chunk = await run_in_threadpool(body.read, CHUNK_BYTES)
                    remaining -= len(chunk)
                    delivered = True
                    return {"type": "http.request", "body": chunk, "more_body": remaining > 0}

                await self.app(scope, bounded_receive, send_headers)
        finally:
            self.active -= 1
