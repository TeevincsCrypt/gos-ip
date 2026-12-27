"""Standalone scheduler: `python -m app.worker`. Use it with RUN_SCHEDULER=false on the API to split the two."""
import asyncio
import logging
import signal

from .main import services


async def main() -> None:
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    async with services() as made:
        loop = asyncio.create_task(made["scheduler"].loop())
        logging.info("scheduler %s is running", made["scheduler"].worker)
        await stop.wait()
        loop.cancel()
        await made["scheduler"].stop()


if __name__ == "__main__":
    asyncio.run(main())
