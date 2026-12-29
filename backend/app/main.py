import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from .api.community_routes import public as public_router
from .api.community_routes import router as community_router
from .api.example_routes import router as example_router
from .api.routes import router
from .api.watch_routes import router as watch_router
from .config import get_settings
from .database.community_repo import CommunityRepo
from .database.pool import make_pools
from .database.repo import Repo
from .database.watch_repo import WatchRepo
from .orchestration.graph import build_graph
from .orchestration.intake import Intake
from .orchestration.nodes import Nodes
from .orchestration.runner import Runner
from .orchestration.scheduler import Scheduler
from .orchestration.watch_graph import WatchNodes, build_watch_graph
from .services.llm import GroqLLM

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def services():
    """Everything the API and the standalone worker share: database, agents, runner and scheduler."""
    s = get_settings()
    pool, ckpt_pool = make_pools()
    await pool.open(wait=True, timeout=30)
    await ckpt_pool.open(wait=True, timeout=30)
    saver = AsyncPostgresSaver(ckpt_pool)
    await saver.setup()
    repo = Repo(pool)
    llm, watch_repo = GroqLLM(), WatchRepo(repo)
    runner = Runner(build_graph(Nodes(repo, llm, s), saver), repo, s)
    scheduler = Scheduler(build_watch_graph(WatchNodes(watch_repo, llm, s, runner.graph), saver), watch_repo, s,
                          Intake(CommunityRepo(repo), watch_repo, llm, s, runner.graph))
    try:
        yield {"pool": pool, "repo": repo, "runner": runner, "watch": watch_repo, "scheduler": scheduler,
               "community": scheduler.intake.repo}
    finally:
        await pool.close()
        await ckpt_pool.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with services() as made:
        for name, value in made.items():
            setattr(app.state, name, value)
        if n := await made["repo"].backfill_versions():
            logging.info("recorded version 1 and places for %s earlier investigation(s)", n)
        loops = [asyncio.create_task(made["runner"].recover_loop())]
        if get_settings().run_scheduler:
            loops.append(asyncio.create_task(made["scheduler"].loop()))
        yield
        for t in loops:
            t.cancel()
        await made["runner"].stop()
        await made["scheduler"].stop()


app = FastAPI(title="GOS-IP", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(watch_router)
app.include_router(community_router)
app.include_router(public_router)
app.include_router(example_router)


@app.get("/health")
async def health() -> dict:
    async with app.state.pool.connection() as c:
        await c.execute("select 1")
    return {"ok": True}
