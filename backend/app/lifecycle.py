"""The Compose service runs one scheduler. External worker deployments omit the flag."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app):
    if os.getenv("DINEPILOT_SCHEDULER") != "embedded":
        yield
        return

    from .worker import tick

    stop = asyncio.Event()

    async def run():
        while not stop.is_set():
            try:
                await asyncio.to_thread(tick)
            except Exception:
                logging.exception("Scheduled maintenance failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=30)
            except TimeoutError:
                pass

    task = asyncio.create_task(run())
    try:
        yield
    finally:
        stop.set()
        await task
