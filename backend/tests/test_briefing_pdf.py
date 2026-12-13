"""Tests for the briefing PDF. The example briefing is made up (the contract's example):
no real people. Nothing leaves the computer: the PDF is written to a temporary folder."""
from app.actions.briefing_pdf import _html, _level, _link, make_briefing_pdf

EXAMPLE = {
    "trip": {"title": "Wadi Bin Hammad", "date": "2026-12-12", "start": "09:00", "end": "15:00",
             "group_size": 18, "group_type": "school"},
    "level": 3,
    "reasons": ["Official warning for the area", "24 mm expected over the upstream basin in 3 hours"],
    "basin": {"area_km2": 312},
    "chosen_option": {"id": "delay", "label": "Same place on Saturday", "level": 1, "extra_min": 0},
    "exits": [{"segment": 2, "name": "North terrace", "climb_m": 22, "walk_min": 6,
               "maps_link": "https://www.google.com/maps/dir/?api=1&destination=31.2,35.6"}],
    "emergency_card": {"where": "Wadi Bin Hammad, 2 km from the entrance", "people": "18 (16 children)",
                       "what": "water rising in the wadi", "heading_to": "North terrace"},
    "decided_by": "leader@example.com",
    "decided_at": "2026-12-10T21:30:00+03:00",
    "sources": ["open-meteo forecast 2026-12-10T21:28", "jmd warnings 2026-12-10T21:28"],
}


def test_levels_show_number_and_words_and_never_safe():
    assert "المستوى 3" in _level(3) and "مرتفع" in _level(3)
    assert "المستوى 0" in _level(0) and "معلومات غير كافية" in _level(0)   # 0 = not enough information
    assert "شديد" not in _level(4)                                          # there is no level 4
    assert "غير معروف" in _level(None)
    assert "آمن" not in _html(EXAMPLE)


def test_text_from_the_trip_is_escaped():
    evil = dict(EXAMPLE, trip=dict(EXAMPLE["trip"], title="<img src='file:///etc/passwd'>"))
    page = _html(evil)
    assert "<img" not in page and "&lt;img" in page


def test_only_https_links_are_clickable():
    assert _link("https://maps.google.com/x", "go").startswith("<a ")
    assert _link("javascript:alert(1)", "go") == "—"
    assert _link("file:///etc/passwd", "go") == "—"


def test_missing_parts_do_not_crash():
    page = _html({"trip": {"title": "Test"}})
    assert "لا توجد مخارج محسوبة" in page


def test_pdf_is_made(tmp_path):
    r = make_briefing_pdf(EXAMPLE, out_dir=tmp_path)
    assert r["ok"] is True, r
    pdf = r["data"]["path"]
    assert open(pdf, "rb").read(5) == b"%PDF-"
    assert 1 <= r["data"]["pages"] <= 3
    print(f"\nPDF: {pdf} ({r['data']['pages']} page(s), {r['data']['bytes']} bytes)")


def test_no_trip_gives_ok_false(tmp_path):
    assert make_briefing_pdf({}, out_dir=tmp_path)["ok"] is False
