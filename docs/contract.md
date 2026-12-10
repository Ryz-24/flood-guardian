# Contract

The shapes every part of the project agrees on, so all three of us can build at the same time.

**Status:** draft by Ruba. Sondos and Hadeel: read it, comment on the pull request, approve.
**Changing it:** only through a pull request that edits this file and that all three approve.

---

## 1. Conventions

| Thing | Rule |
| --- | --- |
| Coordinates in Python | `(lat, lon)` tuples, in that order. Example: `(31.6247, 35.5900)` |
| Coordinates in GeoJSON | `[lon, lat]`. GeoJSON's own rule; careful, it's the opposite order |
| Times | ISO 8601 with the Amman offset: `"2026-12-12T16:00:00+03:00"` |
| Time zone | `Asia/Amman` everywhere |
| Distances / heights | metres (`_m`), kilometres (`_km`) |
| Rain | millimetres (`_mm`) |
| Durations | minutes (`_min`) |
| Language | Code and keys in English; text shown to users in Arabic |

---

## 2. Tool results: the envelope

**Ruba writes the tools. Sondos's agent calls them.**

Every tool returns a plain Python `dict` in one of two shapes:

```json
{"ok": true,  "source": "open-meteo forecast", "fetched_at": "2026-12-12T10:02:11+03:00", "data": { }}
{"ok": false, "source": "jmd warnings",        "fetched_at": "2026-12-12T10:02:21+03:00", "error": "timeout after 10 s"}
```

- A tool **never raises an exception** to the agent. Every failure comes back as `ok: false` with a short readable `error`.
- `source` names the real service the data came from. It is shown in the event log, which is our proof that the calls are real.
- When the offline backup cache is on (`OFFLINE_CACHE=1`) and a result comes from it, the envelope also has `"cached": true` and `"cached_at": "..."`.

---

## 3. The tools

All live in `backend/app/tools/`. Inputs are Python values; the table shows what goes in `data` when `ok` is true.

| Function | Service | `data` when ok |
| --- | --- | --- |
| `geocode(place: str)` | Nominatim (OSM) | `lat`, `lon`, `name`, `country_code` |
| `waterways_near(points, radius_m=150)` | Overpass (OSM) | `points`: list of `{lat, lon, in_wadi: bool, waterway_name, distance_m}` |
| `road_crossings(line)` | Overpass (OSM) | `crossings`: list of `{lat, lon, waterway_name, kind}`; `kind` is `bridge`, `ford` or `unknown` |
| `upstream_basin(lat, lon)` | HydroBASINS (file in the repo) | `basin_id`, `area_km2`, `polygon` (GeoJSON), `sample_points`: list of `(lat, lon)` |
| `rain_forecast(points, start, end)` | Open-Meteo forecast | `hourly`: list of `{time, mm}` (mean over the points), `max_3h_mm`, `max_6h_mm`, `total_mm` |
| `rain_ensemble(points, start, end, threshold_3h_mm)` | Open-Meteo ensemble | `members`, `share_above` (0 to 1), `median_max_3h_mm` |
| `rain_history(points, day)` | Open-Meteo archive | same as `rain_forecast`, for a past day (the 2018 replay) |
| `elevation(points)` | Open-Meteo elevation | `elevations_m`: list, same order as `points` |
| `official_warnings()` | Jordan Meteorological Department website | `warnings`: list of `{title, text, area_text, issued_at}`, `page_url` |
| `road_routes(origin, dest, alternatives=3)` | OpenRouteService (driving) | `routes`: list of `{id, duration_min, distance_km, line}` (`line` is GeoJSON) |
| `find_exit(lat, lon, min_climb_m=15)` | Open-Meteo elevation + OpenRouteService (walking) | `exit_lat`, `exit_lon`, `climb_m`, `walk_min`, `route` (GeoJSON) |

Helpers that are **not** tool calls (no outside service, no envelope):

| Function | Returns |
| --- | --- |
| `maps_link(origin, dest, waypoints=[])` | A Google Maps link (`str`) that opens the route ready to drive |

---

## 4. The actions

