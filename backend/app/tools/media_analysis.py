"""Inspection of uploads: document text, image metadata, plain image description. No authenticity claims."""
import base64
import io

from PIL import ExifTags, Image, ImageOps
from pypdf import PdfReader

ALLOWED = {"image/jpeg": "image", "image/png": "image", "image/webp": "image",
           "application/pdf": "document", "text/plain": "document"}
MAX_UPLOAD = 8 * 1024 * 1024


def sniff(data: bytes) -> str | None:
    """Real type from content; the client's declared type is not trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data[4:8] == b"ftyp" and data[8:12] not in (b"heic", b"heix", b"mif1", b"msf1", b"avif", b"avis"):
        return "video/quicktime" if data[8:12] == b"qt  " else "video/mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    try:
        text = data.decode("utf-8")
        return "text/plain" if "\x00" not in text else None
    except UnicodeDecodeError:
        return None


def extract_document(data: bytes, mime: str) -> dict:
    if mime == "text/plain":
        return {"text": data.decode("utf-8")[:6000]}
    reader = PdfReader(io.BytesIO(data))
    text = "\n".join((p.extract_text() or "") for p in reader.pages[:10])
    meta = {k.strip("/"): str(v)[:200] for k, v in (reader.metadata or {}).items()}
    return {"text": text[:6000], "embedded_metadata": meta}


def extract_image(data: bytes) -> dict:
    img = Image.open(io.BytesIO(data))
    exif = {ExifTags.TAGS.get(k, str(k)): str(v)[:120] for k, v in img.getexif().items()
            if ExifTags.TAGS.get(k) in ("DateTime", "Make", "Model", "Software")}
    return {"width": img.width, "height": img.height, "embedded_metadata": exif}


def clean_image(data: bytes) -> tuple[bytes, str | None]:
    """(A re-encoded copy without metadata such as GPS position, the date the camera wrote)."""
    img = Image.open(io.BytesIO(data))
    exif = img.getexif()
    taken = exif.get_ifd(ExifTags.IFD.Exif).get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
    out = ImageOps.exif_transpose(img).convert("RGB")
    out.thumbnail((2048, 2048))
    bare = Image.new("RGB", out.size)  # pixels only: nothing else can come along
    bare.paste(out)
    buf = io.BytesIO()
    bare.save(buf, "JPEG", quality=88)
    return buf.getvalue(), str(taken)[:40] if taken else None


def to_data_url(data: bytes) -> str:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((1920, 1024) if img.width > 2.2 * img.height else (1024, 1024))  # a strip of video stills is wide
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
