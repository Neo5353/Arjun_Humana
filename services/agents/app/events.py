"""Events streamed to the browser over SSE.

Names follow the AG-UI protocol (RUN_STARTED, TEXT_MESSAGE_*, STATE_SNAPSHOT, CUSTOM,
RUN_FINISHED, RUN_ERROR). Agents run in worker threads, so emit() is thread-safe.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any


class Emitter:
    def __init__(self, workflow_id: str):
        self.workflow_id = workflow_id
        self.q: asyncio.Queue = asyncio.Queue()
        self.loop = asyncio.get_running_loop()

    def emit(self, type_: str, **data: Any) -> None:
        ev = {"type": type_, "timestamp": int(time.time() * 1000), **data}
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.q.put_nowait(ev)
        else:
            self.loop.call_soon_threadsafe(self.q.put_nowait, ev)

    def custom(self, name: str, value: Any) -> None:
        self.emit("CUSTOM", name=name, value=value)

    async def text(self, message_id: str, text: str, pace: float = 0.01) -> None:
        """Stream a message a few words at a time."""
        self.emit("TEXT_MESSAGE_START", messageId=message_id, role="assistant")
        words = text.split(" ")
        for i in range(0, len(words), 4):
            chunk = " ".join(words[i:i + 4]) + (" " if i + 4 < len(words) else "")
            self.emit("TEXT_MESSAGE_CONTENT", messageId=message_id, delta=chunk)
            await asyncio.sleep(pace)
        self.emit("TEXT_MESSAGE_END", messageId=message_id)

    def close(self) -> None:
        self.emit("__close__")


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"
