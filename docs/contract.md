# Contract (version 2.1, 14 Dec 2026)

The shapes every part of the project agrees on, so the backend and the web pages fit together.
Version 2 describes what the code **really does now** (version 1 was the plan before the code existed). Version 2.1 adds the English copies (`_en` fields).

**Backend:** two team members. **Web pages:** one team member.
**Changing it:** edit this file in the same commit as the code that changes, and tell the team.

---

## 1. Conventions

| Thing | Rule |
| --- | --- |
| Coordinates in Python | `(lat, lon)` tuples, in that order. Example: `(31.6247, 35.5900)` |
| Coordinates in JSON bodies | `[lat, lon]` lists (e.g. `destination_point`) |
| Coordinates in GeoJSON | `[lon, lat]`. GeoJSON's own rule; careful, it's the opposite order |
| Times | ISO 8601 with the Amman offset: `"2026-12-17T09:00:00+03:00"` |
| Time zone | `Asia/Amman` everywhere |
| Distances / heights | metres (`_m`), kilometres (`_km`) |
| Rain | millimetres (`_mm`) |
| Durations | minutes (`_min`), hours (`_h`) |
| Language | Code and keys in English; text shown to users in Arabic |
| The word "safe" | Never shown for any level, route or place (in any language) |

---

## 2. Risk levels

| Level | Arabic shown | Meaning |
| --- | --- | --- |
| `0` | معلومات غير كافية | not enough information to judge (a critical tool failed, trip details missing, or the AI could not answer). **Never** "low", **never** permission to go |
| `1` | منخفض | low |
| `2` | متوسط | medium |
| `3` | مرتفع | high |

The level is chosen by the AI (Google Gemini) from the tool evidence. The numbers shown next to it come from the tools, never from the AI.
Only trip facts go to the AI (places, times, group size and type, notes): **never names or email addresses** (Gemini free tier).

---

## 3. Tool results: the envelope

Every tool returns a plain Python `dict` in one of two shapes:

```json
{"ok": true,  "source": "open-meteo forecast", "fetched_at": "2026-12-12T10:02:11+03:00", "data": { }}
{"ok": false, "source": "jmd warnings (cap feeds)", "fetched_at": "2026-12-12T10:02:21+03:00", "error": "timeout after 10 s"}
```

- A tool **never raises an exception**. Every failure is `ok: false` with a short readable `error`.
- `source` names the real service. It appears in the timeline: our proof that the calls are real.
- Fake data exists **only** in `backend/tests/` (and in `frontend/src/mocks` in development mode).

---

## 4. The tools (`backend/app/tools/`)

| Function | Service | `data` when ok |
| --- | --- | --- |
| `geocode(place)` | Nominatim (OSM), Jordan only | `lat`, `lon`, `name`, `full_name`, `kind`, `country_code`, `candidates` (up to 4 more, same fields) |
| `road_routes(origin, dest, alternatives=3)` | OpenRouteService (driving) | `count`, `note`, `dropped_duplicates`, `routes`: list of `{id, duration_min, distance_km, line}` fastest first (`line` is GeoJSON). Alternatives only for trips up to 100 km |
| `road_crossings(line)` | Overpass (OSM); backup: HydroRIVERS (local file) | `answered_by`, `note`, `route_km`, `count`, `crossings`: list of `{lat, lon, km_from_start, waterway_name, waterway_type, intermittent, upland_km2, kind}`; `kind` is `bridge`, `ford` or `unknown` (always `unknown` from the backup) |
| `waterways_near(points, radius_m=150)` | Overpass (OSM); backup: HydroRIVERS | `answered_by`, `note`, `radius_m`, `any_in_wadi`, `points`: list of `{lat, lon, in_wadi, distance_m, waterway_name, waterway_type, intermittent, upland_km2}` |
| `upstream_basin(lat, lon, samples=20)` | HydroBASINS level 12 (local file) | `basin_id`, `pieces`, `area_km2`, `hydrobasins_up_area_km2`, `bounds` `[w, s, e, n]`, `sample_points`: list of `[lat, lon]`, `outline` (GeoJSON) |
| `rain_forecast(points, start, end)` | Open-Meteo forecast (up to 15 days ahead); backup when it refuses: MET Norway (about 9 days ahead) | `hourly`: list of `{time, mm}` (mean over the points), `max_3h_mm`, `max_6h_mm`, `total_mm`, `points`; from the backup also `answered_by`, `note` (and `source` = `met.no locationforecast (backup)`) |
| `rain_history(points, day)` | Open-Meteo archive (past days) | same as `rain_forecast` (used for replays, e.g. 25 Oct 2018) |
| `rain_ensemble(points, start, end, threshold_3h_mm=10)` | Open-Meteo ensemble (up to 7 days ahead) | `members`, `threshold_3h_mm`, `share_above` (0 to 1), `median_max_3h_mm`, `highest_max_3h_mm` |
| `elevation(points)` | Open-Meteo elevation; backup: OpenTopoData SRTM 90 m | `elevations_m`: list, same order as `points` |
| `official_warnings(points=None, start=None, end=None)` | Jordan Meteorological Department, CAP feeds (Arabic + English) | `window`, `feeds_read`, `problems`, `count`, `any_covers_points`, `feed_urls`, `warnings`: list of `{title, event, text, instruction, area_text, language, severity, urgency, certainty, issued_at, starts_at, expires_at, expiry_assumed, mentions_flood, mentions_rain, covers_points, cap_url}` |
| `find_exit(lat, lon, min_climb_m=15)` | Open-Meteo elevation + Overpass + OpenRouteService (walking) | `found`; when found: `exit_lat`, `exit_lon`, `climb_m`, `spot_elevation_m`, `distance_m`, `walk_min`, `slope_percent`, `steep`, `route` (GeoJSON), `route_source`, `wadi_crossing_check`, `candidates_across_wadi`, `candidates_too_steep`, `heights_from` (which height source answered), `maps_link` (a Google Maps **pin** on the high ground, from `pin_link`: there is no road or trail to give directions on), `note`. Never offers a point across a wadi |

