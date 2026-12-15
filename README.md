# Flash-Flood Trip Guardian

An AI agent that checks a planned trip in Jordan against the rain falling over the **upstream basin** of each wadi near the route, and against official warnings. It recommends go / change / stop, waits for a person to decide, sends the briefing, then keeps watching the trip until it is over.

RoboCraft 2.0.0 · Track 05 (Emergency & Crisis Management)

**Try it online:** https://flood-guardian.onrender.com
(free hosting: the first visit after a quiet spell can take about a minute to wake up)

> **New to the project?** Start with the [team setup guide](docs/setup.md).

## Why
Flash floods in Jordan's wadis often start with rain that falls **far away**, upstream, while the sky over the trip is clear. A weather app for the trip's own location misses this. The agent looks at all the land that drains into the trip area.

## What the agent does
1. **Understands the trip**: the destination (a name, or a pin on the map), the start point (a name or the phone's GPS), the departure time and the group.
2. **Plans and calls real tools**: roads first (the driving time gives the arrival time), then the other tools in parallel.
3. **Judges the risk with AI** (Gemini), from the evidence only: level 1 low, 2 medium, 3 high. If the evidence is missing, conflicting, or the AI is unavailable, it gives **level 0 and the reason**, never a guess. It never says a trip is "safe".
4. **Waits for a person**: the trip leader chooses an option (go, another route, delay, cancel…). Nothing is sent before that.
5. **Acts**: a PDF briefing (Arabic) by email to the leader and the backup contact.
6. **Monitors**: a check every day before the trip, a go/delay/cancel check 3 hours before departure, then a check every 30 minutes during the trip. Alerts need a "received" click, or they go to the backup contact after 5 minutes. Monitoring ends by location (the group reached the destination and then left) or at a time limit, with an email.

## Tools (all real services, no fixed answers)
| Tool | Service | Used for |
| --- | --- | --- |
| `geocode` | Nominatim (OpenStreetMap) | Place name → coordinates |
| `road_routes` | openrouteservice | Driving routes, time, road–wadi crossings |
| `upstream_basin` | HydroSHEDS (HydroBASINS, HydroRIVERS) | The land that drains into the trip area |
| `rain_forecast`, `rain_ensemble`, `rain_history`, `elevation` | Open-Meteo | Rain over the basin, spread of an ensemble of forecasts, past rain, heights |
| backups for rain, weather page and heights | MET Norway, OpenTopoData | Used only when Open-Meteo refuses (marked "backup" in the results) |
| `official_warnings` | Jordan Meteorological Department CAP warnings | Official rain and flood warnings |
| `waterways_near` | Overpass (OpenStreetMap) | Is a trip point in or next to a wadi? |
| `find_exit` | Open-Meteo / OpenTopoData heights | The nearest higher ground to climb to |
| AI decision | Google Gemini | Risk level and reasons, from the tool results |
| Email | Gmail API | Briefings, alerts, end-of-trip messages |

Fake results exist **only** in `backend/tests/`.

## Run it locally
Backend (needs Python 3.12):
```bash
cd backend
python3 -m venv ~/.venvs/flood && source ~/.venvs/flood/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example ../.env          # then fill in your own keys (never commit .env)
python scripts/prepare_basins.py    # once: makes the Jordan map file from HydroSHEDS (see docs/setup.md)
uvicorn app.main:app --reload       # http://localhost:8000
```
Next time, only activate the environment first:
```bash
source ~/.venvs/flood/bin/activate
```
Web pages (needs Node 22), in a second terminal:
```bash
cd frontend
npm ci
npm run dev                         # http://localhost:5173
```
Tests:
```bash
cd backend
pytest -m "not live" -q             # offline tests, no internet needed
pytest -m live -q                   # a few checks against the real services
```

**Demo mode:** `DEMO_CLOCK=1` in `.env` makes monitoring run 30 times faster and allows the team to add a test warning. Every test warning and its emails are marked **[TEST INPUT]**. Online it is set to 1 only for the live check.

## Project structure
| Folder | What it holds |
| --- | --- |
| `backend/app/agent` | The agent: understanding, planning, AI decision, approval pause, monitoring |
| `backend/app/risk` | Rain maths shown next to the decision |
| `backend/app/tools` | Calls to the outside services |
| `backend/app/actions` | PDF briefing and email |
| `backend/scripts` | One-off jobs: map file, Gmail sign-in, Gemini check |
| `backend/tests` | Tests (the only place with fake service answers) |
| `frontend` | The web app (React), Arabic and English |
| `docs` | [Data statement](docs/data-statement.md), [contract](docs/contract.md), [setup](docs/setup.md), [deployment](docs/deploy.md) |
| `Dockerfile` | One image with the server and the web pages, used for the online version |

## Data and privacy
See the [data statement](docs/data-statement.md): every data source with its license, what the app stores, and what is sent to the AI (never names, emails or the GPS start point).
