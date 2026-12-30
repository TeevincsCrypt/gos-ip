"""Source dependency detection.

Sources are placed in the same group when one appears to repeat another. A group counts once,
however many sites carry it.
"""
import re
from hashlib import sha256
from urllib.parse import urldefrag, urlsplit

COPY_THRESHOLD = 0.6


def normalize_url(url: str) -> str:
    p = urlsplit(urldefrag(url)[0])
    query = "&".join(q for q in p.query.split("&") if q and not re.match(r"(utm_|fbclid|gclid|ref=)", q))
    host = (p.hostname or "").removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}" + (f"?{query}" if query else "")


def domain_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


_MONTHS = "january february march april may june july august september october november december".split()
_URL_DATE = re.compile(r"/((?:19|20)\d\d)[/-]?(" + "|".join(rf"{m}|{m[:3]}" for m in _MONTHS) + r"|0[1-9]|1[0-2])(?=[/-]|\d\d(?!\d))", re.I)


def publication_date(url: str, stated: str | None) -> str | None:
    """The stated date, unless the page's own address gives a clearly different month. Then the date is unknown, not guessed.

    Pages and search services often report when a page was last changed or read as the date it was published.
    """
    m, d = _URL_DATE.search(urlsplit(url).path), re.match(r"(\d{4})-(\d\d)", stated or "")
    if not m or not d:
        return stated
    month = int(m[2]) if m[2].isdigit() else next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(m[2].lower()[:3]))
    return stated if abs(int(d[1]) * 12 + int(d[2]) - int(m[1]) * 12 - month) <= 1 else None


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def content_hash(text: str) -> str:
    return sha256(" ".join(_words(text)).encode()).hexdigest()


def _shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    w = _words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def similarity(a: str, b: str) -> float:
    """Containment: how much of the shorter text appears in the longer one."""
    x, y = _shingles(a), _shingles(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def _norm_origin(s: str | None) -> str:
    return " ".join(_words(s or "")).removeprefix("the ")


def assign_groups(sources: list[dict]) -> list[dict]:
    """Return copies of `sources` with independence_group and dependency_reason set."""
    parent = {s["key"]: s["key"] for s in sources}
    reason: dict[str, str] = {}

    def find(k: str) -> str:
        while parent[k] != k:
            k = parent[k]
        return k

    for i, b in enumerate(sources):
        for a in sources[:i]:
            why = _dependency(a, b)
            if why:
                reason.setdefault(b["key"], f"{why} {a['key']}")
                parent[find(b["key"])] = find(a["key"])
    return [{**s, "independence_group": find(s["key"]), "dependency_reason": reason.get(s["key"])}
            for s in sources]


def _dependency(a: dict, b: dict) -> str | None:
    if a.get("content_hash") and a.get("content_hash") == b.get("content_hash"):
        return "Identical text to"
    if similarity(a.get("text", ""), b.get("text", "")) >= COPY_THRESHOLD:
        return "Substantially the same text as"
    if a.get("domain") and a["domain"] == b.get("domain"):
        return "Same publisher as"
    oa, ob = _norm_origin(a.get("attributed_origin")), _norm_origin(b.get("attributed_origin"))
    if oa and oa == ob:
        return f"Same original source ({b['attributed_origin']}) as"
    for x, origin in ((a, ob), (b, oa)):
        if origin and len(origin) > 4 and origin == _norm_origin(x.get("publisher")):
            return "Repeats or is repeated by"
    la, lb = set(a.get("links", [])), set(b.get("links", []))
    if normalize_url(b["url"]) in la or normalize_url(a["url"]) in lb:
        return "Links directly to or from"
    return None
