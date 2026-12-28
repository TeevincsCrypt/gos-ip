"""Community evidence: a public form behind an unguessable link, and the owner's review of what arrives."""
import asyncio
import datetime as dt
import hashlib
import hmac
import logging
import secrets
import tempfile
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..config import get_settings
from ..services import storage
from ..tools import media_analysis as media
from ..tools import video
from .routes import owned

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/investigations/{investigation_id}/community")
public = APIRouter(prefix="/api/contribute")
MAX_PHOTOS, MAX_VIDEOS = 3, 1
_converting = asyncio.Semaphore(2)
_fallback_key = secrets.token_bytes(32)


class NewLink(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    note: str = Field("", max_length=600)


class Decision(BaseModel):
    decision: Literal["accept", "decline"]


class Submission(BaseModel):
    statement: str = Field(min_length=15, max_length=3000)
    basis: Literal["witnessed", "received"]
    place: str | None = Field(None, max_length=200)
    date: dt.date | None = None
    time: dt.time | None = None

    @field_validator("place", "date", "time", mode="before")
    @classmethod
    def _blank(cls, v):
        return v if v is None or str(v).strip() else None

    @field_validator("date")
    @classmethod
    def _past(cls, v):
        if v and v > dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=1):  # tomorrow already exists in some time zones
            raise ValueError("The date is in the future")
        return v


def _ineligible(inv: dict) -> str | None:
    if inv["data_mode"] != "live":
        return "The demo is fictional, so it does not take evidence from real people. Use a real investigation instead."
    if inv["status"] != "completed":
        return "Approve the report first. Community evidence is added to an approved report."
    return None


# --- the owner
@router.get("")
async def overview(request: Request, inv: dict = Depends(owned)) -> dict:
    return {**await request.app.state.community.overview(str(inv["id"])), "ineligible": _ineligible(inv), "update_pending": bool(inv["update_pending"]),
            "scheduler": await request.app.state.watch.last_beat()}


@router.post("/link", status_code=201)
async def open_link(body: NewLink, request: Request, inv: dict = Depends(owned)) -> dict:
    if why := _ineligible(inv):
        raise HTTPException(409, why)
    await request.app.state.community.open_link(str(inv["id"]), secrets.token_urlsafe(32), body.title.strip(), body.note.strip())
    return await overview(request, inv)


@router.post("/link/close")
async def close_link(request: Request, inv: dict = Depends(owned)) -> dict:
    await request.app.state.community.close_link(str(inv["id"]))
    return await overview(request, inv)


@router.post("/{contribution_id}/decision")
async def decide(contribution_id: UUID, body: Decision, request: Request, inv: dict = Depends(owned)) -> dict:
    repo, key = request.app.state.community, str(inv["id"])
    if body.decision == "decline":
        paths = await repo.decline(key, str(contribution_id))
        if paths is None:
            raise HTTPException(409, "This report was already decided")
        if paths:
            try:
                await storage.remove(paths)
            except storage.StorageError:
                log.exception("declined files could not be deleted: %s", paths)
    else:
        if why := _ineligible(inv):
            raise HTTPException(409, why)
        if inv["update_pending"]:
            raise HTTPException(409, f"Review version {inv['current_version']} in the Report tab first. Otherwise its changes could be missed.")
        if not await repo.accept(key, str(contribution_id)):
            raise HTTPException(409, "This report was already decided")
    return await overview(request, inv)


@router.get("/{contribution_id}/files/{file_id}")
async def get_file(contribution_id: UUID, file_id: UUID, request: Request, stills: bool = False, inv: dict = Depends(owned)) -> Response:
    f = next((x for x in await request.app.state.community.files(contribution_id) if x["id"] == file_id and x["investigation_id"] == inv["id"]), None)
    if not f or (stills and not f["stills_path"]):
        raise HTTPException(404, "File not found")
    try:
        data = await storage.load(f["stills_path"] if stills else f["storage_path"])
    except (storage.StorageError, OSError) as e:
        raise HTTPException(502, "The file could not be loaded") from e
    return Response(data, media_type="image/jpeg" if stills else f["media_type"], headers={"X-Content-Type-Options": "nosniff"})


# --- strangers
async def _link(token: str, request: Request) -> dict:
    link = await request.app.state.community.link(token)
    if not link:
        raise HTTPException(404, "This link is closed or does not exist")
    return link


def _sender(request: Request, link: dict) -> str:
    """A keyed hash that differs for every link. The address itself is not stored."""
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    key = get_settings().supabase_service_role_key.encode() or _fallback_key
    return hmac.new(key, f"{link['id']}:{ip}".encode(), hashlib.sha256).hexdigest()


