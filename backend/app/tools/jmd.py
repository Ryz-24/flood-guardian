"""Official warnings: the alerts the Jordan Meteorological Department (JMD) issues.

JMD publishes its alerts in CAP (Common Alerting Protocol), the international standard format
for warnings, through two RSS feeds (Arabic and English) listed in the WMO Register of Alerting
Authorities. Each feed item points to one CAP file with the details: what is expected, how
serious, when it starts and ends, and the area as a polygon on the map.

The two feeds are separate: an alert can be in one and not the other, or in both (in two
languages). We read both and keep the language on each warning.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from shapely import make_valid
from shapely.geometry import Point, Polygon

from app.tools.common import AMMAN, ToolError, http_text, tool

FEEDS = {
    "ar": "https://cap-sources.s3.amazonaws.com/jo-meteo-ar/rss.xml",   # usually the most up to date
    "en": "https://cap-sources.s3.amazonaws.com/jo-meteo-en/rss.xml",
}
CAP_FILES_START = "https://cap-sources.s3.amazonaws.com/jo-meteo-"    # we only open CAP files from JMD's folders
CAP = {"cap": "urn:oasis:names:tc:emergency:cap:1.2"}                 # the CAP 1.2 XML namespace
LOOKBACK_DAYS = 10        # skip feed items older than this: they have long expired
DEFAULT_HOURS = 24        # a warning with no end time is treated as lasting this long
MAX_POINTS = 50
FLOOD_WORDS = ("flood", "torrent", "سيول", "سيل", "فيضان", "الأودية", "الاودية")
# Rain that can CAUSE a flash flood (heavy rain, showers, thunderstorms). Not "برد": it means both hail and cold.
RAIN_WORDS = ("rain", "shower", "thunder", "hail", "امطار", "أمطار", "مطر", "زخات", "رعد")

_cap_cache: dict[str, dict] = {}   # a CAP file never changes once published, so each is read once


def _word_flags(text: str) -> dict:
    """Which kinds of words the warning uses. A plain word match, not a judgement: deciding what a
    warning means for a trip is the risk code's job."""
    text = text.lower()
    return {"mentions_flood": any(w in text for w in FLOOD_WORDS),
            "mentions_rain": any(w in text for w in RAIN_WORDS)}


def _time(text: str | None) -> datetime | None:
    """An ISO time like '2026-12-12T12:00:00+00:00' (also '-00:00' and 'Z') → a datetime with a time zone."""
    if not text or not text.strip():
        return None
    try:
        dt = datetime.fromisoformat(text.strip())
    except ValueError:
        raise ToolError(f"unreadable time {text!r}")
    return dt if dt.tzinfo else dt.replace(tzinfo=AMMAN)   # no zone given = Amman time


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(AMMAN).isoformat(timespec="minutes") if dt else None


def _feed_items(xml_text: str) -> list[tuple[str, datetime | None]]:
    """An RSS feed → [(link to a CAP file, publication time), ...]."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise ToolError("the feed is not valid XML")
    items = []
    for item in root.iter("item"):
        link = (item.findtext("link") or "").strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            published = None
        if link:
            items.append((link, published))
    return items


def _polygon(text: str) -> Polygon:
    """CAP polygons are 'lat,lon lat,lon ...' (first point repeated at the end). Shapely wants (lon, lat)."""
    try:
        pairs = [(float(lon), float(lat)) for lat, lon in (p.split(",") for p in text.split())]
    except ValueError:
        raise ToolError("unreadable polygon")
    if len(pairs) < 4:
        raise ToolError("a polygon needs at least 4 points")
    return make_valid(Polygon(pairs))


def _parse_cap(xml_text: str, url: str) -> dict:
    """One CAP file → one warning (a dict). Only the first <info> block is used (JMD sends one)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise ToolError("the CAP file is not valid XML")

    def text(element, name):
        return (element.findtext(f"cap:{name}", namespaces=CAP) or "").strip()

    info = root.find("cap:info", CAP)
    if info is None:
        raise ToolError("CAP file without an <info> block")
    areas = info.findall("cap:area", CAP)
    sent = _time(text(root, "sent"))
    starts = _time(text(info, "onset") or text(info, "effective")) or sent
    if starts is None:
        raise ToolError("CAP file with no time at all")
    expires = _time(text(info, "expires"))
    return {
        "id": text(root, "identifier"),
        "status": text(root, "status"),                 # Actual, Exercise, Test, ...
        "msg_type": text(root, "msgType"),              # Alert, Update (replaces an older one), Cancel
        "references": text(root, "references").split(), # each "sender,identifier,sent" of an older alert
        "language": text(info, "language"),
        "title": text(info, "headline") or text(info, "event"),
        "event": text(info, "event"),
        "text": text(info, "description"),
        "instruction": text(info, "instruction"),
        "severity": text(info, "severity"),             # Minor, Moderate, Severe, Extreme, Unknown
        "urgency": text(info, "urgency"),               # Immediate, Expected, Future, Past, Unknown
        "certainty": text(info, "certainty"),           # Observed, Likely, Possible, Unlikely, Unknown
        "area_text": " / ".join(text(a, "areaDesc") for a in areas if text(a, "areaDesc")),
        "issued_at": sent,
        "starts_at": starts,
        "expires_at": expires,
        "expiry_assumed": expires is None,
        "polygons": [_polygon(p.text) for a in areas for p in a.findall("cap:polygon", CAP) if p.text],
        "cap_url": url,
    }


