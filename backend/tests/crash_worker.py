"""Run by test_watchtower as a separate process: the real worker, with the scripted world. Optionally hangs mid-check."""
import asyncio
import sys
from unittest import mock

from tests import conftest  # noqa: F401  (sets the test environment)
from tests.fakes import World, WorldLLM
from tests.test_watchtower import OFFICIAL

from app import main as app_main
from app import worker


class Llm(WorldLLM):
    async def structured(self, output, *a, **k):
        print("CALL", output.__name__, flush=True)
        if output.__name__ == "WatchOutput" and "hang" in sys.argv:
            await asyncio.sleep(600)
        return await super().structured(output, *a, **k)


world = World()
world.pages.append(OFFICIAL)
world.install(lambda target, value: mock.patch(target, value).start())
app_main.GroqLLM = lambda: Llm(world)
asyncio.run(worker.main())
