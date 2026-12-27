"""Controlled demonstration scenario. Inputs are fixtures; every finding is produced by the agents at run time."""
import io
from datetime import datetime, timezone
from uuid import uuid4

from PIL import Image, ImageDraw

from ..database.repo import Repo
from ..tools.media_analysis import extract_document, extract_image
from . import storage

REPORT = {
    "title": "Reported explosion near Central Market, Port Halden",
    "description": "There was a large explosion near Central Market in Port Halden this afternoon. Several buildings were "
                   "damaged. People are saying at least five people were killed and that it was a bomb. I saw smoke but was "
                   "not close enough to see what happened.",
    "category": "explosion", "reported_location": "Central Market, Port Halden",
    "reported_latitude": None, "reported_longitude": None,
    "reported_at": datetime(2026, 11, 14, tzinfo=timezone.utc), "data_mode": "synthetic_demo",
}

NOTE = """SYNTHETIC DEMONSTRATION DOCUMENT - FICTIONAL
Central Market Traders' Association, notice to members (undated)

Stalls on the Tannery Row side of Central Market are closed until further notice following the explosion.
Members with damaged stock should photograph it and contact the association office.
We have asked the fire service for information and will share it when we receive it.
"""


def _photo() -> bytes:
    """A drawn street scene, visibly marked as synthetic."""
    img = Image.new("RGB", (960, 600), "#b9c4cc")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 430, 960, 600), fill="#6d6f72")
    for i, color in enumerate(("#8a6f5a", "#a08a72", "#77685c")):
        x = 60 + i * 290
        d.rectangle((x, 170, x + 260, 430), fill=color)
        for wx in range(3):
            for wy in range(2):
                a, b = x + 25 + wx * 78, 195 + wy * 80
                d.rectangle((a, b, a + 50, b + 52), fill="#2b3138")
                if i == 1:
                    d.line((a, b, a + 50, b + 52), fill="#dfe6ea", width=3)
                    d.line((a + 50, b + 8, a + 6, b + 50), fill="#dfe6ea", width=2)
    for i in range(9):
        d.ellipse((400 + i * 14, 150 - i * 17, 500 + i * 22, 240 - i * 15), fill=(95 + i * 6,) * 3)
    d.rectangle((0, 0, 960, 34), fill="#14202e")
    d.text((14, 11), "SYNTHETIC DEMONSTRATION IMAGE - NOT A REAL EVENT", fill="white")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


async def create(repo: Repo, user_id: str) -> dict:
    row = await repo.create_investigation(user_id, REPORT)
    inv = str(row["id"])
    photo, note = _photo(), NOTE.encode()
    for data, mime, name, desc, extracted in (
        (photo, "image/png", "market_photo.png", "Forwarded to me in a group chat. I do not know who took it.", extract_image(photo)),
        (note, "text/plain", "traders_notice.txt", "Notice pinned at the market", extract_document(note, "text/plain")),
    ):
        path = f"{inv}/{uuid4().hex}"
        await storage.save(path, data, mime)
        await repo.add_media(inv, path, mime, name, desc, extracted)
    await repo.add_event(inv, "submitted", "Synthetic demonstration report submitted")
    await repo.queue(inv)
    return row
