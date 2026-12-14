# Putting the app online (Render + Neon)

The app runs as ONE container on a free Render web service, built from the `Dockerfile` in this repo:
the server (FastAPI) also serves the built web pages, so there is a single address,
e.g. `https://flood-guardian.onrender.com`. The data lives in a free Neon Postgres database, so nothing
is lost when the service restarts or sleeps. (Hugging Face Docker Spaces now need a paid plan.)

## What happens in the build (`Dockerfile`)
1. The web pages are built (`npm ci`, `npm run build`).
2. The Python packages, the PDF libraries and the Noto Arabic fonts are installed.
3. HydroSHEDS files are downloaded from the official site, cut to Jordan by `scripts/prepare_basins.py`,
   and the big files are deleted (we never re-share HydroSHEDS data).
4. The server starts on the port Render gives (`$PORT`), with the trip monitor inside it.

## Settings on Render (Web Service → Environment)
Never in git. Render keeps them private. Copy the values from `.env`.

| Name | Value |
| --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS` | as in `.env` (check models with `scripts/try_gemini.py`) |
| `ORS_API_KEY`, `NOMINATIM_USER_AGENT` | as in `.env` |
| `EMAIL_FROM`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` | as in `.env` |
| `DATABASE_URL` | Neon connection string (connection pooling OFF) |
| `APP_BASE_URL`, `FRONTEND_URL` | the service's address, e.g. `https://flood-guardian.onrender.com` |
| `DEMO_CLOCK` | `1` for the competition demo (monitoring 30× faster), `0` for real time |

## Updating the online version
`git push` to the branch the service follows: Render builds and restarts by itself (Events tab).

## Good to know
- A free Render service sleeps after 15 minutes without visits, and the monitor stops while it sleeps.
  A free cron-job.org job opens `/health` every 10 minutes to keep it awake (within the 750 free hours a month).
  A run page that is open also keeps it awake (it asks the server every 5 seconds while a trip is watched).
- Render's disk is wiped on every restart: briefing PDFs are made again from the database when asked for.
- The Gmail refresh token (Testing mode) lasts 7 days: run `scripts/gmail_authorize.py` again on a
  computer when it expires, and paste the new token into Render's `GMAIL_REFRESH_TOKEN`.