The two local files come from HydroSHEDS: `backend/data/processed/jordan_hydro.gpkg`, made by
`python scripts/prepare_basins.py` (never committed; rebuilt from the downloads).

Helpers that are **not** tool calls (no outside service, no envelope):

| Function | Returns |
| --- | --- |
| `maps_link(origin, dest, waypoints=(), mode="driving")` | A Google Maps directions link (`str`); `mode` is `driving` or `walking`; at most 3 waypoints |
| `pin_link(point)` | A Google Maps link that opens a pin on one spot (`str`) |
| `latlon_points(line)` | A GeoJSON LineString as a list of `(lat, lon)`, the order `road_crossings` wants |

---

## 5. The agent (`backend/app/agent/`)

| Function | Does |
| --- | --- |
| `loop.start_run(trip_id, kind="plan")` | Creates the run at once (status `understanding`) and returns its `run_id` |
| `loop.run_agent(run_id)` | The whole run in the background: plan, every tool in order, the AI decision, then `awaiting_approval`. Never raises: a bug ends as status `error`, logged |
| `decision.decide_risk(trip, tool_results)` | Gemini chooses the level; returns `{level, reasons, reasons_en, numbers}` (+ `problem` if the AI failed: then level 0) |
| `act.act_on_decision(run_id, decision)` | After the human chooses: save the decision, make the PDF, email it, move the run on |

`tool_results` is a dict `{name: envelope}`. Tools that run once per route add the route id:
`"road_crossings:r1"`, `"road_crossings:r2"`. Past days use `rain_history` but are stored under `"rain_forecast"`.

---

## 6. The actions (`backend/app/actions/`) and the database (`backend/app/db.py`)

| Function | Does | Returns |
| --- | --- | --- |
| `make_briefing_pdf(briefing, out_dir=None)` | The Arabic PDF that records the decision | envelope; `data`: `path`, `pages`, `bytes` |
| `send_email(to, subject, html, attachments=None)` | Sends from the team Gmail through the Gmail API (HTTPS; never resent automatically) | envelope; `data`: `to`, `subject`, `gmail_id`, `attachments` |
| `db.create_trip`, `get_trip` | trips | |
| `db.save_run`, `get_run`, `set_status`, `runs_with_status` | runs (the run object, with its events) | |
| `db.add_event(run_id, event)` | appends to the timeline (`seq` and `at` filled in) | the saved event |
| `db.save_decision(run_id, decision)`, `last_decision`, `decision_log` | the human approval record | |
| `db.new_token(run_id, kind)`, `use_token(token, kind)` | one-time secrets inside email links | |

**`briefing` dict** (filled by `act.briefing_for`, shown by the PDF):