def _cap(url: str) -> dict:
    if not url.startswith(CAP_FILES_START):
        raise ToolError("link outside JMD's CAP folders, not opened")
    if url not in _cap_cache:
        _cap_cache[url] = _parse_cap(http_text("GET", url), url)
    return _cap_cache[url]


@tool("jmd warnings (cap feeds)")
def official_warnings(points=None, start: str | None = None, end: str | None = None) -> dict:
    """The official JMD warnings in force at any moment between start and end (ISO times; default: now).
    With points [(lat, lon), ...]: also says, for each warning, whether its area covers any of them."""
    now = datetime.now(AMMAN)
    t0 = _time(start) or now
    t1 = _time(end) or t0
    if t1 < t0:
        raise ToolError("end is before start")
    points = list(points or [])
    if len(points) > MAX_POINTS:
        raise ToolError(f"too many points ({len(points)}), the limit is {MAX_POINTS}")
    for lat, lon in points:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ToolError(f"impossible coordinate ({lat}, {lon})")

    # 1. Read both feeds and every recent CAP file. One feed down is OK (we say so); both down is a failure.
    alerts, problems, feeds_read = [], [], []
    for lang, url in FEEDS.items():
        try:
            items = _feed_items(http_text("GET", url))
            feeds_read.append(lang)
        except ToolError as e:
            problems.append(f"{lang} feed: {e}")
            continue
        for link, published in items:
            if published and published < now - timedelta(days=LOOKBACK_DAYS):
                continue
            try:
                alerts.append(_cap(link))
            except ToolError as e:
                problems.append(f"{link.rsplit('/', 1)[-1]}: {e}")
    if not feeds_read:
        raise ToolError("; ".join(problems))

    # 2. Drop what doesn't count: tests/exercises, cancellations, and alerts replaced by an Update or Cancel.
    replaced = {ref.split(",")[1] for a in alerts if a["msg_type"] in ("Update", "Cancel")
                for ref in a["references"] if ref.count(",") >= 2}
    live = [a for a in alerts if a["status"] == "Actual" and a["msg_type"] != "Cancel" and a["id"] not in replaced]

    # 3. Keep the ones in force at some moment of the window [t0, t1].
    def in_force(a):
        ends = a["expires_at"] or a["starts_at"] + timedelta(hours=DEFAULT_HOURS)
        return a["starts_at"] <= t1 and ends >= t0

    point_shapes = [Point(lon, lat) for lat, lon in points]
    warnings = []
    for a in sorted(filter(in_force, live), key=lambda a: a["starts_at"]):
        if not point_shapes:
            covers = None                                  # no points asked about
        elif not a["polygons"]:
            covers = None                                  # no map area given: read area_text
        else:
            covers = any(poly.covers(p) for poly in a["polygons"] for p in point_shapes)
        warnings.append({
            **{k: a[k] for k in ("title", "event", "text", "instruction", "area_text", "language",
                                 "severity", "urgency", "certainty", "expiry_assumed", "cap_url")},
            "issued_at": _iso(a["issued_at"]),
            "starts_at": _iso(a["starts_at"]),
            "expires_at": _iso(a["expires_at"]),
            **_word_flags(" ".join([a["event"], a["title"], a["text"], a["instruction"]])),
            "covers_points": covers,
        })

    return {
        "window": {"from": _iso(t0), "to": _iso(t1)},
        "feeds_read": feeds_read,
        "problems": problems,
        "count": len(warnings),
        "any_covers_points": (any(w["covers_points"] for w in warnings) if point_shapes else None),
        "warnings": warnings,
        "feed_urls": list(FEEDS.values()),
    }