@public.get("/{token}")
async def form(token: str, request: Request) -> dict:
    """Only what the owner chose to say publicly. Never the report, its owner or its findings."""
    link = await _link(token, request)
    return {"title": link["title"], "note": link["note"], "max_mb": get_settings().community_max_bytes // 1024 ** 2, "max_photos": MAX_PHOTOS, "max_seconds": video.MAX_SECONDS}


@public.post("/{token}", status_code=201)
async def submit(token: str, request: Request) -> dict:
    s, repo = get_settings(), request.app.state.community
    link = await _link(token, request)
    sender = _sender(request, link)
    # Refused before the body is read, so a refused upload costs nothing.
    if why := await repo.refusal(link, sender, s.community_per_sender_per_day, s.community_waiting_per_link):
        raise HTTPException(429, why)
    size = request.headers.get("content-length", "")
    if not size.isdigit():
        raise HTTPException(411, "The size of the upload is missing")
    if int(size) > s.community_max_bytes + 100_000:
        raise HTTPException(413, f"Photos and video can be {s.community_max_bytes // 1024 ** 2} MB together at most")
    async with request.form(max_files=MAX_PHOTOS + MAX_VIDEOS, max_fields=10) as f:
        if f.get("website"):  # hidden from people; only bots fill it in
            raise HTTPException(422, "The report was not accepted")
        try:
            sub = Submission(**{k: f.get(k) for k in ("statement", "basis", "place", "date", "time")})
        except ValidationError as e:
            field = str(e.errors()[0]["loc"][0])
            raise HTTPException(422, {"statement": "Describe what you know in 15 to 3000 characters", "date": "Check the date. It cannot be in the future",
                                      "time": "Check the time"}.get(field, "Check the form and try again")) from e
        cid = uuid4()
        with tempfile.TemporaryDirectory() as d:
            files = await _prepare(f.getlist("files"), Path(d))
            saved: list[str] = []
            try:
                for i, x in enumerate(files):
                    for field, part in (("storage_path", "file"), ("stills_path", "stills")):
                        if x.get(part):
                            x[field] = f"community/{link['investigation_id']}/{cid}/{i}-{part}"
                            await storage.save(x[field], x[part], x["media_type"] if part == "file" else "image/jpeg")
                            saved.append(x[field])
                await repo.submit(link, sender, {**sub.model_dump(), "id": cid}, files)
            except Exception as e:
                if saved:
                    try:
                        await storage.remove(saved)
                    except storage.StorageError:
                        log.exception("could not remove the files of a failed submission")
                if isinstance(e, storage.StorageError):
                    raise HTTPException(502, "The files could not be stored. Try again.") from e
                raise
    return {"ok": True}


async def _prepare(uploads: list, folder: Path) -> list[dict]:
    """Check every file by its content and keep only cleaned copies."""
    out: list[dict] = []
    for i, u in enumerate(x for x in uploads if getattr(x, "filename", None)):
        data = await u.read()
        mime = media.sniff(data)
        kind = "video" if mime in video.DEMUXER else media.ALLOWED.get(mime or "")
        if kind not in ("image", "video"):
            raise HTTPException(415, "Send photos as JPEG, PNG or WebP, and video as MP4, MOV or WebM")
        if sum(x["kind"] == kind for x in out) >= (MAX_VIDEOS if kind == "video" else MAX_PHOTOS):
            raise HTTPException(422, f"Send at most {MAX_PHOTOS} photos and {MAX_VIDEOS} video")
        x = {"kind": kind, "content_hash": hashlib.sha256(data).hexdigest()}
        if kind == "image":
            try:
                x["file"], x["embedded_date"] = await asyncio.to_thread(media.clean_image, data)
            except Exception as e:
                raise HTTPException(422, "One of the photos could not be read") from e
            x["media_type"] = "image/jpeg"
        else:
            work = folder / str(i)
            work.mkdir()
            raw = work / "raw"
            raw.write_bytes(data)
            del data
            try:
                async with _converting:
                    path, x["media_type"], info = await video.clean(raw, mime, work)
                    sheet = await video.stills(path, x["media_type"], info["duration"], work)
            except TimeoutError as e:
                raise HTTPException(422, "The video took too long to process. Send a shorter one") from e
            except video.VideoError as e:
                raise HTTPException(422, f"The video was not accepted: {e}") from e
            x.update(file=path.read_bytes(), stills=sheet.read_bytes(), duration_s=round(info["duration"], 1), embedded_date=info["embedded_date"])
        out.append(x)
    return out