```json
{
  "trip": {"title": "Wadi Mujib", "date": "2026-12-17", "start": "09:00", "end": "14:00", "group_size": 18, "group_type": "school"},
  "level": 2,
  "reasons": ["يوجد تحذير رسمي ساري المفعول يشمل المنطقة"],
  "basin": {"area_km2": 4530.3},
  "chosen_option": {"id": "change_route", "label": "اختيار طريق بديل", "level": null, "extra_min": 0},
  "exits": [{"segment": 1, "name": "أقرب مكان مرتفع", "climb_m": 18.0, "walk_min": 5, "maps_link": "https://..."}],
  "decided_by": "leader@example.com",
  "decided_at": "2026-12-14T21:30:00+03:00",
  "sources": ["open-meteo forecast 2026-12-14T21:28", "jmd warnings (cap feeds) 2026-12-14T21:28"]
}
```

---

## 7. The API (`backend/app/main.py`)

Try every route in the browser: run `uvicorn app.main:app --reload` in `backend/`, then open `http://localhost:8000/docs`.

| Method and path | Body | Returns | State |
| --- | --- | --- | --- |
| `GET /health` | — | `{status: "ok"}` | ✅ |
| `POST /api/trips` | see **Trip body** | `{run_id, trip_id}` at once; the agent then works in the background | ✅ |
| `GET /api/runs/{id}` | — | the run object (below) | ✅ |
| `POST /api/runs/{id}/decision` | see **Decision body** | `{status: "acting", then, next_run_id}` | ✅ |
| `GET /api/runs/{id}/briefing.pdf` | — | the PDF (404 until a decision is made) | ✅ |
| `GET /api/place?q=` | — | `{name, lat, lon}` of a typed place (for the form's map; 404 if not found) | ✅ |
| `GET /api/log` | — | every run: `run_id`, `trip_id`, `kind`, `status`, `created_at`, `risk_level`, `goal`, `departure`, `decision`, `decided_by` (masked, e.g. `l****r@example.com`), `decided_at` | ✅ |
| `POST /api/runs/{id}/location` | `lat`, `lon`, `source` (`gps` or `manual`) | `{ok, checked_now}`; the first location, or one 500 m or more from the last, is checked at once; otherwise the next regular check uses it | ✅ |
| `POST /api/runs/{id}/test-warning` | `text` (3–300 letters) | `{ok}`; labelled **TEST INPUT** everywhere it shows (timeline, page, email subject and text). **Only for runs watched with the demo clock** (403 otherwise); the page shows the box only then | ✅ |
| `POST /api/runs/{id}/precheck` | `choice`: `go`, `delay` or `cancel` | `{ok, then, message, message_en}` (the pre-departure answer from the page) | ✅ |
| `POST /api/runs/{id}/alerts/{n}/ack` | — | `{ok}` ("received" from the page) | ✅ |
| `POST /api/runs/{id}/keep-watching` | — | `{ok, …}`: "we are still here", only after monitoring stopped by itself (`time_limit` or `location`): 3 more hours | ✅ |
| `POST /api/runs/{id}/end-trip` | — | `{ok, message, message_en}`: "the trip is over and we left the wadi area"; status → `done`, checks and alerts stop (`monitor.ended {at, via}`) | ✅ |
| `GET /end/{token}` · `POST` the same | — | the same button inside alert emails (GET shows a button, POST records it) | ✅ |
| `GET /ack/{token}` · `POST /ack/{token}` | — | the "received" page from an alert email; GET only shows a button, POST records it | ✅ |
| `GET /precheck/{token}/{go,delay,cancel}` · `POST` the same | — | the pre-departure email buttons; GET only shows a button, POST records it | ✅ |

The email links open a page with a button instead of changing anything themselves: email programs open
links on their own to check them for viruses, and that must never count as the leader's answer.
The location, test-warning and precheck routes answer `409` unless the run is `scheduled` or `monitoring`.

Errors: `404` no such run · `409` the run is not waiting for a decision · `400` not one of the offered options ·
`422` a body field is wrong (the answer says which) · `429` too many new trips this hour (limit 30).

**Trip body** (`POST /api/trips`): `goal` (required), `leader_email` (required), and optional
`destination` (a name), `destination_point` (`[lat, lon]` pinned on the form's map; wins over `destination`,
whose text then names the place),
`start_point` (a name, or `[lat, lon]` from the phone; without it there are no routes; coordinates are never
sent to the AI), `departure` (without it: level 0),
`duration_h` (default 6), `group_size`, `group_type`, `notes` (read by the AI; no names in it, please), `backup_email`.

**Decision body** (`POST /api/runs/{id}/decision`): `option_id` (one of the run's `proposal.options[].id`),
`message?`, `new_departure` (required for `delay`: a new run checks the new time, see `next_run_id`),
`route_id` (required for `change_route`: `r1`, `r2`, …). Who decided = the trip's `leader_email`
(no sign-in: whoever has the run link acts as the leader).

**Options by level:** 0 → `retry` or `complete_information` (see causes below), `cancel` · 1 → `go`, `cancel` ·
2 → `delay`, `change_route`*, `cancel` · 3 → `cancel`, `delay`, `change_route`*.
\* `change_route` only when another road crosses **fewer** wadis than the fastest (every road's crossings are
counted in the first check; if one could not be counted, it is not offered). The option then has `routes`:
`[{id, crossings, duration_min, distance_km}]`, and `route_id` must be one of them. Its text gives the counts and
says it lowers the road's risk only, not the destination's.
**Level 0 has a `risk.cause`:** `ai_busy` (every model busy: see **AI calls** below), `ai_failed`, `missing_sources` (a critical source failed; the AI is not
asked), `ai_unsure` (the AI saw everything and could not judge) → option `retry`; `no_place` (the destination was
not found), `missing_details` → option `complete_information`. `proposal.message` explains the cause.
After the decision: `go` / `change_route` → `scheduled`; `cancel` / `delay` → `done` (a delay continues in the new run);
`retry` → `done` at once, no PDF or email, and a new run of the **same trip** (`next_run_id`, also saved in the run);
`complete_information` → `done`, no PDF or email (the page links back to the form).

**AI calls** (`agent/gemini.py`): short thinking (`thinkingLevel: low`), at most 20 s per try, tried in order on
`GEMINI_MODEL` then each of `GEMINI_FALLBACK_MODELS` (comma-separated; one model alone is tried twice, 4 s apart),
about 45 s in all. `python scripts/try_gemini.py` shows which models answer from our key right now.
**Automatic retry:** when the cause is `ai_busy` or `ai_failed`, the run keeps the tools' answers (`evidence`, never
sent by the API) and gets `auto_retry {active, tries, max: 5, every_min: 2, next_at}`. The monitor thread asks the AI
again when due (tools are not run again). An answer replaces `risk` and `proposal` (the run keeps waiting for the
leader); after 5 busy tries `active` becomes false and the leader uses `retry`. The page asks every 5 s meanwhile.
**Sources at the same time:** after the places are found, the roads (+ their wadi crossings), the wadi at the
destination, the basin + rain, the warnings and the high ground are asked in parallel; at most 2 Overpass requests at once.

**Statuses**, in order: `understanding` → `planning` → `running_tools` → `awaiting_approval` → `acting` → `scheduled` → `monitoring` → `done`. Any step can end in `error`.
**Polling:** ask `GET /api/runs/{id}` every 2 s while the status is `understanding`, `planning`, `running_tools` or `acting`,
and every 5 s while it is `scheduled` or `monitoring`.

**No trip length needed.** The agent finds the roads first; `run.window` = `{start, arrival, end, drive_min, end_rule}`:
arrival = departure + the fastest road's driving time (= departure without a start point), end = arrival + 5 h
(or departure + `duration_h` if a caller gives one). The rain and warnings are assessed for start → end, and the AI
is told `expected_arrival` and `assessed_until`. Monitoring ends at the first of: the leader's "trip over"
(`ended.via` = `page`/`email`); the shared location reached the destination (≤ 1 km, noted as `reached_at`) and later
is ≥ 3 km away (`location`); the window end (`time_limit`). The last two email the leader, and
`keep-watching` restarts monitoring with `end_override` = 3 h later.

**Monitoring** (`backend/app/agent/monitor.py`, started with the server; `MONITOR=0` in `.env` turns it off).
In trip time: a first check when the run becomes `scheduled` (the baseline) → one check a day →
the pre-departure check 3 h before departure, emailed with go / delay / cancel (skipped if the decision came
less than 3 h before) → at departure `monitoring`, a check every 30 min → at the end `done`.
A check = rain over the upstream basin (+ the group's location) and JMD warnings for the destination
(+ location), for the rest of the trip. **Worse** = a new official warning about rain or floods that covers the
trip, the heaviest 3 h of rain up by 5 mm or more, or a TEST INPUT warning. Worse → alert email to the leader
with a "received" button; no "received" after 5 real minutes (1 with the demo clock) → the same alert to
`backup_email`, once. Pre-departure `delay` → the run goes back to `awaiting_approval` with the options
`delay` and `cancel`, and the leader picks the new time on the run page.
**Demo clock** (`DEMO_CLOCK=1`): trip time runs 30× faster, starting 10 trip minutes before the
pre-departure check. Only the schedule is faster: every check asks the real services about the real trip times.

The run object gains `monitor`: `clock {speed, real_start, trip_start}`, `precheck {skipped, sent_at, answer,
answered_at}`, `baseline {max_3h_mm}`, `checks` (last 30: `at`, `trip_time`, `reason` = `first`/`daily`/`precheck`/
`monitor`/`now`, `max_3h_mm`, `warnings_here`, `worse`, `problems`), `alerts` (`n`, `at`, `test`, `lines`, `lines_en`,
`sent`, `acked_at`, `acked_by`, `escalated_at`, `escalated_to_backup`), `location`, `test_warnings`.
No email-link secrets are ever in it.

**The run object** (`GET /api/runs/{id}`):

```json
{
  "run_id": "r_8f2c91a0b3",
  "trip_id": "t_1a2b3c4d5e",
  "kind": "plan",
  "status": "awaiting_approval",
  "trip": {"goal": "...", "destination": "Wadi Mujib", "departure": "2026-12-17T09:00:00+03:00", "leader_email": "..."},
  "window": {"start": "2026-12-17T09:00+03:00", "end": "2026-12-17T15:00+03:00"},
  "plan": [{"step": 1, "tool": "geocode", "why": "تحديد مكان الوجهة على الخريطة", "why_en": "Find the destination on the map"}],
  "events": [
    {"seq": 3, "at": "2026-12-14T21:28:01+03:00", "kind": "tool_result", "title": "rain_forecast", "detail": "أقصى مطر خلال 3 ساعات 0.0 ملم، المجموع 0.0 ملم", "detail_en": "Most rain in 3 hours: 0.0 mm, total 0.0 mm", "tool": "rain_forecast", "source": "open-meteo forecast", "ok": true, "ms": 397}
  ],
  "risk": {"level": 2, "reasons": ["..."], "reasons_en": ["..."], "numbers": {"max_3h_mm": 0.0, "basin_area_km2": 4530.3, "official_warnings_covering_trip": 1}},
  "proposal": {"options": [{"id": "delay", "label": "تأجيل الرحلة", "label_en": "Delay the trip", "why": "...", "why_en": "...", "level": null, "extra_min": 0}], "message": "...", "message_en": "...", "recipients": ["..."]},
  "map": {"route": {}, "alt_routes": {}, "wadi_segments": {}, "basins": {}, "exits": {}, "places": {}},
  "briefing_pdf": "only after the decision",
  "decision": "only after the decision"
}
```

**`map`**: every value is GeoJSON (a Feature or a FeatureCollection, empty collections when missing):
`route` (the fastest road, `properties.id`), `alt_routes`, `wadi_segments` (Points where a road crosses a wadi:
`route`, `kind`, `name`, `km_from_start`), `basins` (the upstream land: `area_km2`), `exits` (a Point with
`climb_m`, `walk_min`, `steep`, `maps_link`, plus the walking line), `places` (`role`: `destination` / `start`).

**Two languages:** every text the server writes for people comes in Arabic in the field itself
(`why`, `detail`, `reasons`, `label`, `message`) and in English in the same name + `_en`. The page shows
the English copy when it is in English and falls back to the Arabic if the copy is missing (runs saved
before version 2.1). The PDF and the email stay Arabic.

**Event fields:** `seq`, `at`, `kind`, `title`, `detail` (Arabic), `detail_en` (English) and, when they apply, `tool`, `source`, `ok`, `ms`, `problem`, `option_id`.
**Event kinds:** `plan`, `tool_call`, `tool_result`, `risk`, `approval`, `action`, `monitor`, `error`.

---

## 8. Open questions

- [ ] Web pages: is the run object enough to draw every screen?
- [ ] Web pages: which page address shows a run (for the links inside emails)?
