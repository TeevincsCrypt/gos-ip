import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from .api.routes import router
from .config import get_settings
from .database.pool import make_pools
from .database.repo import Repo
from .orchestration.graph import build_graph
from .orchestration.nodes import Nodes
from .orchestration.runner import Runner
from .services.llm import GroqLLM

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    pool, ckpt_pool = make_pools()
    await pool.open(wait=True, timeout=30)
    await ckpt_pool.open(wait=True, timeout=30)
    saver = AsyncPostgresSaver(ckpt_pool)
    await saver.setup()
    repo = Repo(pool)
    runner = Runner(build_graph(Nodes(repo, GroqLLM(), s), saver), repo, s)
    app.state.pool, app.state.repo, app.state.runner = pool, repo, runner
    sweeper = asyncio.create_task(runner.recover_loop())
    yield
    sweeper.cancel()
    await runner.stop()
    await pool.close()
    await ckpt_pool.close()


app = FastAPI(title="GOS-IP", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.get("/health")
async def health() -> dict:
    async with app.state.pool.connection() as c:
        await c.execute("select 1")
    return {"ok": True}
