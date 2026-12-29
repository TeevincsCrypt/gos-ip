import asyncio
import re
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field, model_validator

from ..config import get_settings
from ..services import demo, graph_view, storage
from ..tools import media_analysis as media
from .auth import current_user

router = APIRouter(prefix="/api")
Category = Literal["explosion", "fire", "flood", "civil_unrest", "transport", "infrastructure", "health", "crime", "other"]


class NewInvestigation(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=20, max_length=6000)
    category: Category = "other"
    reported_location: str | None = Field(None, max_length=300)
    reported_latitude: float | None = Field(None, ge=-90, le=90)
    reported_longitude: float | None = Field(None, ge=-180, le=180)
    reported_at: datetime | None = None

    @model_validator(mode="after")
    def _coordinates(self):
        lat, lon = self.reported_latitude, self.reported_longitude
        if (lat is None) != (lon is None):
            raise ValueError("Give both latitude and longitude, or neither")
        if lat == 0 and lon == 0:
            raise ValueError("0, 0 is not a usable location. Leave the coordinates empty if they are unknown")
        return self


class Review(BaseModel):
    decision: Literal["approved", "rejected"]
    notes: str = Field("", max_length=2000)


async def owned(investigation_id: UUID, request: Request, user: str = Depends(current_user)) -> dict:
    row = await request.app.state.repo.get_investigation(str(investigation_id), user)
    if not row:
        raise HTTPException(404, "Investigation not found")
    return row


async def readable(investigation_id: UUID, request: Request) -> dict:
    """The owner's own investigation, or the public example, which needs no account. For reading only."""
    if str(investigation_id) == get_settings().example_investigation_id and (row := await _example(request)):
        return {k: v for k, v in row.items() if k != "user_id"}
    return await owned(investigation_id, request, await current_user(request))


async def _example(request: Request) -> dict | None:
    key = get_settings().example_investigation_id
    row = await request.app.state.repo.get_investigation(key) if key else None
    return row if row and row["status"] == "completed" else None


@router.get("/example")
async def example(request: Request) -> dict:
    row = await _example(request)
    if not row:
        raise HTTPException(404, "There is no public example at the moment")
    return {"id": row["id"], "title": row["title"]}


@router.get("/example/map")
async def example_map(request: Request) -> dict:
    """The example's own places only. Nothing else its owner has is included."""
    row = await _example(request)
    if not row:
        raise HTTPException(404, "There is no public example at the moment")
    m = await request.app.state.watch.map(str(row["user_id"]))
    return {"incidents": [i for i in m["incidents"] if i["id"] == row["id"]], "links": [], "synthetic": 0,
            **{k: [x for x in m[k] if x["investigation_id"] == row["id"]] for k in ("locations", "sources")}}


async def _check_quota(request: Request, user: str) -> None:
    limit = get_settings().max_investigations_per_user_per_day
    if await request.app.state.repo.count_recent(user) >= limit:
        raise HTTPException(429, f"Daily limit of {limit} investigations reached")


@router.get("/status")
async def status() -> dict:
    s = get_settings()
    return {"groq": bool(s.groq_api_key), "search": bool(s.search_api_key),
            "search_provider": s.search_provider if s.search_api_key else None,
            "models": {"reasoning": s.groq_model, "fast": s.groq_fast_model, "vision": s.groq_vision_model}}


@router.get("/dashboard")
async def dashboard(request: Request, user: str = Depends(current_user)) -> dict:
    return await request.app.state.repo.dashboard(user)


@router.get("/investigations")
async def list_all(request: Request, user: str = Depends(current_user)) -> list[dict]:
    return await request.app.state.repo.list_investigations(user)


@router.post("/investigations", status_code=201)
async def create(body: NewInvestigation, request: Request, user: str = Depends(current_user)) -> dict:
    """Creates a draft row. Uploads are attached next, then /start begins the run."""
    await _check_quota(request, user)
    row = await request.app.state.repo.create_investigation(user, {**body.model_dump(), "data_mode": "live"})
    await request.app.state.repo.add_event(str(row["id"]), "submitted", "Report submitted")
    return row


