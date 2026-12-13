"""Tests for the official warnings tool.

The offline tests feed the tool a small made-up feed (written below, clearly fake) by swapping
http_text inside the test only. The real tool never uses these: only tests do.
"""
import pytest

from app.tools import jmd
from app.tools.common import ToolError
from app.tools.jmd import _feed_items, _parse_cap, _polygon, _word_flags, official_warnings

BASE = "https://cap-sources.s3.amazonaws.com/jo-meteo-ar/"


def fake_cap(identifier, onset, expires, polygon="31.0,35.3 31.0,35.8 31.8,35.8 31.8,35.3 31.0,35.3",
             msg_type="Alert", status="Actual", references="", event="TEST flood (Moderate)"):
    refs = f"<cap:references>{references}</cap:references>" if references else ""
    poly = f"<cap:polygon>{polygon}</cap:polygon>" if polygon else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<cap:alert xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">
  <cap:identifier>{identifier}</cap:identifier><cap:sender>TEST</cap:sender>
  <cap:sent>2026-12-12T09:00:00+03:00</cap:sent><cap:status>{status}</cap:status>
  <cap:msgType>{msg_type}</cap:msgType><cap:scope>Public</cap:scope>{refs}
  <cap:info>
    <cap:language>ar</cap:language><cap:category>Met</cap:category><cap:event>{event}</cap:event>
    <cap:urgency>Expected</cap:urgency><cap:severity>Moderate</cap:severity><cap:certainty>Likely</cap:certainty>
    <cap:onset>{onset}</cap:onset><cap:expires>{expires}</cap:expires>
    <cap:headline>TEST headline</cap:headline><cap:description>TEST: risk of floods in valleys</cap:description>
    <cap:instruction>TEST: stay away from wadis</cap:instruction>
    <cap:area><cap:areaDesc>TEST area</cap:areaDesc>{poly}</cap:area>
  </cap:info>
</cap:alert>"""


def fake_feed(names):
    items = "".join(f"<item><title>t</title><link>{BASE}{n}</link>"
                    f"<pubDate>Sat, 12 Dec 2026 06:00:00 +0000</pubDate></item>" for n in names)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>TEST</title>{items}</channel></rss>'


@pytest.fixture
def fake_service(monkeypatch):
    """Swap the internet for a dict {url: text}. A url not in the dict behaves like a dead server."""
    pages = {}

    def fake_http_text(method, url, **kwargs):
        if url not in pages:
            raise ToolError("HTTP 503")
        return pages[url]

    monkeypatch.setattr(jmd, "http_text", fake_http_text)
    monkeypatch.setattr(jmd, "_cap_cache", {})
    return pages


def test_polygon_turns_lat_lon_pairs_into_a_shape():
    poly = _polygon("31.0,35.3 31.0,35.8 31.8,35.8 31.8,35.3 31.0,35.3")
    assert poly.bounds == (35.3, 31.0, 35.8, 31.8)        # shapely: (min lon, min lat, max lon, max lat)
    with pytest.raises(ToolError):
        _polygon("31.0,35.3 31.0,35.8")


def test_parse_cap_reads_the_fields_and_both_time_styles():
    a = _parse_cap(fake_cap("A1", "2026-12-12T12:00:00+00:00", "2026-12-13T00:00:00-00:00"), BASE + "a.xml")
    assert a["title"] == "TEST headline" and a["severity"] == "Moderate" and a["area_text"] == "TEST area"
    assert a["starts_at"].isoformat() == "2026-12-12T12:00:00+00:00"
    assert a["expires_at"].isoformat() == "2026-12-13T00:00:00+00:00"
    assert len(a["polygons"]) == 1


def test_word_flags_catch_flood_and_rain_words_in_both_languages():
    assert _word_flags("امطار غزيرة") == {"mentions_flood": False, "mentions_rain": True}
    assert _word_flags("عواصف رعدية وغبار") == {"mentions_flood": False, "mentions_rain": True}
    assert _word_flags("خطر تشكل السيول في الأودية") == {"mentions_flood": True, "mentions_rain": False}
    assert _word_flags("Heavy rain, be aware of floods") == {"mentions_flood": True, "mentions_rain": True}
    assert _word_flags("ضباب و انجماد و صقيع") == {"mentions_flood": False, "mentions_rain": False}
    assert _word_flags("برد شديد") == {"mentions_flood": False, "mentions_rain": False}   # cold, not hail


def test_feed_items_reads_links_and_dates():
    [(link, published)] = _feed_items(fake_feed(["a.xml"]))
    assert link == BASE + "a.xml" and published.year == 2026


def test_window_area_cancel_and_one_feed_down(fake_service):
    fake_service[jmd.FEEDS["ar"]] = fake_feed(["a.xml", "b.xml", "c.xml", "d.xml"])   # the en feed is "down"
    fake_service[BASE + "a.xml"] = fake_cap("A", "2026-12-12T09:00:00+00:00", "2026-12-12T21:00:00+00:00")
    fake_service[BASE + "b.xml"] = fake_cap("B", "2026-12-12T09:00:00+00:00", "2026-12-12T21:00:00+00:00")
    fake_service[BASE + "c.xml"] = fake_cap("C", "2026-12-12T09:00:00+00:00", "2026-12-12T21:00:00+00:00",
                                            msg_type="Cancel", references="TEST,B,2026-12-12T09:00:00+03:00")
    fake_service[BASE + "d.xml"] = fake_cap("D", "2026-12-14T09:00:00+00:00", "2026-12-14T21:00:00+00:00")

    dead_sea, aqaba = (31.45, 35.55), (29.53, 35.00)
    r = official_warnings(points=[dead_sea, aqaba], start="2026-12-12T14:00:00+03:00", end="2026-12-12T18:00:00+03:00")
    assert r["ok"] is True, r
    d = r["data"]
    assert d["feeds_read"] == ["ar"] and any("en feed" in p for p in d["problems"])
    assert [w["cap_url"] for w in d["warnings"]] == [BASE + "a.xml"]   # B cancelled by C, D is two days later
    [w] = d["warnings"]
    assert w["covers_points"] is True and d["any_covers_points"] is True   # the Dead Sea point is inside
    assert w["mentions_flood"] is True

    only_aqaba = official_warnings(points=[aqaba], start="2026-12-12T14:00:00+03:00")
    assert only_aqaba["data"]["warnings"][0]["covers_points"] is False


def test_both_feeds_down_is_ok_false(fake_service):
    r = official_warnings()
    assert r["ok"] is False and "ar feed" in r["error"] and "en feed" in r["error"]


def test_bad_input_without_internet():
    assert official_warnings(points=[(95, 35)])["ok"] is False
    assert official_warnings(start="2026-12-12T18:00", end="2026-12-12T10:00")["ok"] is False


@pytest.mark.live
def test_real_jmd_feeds_answer():
    r = official_warnings(start="2026-12-01T00:00:00+03:00", end="2026-12-31T23:59:00+03:00")
    assert r["ok"] is True, r
    d = r["data"]
    print(f"\nfeeds read: {d['feeds_read']}, problems: {d['problems']}, warnings in December: {d['count']}")
    for w in d["warnings"]:
        print(f"  [{w['language']}] {w['starts_at']} → {w['expires_at']} | {w['severity']} | "
              f"{w['title']} | {w['area_text']} | flood words: {w['mentions_flood']} | rain words: {w['mentions_rain']}")
    for w in d["warnings"]:
        assert w["title"] and w["starts_at"] and w["cap_url"].startswith(jmd.CAP_FILES_START)
