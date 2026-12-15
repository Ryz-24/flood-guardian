# Putting the app online (Render + Neon)

The app runs as ONE container on a free Render web service, built from the `Dockerfile` in this repo:
the server (FastAPI) also serves the built web pages, so there is a single address,
e.g. `https://flood-guardian-9pq4.onrender.com`. The data lives in a free Neon Postgres database, so nothing
is lost when the service restarts or sleeps. (Hugging Face Docker Spaces now need a paid plan.)

## What happens in the build (`Dockerfile`)
1. The web pages are built (`npm ci`, `npm run build`).
2. The Python packages, the PDF libraries and the Noto Arabic fonts are installed.
3. The server starts on the port Render gives (`$PORT`), with the trip monitor inside it.
   When it starts, it fetches the Jordan map file (see below) if it is missing.

## The Jordan map file
`backend/data/processed/jordan_hydro.gpkg` (6 MB) is cut from HydroSHEDS by `scripts/prepare_basins.py`
on our own computers. It can't be made on Render (HydroSHEDS answers 403 to cloud servers), and its
license restricts re-sharing, so it is never in this public repo. It lives in the team's **private**
repo `flood-guardian-data`; the server downloads it at startup (`backend/app/map_data.py`) with a
read-only token. Check `https://…onrender.com/health`: `"map_data": true` means it is there.

## Settings on Render (Web Service → Environment)
Never in git. Render keeps them private. Copy the values from `.env`.

| Name | Value |
| --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS` | as in `.env` (check models with `scripts/try_gemini.py`) |
| `ORS_API_KEY`, `NOMINATIM_USER_AGENT` | as in `.env` |
| `EMAIL_FROM`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` | as in `.env` |
| `DATABASE_URL` | Neon connection string (connection pooling OFF) |
| `MAP_DATA_URL` | `https://api.github.com/repos/<OWNER>/flood-guardian-data/contents/jordan_hydro.gpkg` (`<OWNER>`: the GitHub account that owns the private data repo) |
| `MAP_DATA_TOKEN` | a fine-grained GitHub token: only that repo, Contents read-only |
| `APP_BASE_URL`, `FRONTEND_URL` | the service's address, e.g. `https://flood-guardian-9pq4.onrender.com` |
| `DEMO_CLOCK` | `1` for the competition demo (monitoring 30× faster), `0` for real time |

## Updating the online version
`git push` to the branch the service follows: Render builds and restarts by itself (Events tab).

## Weather from a shared address
Open-Meteo's free limit is per internet address, and Render's free servers share theirs, so online it often
answers "HTTP 429". Then the rain forecast and the Weather page come from MET Norway, and the heights for
high ground from OpenTopoData (`backend/app/tools/weather_backup.py`); the timeline says "from the backup
weather service". There is no backup for the ensemble (optional) or for past days (`rain_history`):
replays of past floods work on our computers, and may answer "could not get the rain" online.

## Good to know
- A free Render service sleeps after 15 minutes without visits, and the monitor stops while it sleeps.
  A free cron-job.org job opens `/health` every 10 minutes to keep it awake (within the 750 free hours a month).
  A run page that is open also keeps it awake (it asks the server every 5 seconds while a trip is watched).
- Render's disk is wiped on every restart: briefing PDFs are made again from the database when asked for.
- The Gmail refresh token (Testing mode) lasts 7 days: run `scripts/gmail_authorize.py` again on a
  computer when it expires, and paste the new token into Render's `GMAIL_REFRESH_TOKEN`.