@router.post("/demo", status_code=201)
async def create_demo(request: Request, user: str = Depends(current_user)) -> dict:
    await _check_quota(request, user)
    row = await demo.create(request.app.state.repo, user)
    request.app.state.runner.submit(str(row["id"]))
    return row


@router.post("/investigations/{investigation_id}/media", status_code=201)
async def upload(request: Request, inv: dict = Depends(owned), file: UploadFile = File(...),
                 description: str = Form("", max_length=500)) -> dict:
    repo = request.app.state.repo
    if inv["status"] != "draft":
        raise HTTPException(409, "Files can only be added before the investigation starts")
    if len(await repo.list_media(str(inv["id"]))) >= 4:
        raise HTTPException(409, "At most 4 files per investigation")
    data = await file.read(media.MAX_UPLOAD + 1)
    if len(data) > media.MAX_UPLOAD:
        raise HTTPException(413, "Files must be 8 MB or smaller")
    mime = media.sniff(data)
    if mime not in media.ALLOWED:
        raise HTTPException(415, "Upload a JPEG, PNG, WebP, PDF or plain text file")
    try:
        extracted = await asyncio.to_thread(media.extract_image, data) if media.ALLOWED[mime] == "image" \
            else await asyncio.to_thread(media.extract_document, data, mime)
    except Exception as e:
        raise HTTPException(422, "This file could not be read") from e
    path = f"{inv['id']}/{uuid4().hex}"
    try:
        await storage.save(path, data, mime)
    except storage.StorageError as e:
        raise HTTPException(502, "The file could not be stored. Try again.") from e
    name = re.sub(r"[^\w.\- ]", "_", file.filename or "upload")[:120]
    return await repo.add_media(str(inv["id"]), path, mime, name, description or None, extracted)


@router.post("/investigations/{investigation_id}/start", status_code=202)
async def start(request: Request, inv: dict = Depends(owned)) -> dict:
    """Starts a new run, or resumes a stopped one from its last checkpoint."""
    if not await request.app.state.repo.queue(str(inv["id"])):
        raise HTTPException(409, "This investigation is already running or has finished")
    request.app.state.runner.submit(str(inv["id"]))
    return {"ok": True}


@router.get("/investigations/{investigation_id}/live")
async def live(request: Request, after: int = 0, inv: dict = Depends(readable)) -> dict:
    return {"investigation": inv, **await request.app.state.repo.live(str(inv["id"]), after)}


@router.get("/investigations/{investigation_id}")
async def detail(request: Request, inv: dict = Depends(readable)) -> dict:
    return {"investigation": inv, **await request.app.state.repo.findings(str(inv["id"]))}


@router.get("/investigations/{investigation_id}/graph")
async def evidence_graph(request: Request, inv: dict = Depends(readable)) -> dict:
    return graph_view.build(inv, await request.app.state.repo.findings(str(inv["id"])))


@router.get("/investigations/{investigation_id}/media/{media_id}")
async def get_media(media_id: UUID, request: Request, inv: dict = Depends(owned)) -> Response:
    m = next((x for x in await request.app.state.repo.list_media(str(inv["id"])) if x["id"] == media_id), None)
    if not m:
        raise HTTPException(404, "File not found")
    try:
        data = await storage.load(m["storage_path"])
    except (storage.StorageError, OSError) as e:
        raise HTTPException(502, "The file could not be loaded") from e
    return Response(data, media_type=m["media_type"], headers={"X-Content-Type-Options": "nosniff"})


@router.post("/investigations/{investigation_id}/review")
async def review(body: Review, request: Request, inv: dict = Depends(owned)) -> dict:
    repo = request.app.state.repo
    if inv["status"] != "awaiting_review":
        raise HTTPException(409, "This report is not awaiting review")
    await request.app.state.runner.review(str(inv["id"]), body.decision, body.notes)
    now = datetime.now().astimezone()
    await repo.update_investigation(str(inv["id"]), status="completed" if body.decision == "approved" else "rejected",
                                    review_decision=body.decision, review_notes=body.notes or None, reviewed_at=now,
                                    completed_at=now)
    await repo.review_version(str(inv["id"]), inv["current_version"], body.decision, body.notes or None)
    return await repo.get_investigation(str(inv["id"]))
