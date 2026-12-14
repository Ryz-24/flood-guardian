# Putting the app online (Hugging Face Space + Neon database)

The app runs as ONE container on a free Hugging Face Space: the server (FastAPI) also serves the built
web pages, so there is a single address, e.g. `https://NAME-flood-guardian.hf.space`.
The data lives in a free Neon Postgres database, so nothing is lost when the Space restarts or sleeps.

## What happens in the build (`Dockerfile`)
1. The web pages are built (`npm ci`, `npm run build`).
2. The Python packages, the PDF libraries and the Noto Arabic fonts are installed.
3. HydroSHEDS files are downloaded from the official site, cut to Jordan by `scripts/prepare_basins.py`,
   and the big files are deleted (we never re-share HydroSHEDS data).
4. The server starts on port 7860 (`uvicorn app.main:app`), with the trip monitor inside it.

## Secrets and settings (Space → Settings → Variables and secrets)
Never in git, never in the upload. Set them in the Space, then **Restart** the Space.

| Name | Secret? | Value |
| --- | --- | --- |
| `GEMINI_API_KEY` | secret | the Gemini key |
| `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS` | variable | as in `.env` (check with `scripts/try_gemini.py`) |
| `ORS_API_KEY` | secret | OpenRouteService key |
| `NOMINATIM_USER_AGENT` | secret | as in `.env` (it contains a contact email) |
| `EMAIL_FROM`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` | secret | as in `.env` |
| `DATABASE_URL` | secret | Neon connection string (connection pooling OFF) |
| `APP_BASE_URL`, `FRONTEND_URL` | variable | the Space's address, e.g. `https://NAME-flood-guardian.hf.space` |
| `DEMO_CLOCK` | variable | `1` for the competition demo (monitoring 30× faster), `0` for real time |

## Updating the online version
From `backend/`, with the venv on: `python scripts/deploy_space.py NAME/flood-guardian`.
It uploads only the files the build needs, in one commit, and stops if a file looks like it holds a key.

## Good to know
- A free Space sleeps after about 2 days without visits; the first visit wakes it (takes a minute).
  While it sleeps, the monitor does not run.
- The Gmail refresh token (Testing mode) lasts 7 days: run `scripts/gmail_authorize.py` again on a
  computer when it expires, and paste the new token into the Space's secret.
