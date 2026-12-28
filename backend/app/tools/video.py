"""Short videos, handled by ffmpeg in a separate process with a time limit. The file is never trusted.

The input format is forced, so a playlist disguised as a video cannot make ffmpeg open other files or addresses.
"""
import asyncio
import re
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

MAX_SECONDS = 60
STILLS = 3
DEMUXER = {"video/mp4": "mov", "video/quicktime": "mov", "video/webm": "matroska"}


class VideoError(Exception):
    pass


async def _ffmpeg(*args: str, timeout: float = 60, check: bool = True) -> str:
    p = await asyncio.create_subprocess_exec(
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-protocol_whitelist", "file", *args,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    try:
        _, err = await asyncio.wait_for(p.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError):
        p.kill()
        await p.wait()
        raise
    if check and p.returncode:
        raise VideoError("the video could not be read")
    return err.decode("utf-8", "replace")


async def inspect(path: Path, mime: str) -> dict:
    text = await _ffmpeg("-f", DEMUXER[mime], "-i", str(path), check=False)
    d = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    made = re.search(r"creation_time\s*:\s*(\S+)", text)
    return {"duration": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else None, "has_video": " Video: " in text,
            "has_audio": " Audio: " in text, "embedded_date": made[1][:40] if made and not made[1].startswith("1970") else None}


async def clean(path: Path, mime: str, folder: Path) -> tuple[Path, str, dict]:
    """A copy holding only picture and sound. Position, device and other metadata tracks are left behind."""
    original = await inspect(path, mime)
    if not original["has_video"]:
        raise VideoError("the file has no picture")
    webm = mime == "video/webm"
    out, kind = folder / ("clean.webm" if webm else "clean.mp4"), "video/webm" if webm else "video/mp4"
    await _ffmpeg("-f", DEMUXER[mime], "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?", "-dn", "-sn", "-map_metadata", "-1",
                  "-map_metadata:s:v", "-1", "-map_metadata:s:a", "-1", "-map_chapters", "-1", "-c:v", "copy", "-c:a", "copy" if webm else "aac",
                  *([] if webm else ["-movflags", "+faststart"]), str(out))
    info = await inspect(out, kind)
    if not info["duration"]:
        raise VideoError("the video could not be read")
    if info["duration"] > MAX_SECONDS + 1:
        raise VideoError(f"videos can be at most {MAX_SECONDS} seconds long")
    return out, kind, {**info, "embedded_date": original["embedded_date"]}


async def stills(path: Path, mime: str, duration: float, folder: Path) -> Path:
    """Frames from the start, middle and end, side by side in one picture."""
    frames = []
    for i in range(STILLS):
        f = folder / f"still{i}.jpg"
        await _ffmpeg("-ss", f"{duration * (i + 0.5) / STILLS:.2f}", "-f", DEMUXER[mime], "-i", str(path), "-frames:v", "1",
                      "-vf", "scale=640:640:force_original_aspect_ratio=decrease", str(f), check=False)
        if f.exists() and f.stat().st_size:
            frames.append(Image.open(f).convert("RGB"))
    if not frames:
        raise VideoError("no picture could be taken from the video")
    sheet = Image.new("RGB", (sum(f.width for f in frames) + 8 * (len(frames) - 1), max(f.height for f in frames)), "white")
    x = 0
    for f in frames:
        sheet.paste(f, (x, 0))
        x += f.width + 8
    out = folder / "stills.jpg"
    sheet.save(out, "JPEG", quality=82)
    return out


async def sound(path: Path, mime: str, folder: Path) -> bytes | None:
    """Mono sound for transcription, or None when the video is silent."""
    if not (await inspect(path, mime))["has_audio"]:
        return None
    out = folder / "sound.flac"
    await _ffmpeg("-f", DEMUXER[mime], "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", str(out))
    return out.read_bytes()
