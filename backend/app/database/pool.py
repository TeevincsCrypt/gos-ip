from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from ..config import get_settings

_ARGS = {"autocommit": True, "prepare_threshold": None, "row_factory": dict_row}


async def _use_langgraph_schema(conn: AsyncConnection) -> None:
    await conn.execute("set search_path to langgraph")


def make_pools() -> tuple[AsyncConnectionPool, AsyncConnectionPool]:
    """(application pool, checkpoint pool). Checkpoints live in their own, non-API schema."""
    url = get_settings().database_url
    check = AsyncConnectionPool.check_connection
    app = AsyncConnectionPool(url, min_size=1, max_size=8, kwargs=_ARGS, check=check, open=False)
    ckpt = AsyncConnectionPool(url, min_size=1, max_size=4, kwargs=_ARGS, check=check, open=False,
                               configure=_use_langgraph_schema)
    return app, ckpt
