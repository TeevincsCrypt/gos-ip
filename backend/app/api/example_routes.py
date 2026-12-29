"""One finished investigation that anyone may read, chosen by the operator. Read only, and only what a person approved."""
from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import get_settings
from ..services import graph_view, public_view

router = APIRouter(prefix="/api/example")


async def shown(request: Request) -> tuple[dict, dict]:
    """(investigation, its last approved version), or 404."""
    repo, key = request.app.state.repo, get_settings().example_investigation_id
    row = await repo.get_investigation(key) if key else None
    v = public_view.approved(await repo.versions(key)) if row and row["status"] == "completed" else None
    if not v:
        raise HTTPException(404, "There is no public example at the moment")
    return row, await repo.version(key, v["version"])


@router.get("")
async def detail(request: Request, s: tuple = Depends(shown)) -> dict:
    inv, v = s
    return {"investigation": public_view.investigation(inv, v),
            **public_view.findings(await request.app.state.repo.findings(str(inv["id"])), v)}


@router.get("/live")
async def live(request: Request, s: tuple = Depends(shown)) -> dict:
    inv, v = s
    return {"investigation": public_view.investigation(inv, v),
            **public_view.live(await request.app.state.repo.live(str(inv["id"]), 0), v)}


@router.get("/graph")
async def graph(request: Request, s: tuple = Depends(shown)) -> dict:
    inv, v = s
    return graph_view.build(public_view.investigation(inv, v),
                            public_view.findings(await request.app.state.repo.findings(str(inv["id"])), v))


@router.get("/map")
async def places(request: Request, s: tuple = Depends(shown)) -> dict:
    inv, v = s
    return public_view.on_map(await request.app.state.watch.map(str(inv["user_id"])), inv, v)


@router.get("/versions/{version}")
async def version(version: int, request: Request, s: tuple = Depends(shown)) -> dict:
    inv, _ = s
    v = await request.app.state.repo.version(str(inv["id"]), version)
    if not v or v["review_decision"] != "approved":
        raise HTTPException(404, "Version not found")
    return {k: x for k, x in v.items() if k != "execution_id"}
