"""The briefing PDF: one or two pages that record the decision the human approved.

It shows: the trip, the risk level and why, the option chosen, the high-ground exits,
who decided and when, and which sources the agent used.
The agent fills the `briefing` dict (shape in docs/contract.md, section 4); this file only shows it.

Built with WeasyPrint: we write an HTML page (Arabic, right-to-left) and WeasyPrint prints it to PDF.
Safety: every value is escaped before it goes into the HTML (a trip title could contain "<..."),
and WeasyPrint is not allowed to fetch ANY file or web address while printing.
"""
from __future__ import annotations

import html
import secrets
from datetime import datetime
from pathlib import Path

from weasyprint import HTML

from app.tools.common import AMMAN, ToolError, tool

BACKEND = Path(__file__).resolve().parents[2]
OUTPUT_DIR = BACKEND / "output" / "briefings"      # backend/output/ is in .gitignore

# The words shown next to each level number: the same 0-3 scale as the agent's risk code.
# 0 means the agent did not have enough information to judge. Change them here only.
# We never call any level "safe" (آمن): nobody can promise that.
LEVEL_LABELS = {0: "معلومات غير كافية", 1: "منخفض", 2: "متوسط", 3: "مرتفع"}
LEVEL_COLOURS = {0: "#616161", 1: "#2e7d32", 2: "#ef6c00", 3: "#c62828"}


def _e(value) -> str:
    """Escape any value for HTML (None becomes a dash)."""
    return "—" if value is None or value == "" else html.escape(str(value))


def _ltr(value) -> str:
    """Dates, times and emails inside Arabic text: keep them left-to-right, or "2026-12-12"
    can show as "12-12-2026"."""
    return f'<bdi dir="ltr">{_e(value)}</bdi>'