All live in `backend/app/actions/`. Written by Ruba, called by Sondos's agent **only after the human approves**.

| Function | Does | Returns |
| --- | --- | --- |
| `make_briefing_pdf(briefing: dict)` | Builds the PDF briefing | path of the PDF file |
| `send_email(to, subject, html, attachments=[])` | Sends through the team Gmail | envelope; `data` has `to`, `subject` |
| `db.add_event(run_id, event)` | Saves one event | — |
| `db.save_decision(run_id, decision)` | Saves the human's decision | — |

**`briefing` dict** (Sondos fills it, Ruba's template shows it):

```json
{
  "trip": {"title": "Wadi Bin Hammad", "date": "2026-12-12", "start": "09:00", "end": "15:00", "group_size": 18, "group_type": "school"},
  "level": 3,
  "reasons": ["Official warning for the area", "24 mm expected over the upstream basin in 3 hours"],
  "basin": {"area_km2": 312},
  "chosen_option": {"id": "delay", "label": "Same place on Saturday", "level": 1, "extra_min": 0},
  "exits": [{"segment": 2, "name": "North terrace", "climb_m": 22, "walk_min": 6, "maps_link": "https://..."}],
  "emergency_card": {"where": "...", "people": "18 (16 children)", "what": "...", "heading_to": "North terrace"},
  "decided_by": "leader@example.com",
  "decided_at": "2026-12-10T21:30:00+03:00",
  "sources": ["open-meteo forecast 2026-12-10T21:28", "jmd warnings 2026-12-10T21:28"]
}
```

---

## 5. The API

**Sondos writes it. Hadeel's pages call it.**

| Method and path | Body | Returns |
| --- | --- | --- |
| `POST /api/trips` | `goal`, `start_point?`, `route?`, `departure?`, `leader_email`, `backup_email?`, `group_type?` | `{run_id}` |
| `GET /api/runs/{id}` | — | the run object (below) |
| `POST /api/runs/{id}/decision` | `option_id`, `message?` | `{status}` |
| `POST /api/runs/{id}/location` | `lat`, `lon`, `source` (`gps` or `manual`) | `{ok}` |
| `POST /api/runs/{id}/test-warning` | `text` | `{ok}` (labelled **TEST INPUT** everywhere it shows) |
| `GET /api/runs/{id}/briefing.pdf` | — | the PDF |
| `GET /api/log` | — | every trip with level, decision, who, when |
| `GET /ack/{token}` | — | the "تم الاستلام" page (link inside alert emails) |
| `GET /precheck/{token}/{go,delay,cancel}` | — | the buttons in the pre-departure email |

**Statuses**, in order: `understanding` → `planning` → `running_tools` → `awaiting_approval` → `acting` → `scheduled` → `monitoring` → `done`. Any step can end in `error`.

**The run object** (`GET /api/runs/{id}`):

```json
{
  "run_id": "r_8f2c",
  "status": "awaiting_approval",
  "trip": { },
  "plan": [{"step": 1, "tool": "geocode", "why": "Find where the wadi is"}],
  "events": [
    {"seq": 1, "at": "2026-12-10T21:28:01+03:00", "kind": "tool_call", "title": "rain_forecast", "detail": "21 points over the basin", "tool": "rain_forecast", "ms": 1180}
  ],
  "risk": {"level": 3, "reasons": ["..."], "numbers": {"max_3h_mm": 24, "area_km2": 312}},
  "proposal": {"options": [{"id": "delay", "label": "...", "level": 1, "extra_min": 0, "why": "..."}], "message": "...", "recipients": ["..."]},
  "map": {"route": {}, "wadi_segments": {}, "basins": {}, "exits": {}, "alt_routes": {}}
}
```

Every value under `map` is GeoJSON, so Hadeel can hand it straight to the map library.

**Event kinds:** `plan`, `tool_call`, `tool_result`, `risk`, `approval`, `action`, `monitor`, `error`.

---

## 6. Open questions

- [ ] Sondos: does the agent need anything else from the tools?
- [ ] Hadeel: is the run object enough to draw every screen?
- [ ] All: polling every 1.5 s for the live page. Fine for now?