def _level(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return '<span class="level" style="background:#616161">غير معروف</span>'
    label = LEVEL_LABELS.get(n, "")
    colour = LEVEL_COLOURS.get(n, "#616161")
    return f'<span class="level" style="background:{colour}">المستوى {n}{" · " + label if label else ""}</span>'


def _link(url, text) -> str:
    """Only real web links become clickable (no 'javascript:' or local files)."""
    if isinstance(url, str) and url.startswith("https://"):
        return f'<a href="{html.escape(url, quote=True)}">{_e(text)}</a>'
    return "—"


def _time(value) -> str:
    try:
        return _ltr(datetime.fromisoformat(str(value)).astimezone(AMMAN).strftime("%Y-%m-%d %H:%M"))
    except ValueError:
        return _ltr(value)


def _no_fetching(url, *args, **kwargs):
    raise ValueError(f"fetching is disabled in briefing PDFs: {url[:60]}")


CSS = """
@page { size: A4; margin: 16mm 15mm 18mm;
        @bottom-center { content: "Flood-Guardian · visionZ — صفحة " counter(page) " من " counter(pages);
                         font-family: "Noto Naskh Arabic", "Noto Sans", sans-serif;
                         font-size: 8.5pt; color: #666; } }
body { font-family: "Noto Naskh Arabic", "Noto Sans Arabic", "Noto Sans", sans-serif;
       font-size: 11pt; line-height: 1.55; color: #1a1a1a; }
h1 { font-size: 17pt; margin: 0 0 2mm; }
h2 { font-size: 12.5pt; margin: 6mm 0 2mm; padding-bottom: 1mm; border-bottom: 1.5px solid #1565c0; color: #0d47a1; }
.sub { color: #555; margin: 0 0 4mm; }
.level { color: #fff; padding: 1mm 3mm; border-radius: 2mm; font-weight: bold; }
table { width: 100%; border-collapse: collapse; margin-top: 1mm; }
th, td { border: 1px solid #ccc; padding: 1.5mm 2mm; text-align: right; vertical-align: top; }
th { background: #eef3fb; }
.facts td:first-child { width: 32%; background: #f7f9fc; font-weight: bold; }
.ltr { direction: ltr; unicode-bidi: embed; }
.note { margin-top: 6mm; font-size: 9.5pt; color: #444; border-top: 1px solid #ccc; padding-top: 2mm; }
a { color: #1565c0; }
"""


def _html(b: dict) -> str:
    trip = b.get("trip") or {}
    choice = b.get("chosen_option") or {}
    reasons = "".join(f"<li>{_e(r)}</li>" for r in b.get("reasons") or []) or "<li>—</li>"
    exits = "".join(
        f"<tr><td>{_e(x.get('segment'))}</td><td>{_e(x.get('name'))}</td><td>{_e(x.get('climb_m'))} م</td>"
        f"<td>{_e(x.get('walk_min'))} دقيقة</td><td>{_link(x.get('maps_link'), 'افتح في خرائط Google')}</td></tr>"
        for x in b.get("exits") or [])
    exits_html = (f"<table><tr><th>المقطع</th><th>المكان المرتفع</th><th>الصعود</th><th>المشي</th><th>الطريق</th></tr>{exits}</table>"
                  if exits else "<p>لا توجد مخارج محسوبة لهذه الرحلة.</p>")
    sources = "".join(f'<li class="ltr">{_e(s)}</li>' for s in b.get("sources") or []) or "<li>—</li>"
    basin = (b.get("basin") or {}).get("area_km2")

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>ملخص قرار الرحلة</h1>
<p class="sub">{_e(trip.get('title'))} · {_ltr(trip.get('date'))} · من {_ltr(trip.get('start'))} إلى {_ltr(trip.get('end'))}</p>

<table class="facts">
  <tr><td>تقييم الخطر قبل القرار</td><td>{_level(b.get('level'))}</td></tr>
  <tr><td>المجموعة</td><td>{_e(trip.get('group_size'))} شخص ({_e(trip.get('group_type'))})</td></tr>
  <tr><td>مساحة الأرض التي تصب مياهها في المكان</td><td>{_e(basin)} كم²</td></tr>
</table>

<h2>لماذا هذا التقييم</h2>
<ul>{reasons}</ul>

<h2>القرار المعتمد</h2>
<table class="facts">
  <tr><td>الخيار</td><td>{_e(choice.get('label'))}</td></tr>
  <tr><td>التقييم المتوقع بعد هذا الخيار</td><td>{_level(choice.get('level'))}</td></tr>
  <tr><td>وقت إضافي</td><td>{_e(choice.get('extra_min'))} دقيقة</td></tr>
  <tr><td>اعتمده</td><td>{_ltr(b.get('decided_by'))}</td></tr>
  <tr><td>وقت الاعتماد</td><td>{_time(b.get('decided_at'))}</td></tr>
</table>

<h2>أقرب الأماكن المرتفعة</h2>
{exits_html}

<h2>المصادر التي استُخدمت</h2>
<ul>{sources}</ul>

<p class="note">هذا الملخص يساعد على اتخاذ القرار ولا يضمن السلامة. اتبعوا دائماً تعليمات دائرة الأرصاد الجوية
والدفاع المدني، ولا تعبروا مجرى سيل فيه ماء. أُنشئ في {_ltr(datetime.now(AMMAN).strftime("%Y-%m-%d %H:%M"))} بتوقيت عمّان.</p>
</body></html>"""


@tool("weasyprint (local)")
def make_briefing_pdf(briefing: dict, out_dir: Path | None = None) -> dict:
    """Build the briefing PDF and return where it was saved."""
    if not isinstance(briefing, dict) or not briefing.get("trip"):
        raise ToolError("the briefing needs at least a 'trip'")
    folder = Path(out_dir) if out_dir else OUTPUT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(AMMAN).strftime("%Y%m%d-%H%M%S")
    path = folder / f"briefing-{stamp}-{secrets.token_hex(3)}.pdf"   # random part: two PDFs never clash

    document = HTML(string=_html(briefing), url_fetcher=_no_fetching).render()
    document.write_pdf(path)
    return {"path": str(path), "pages": len(document.pages), "bytes": path.stat().st_size}
