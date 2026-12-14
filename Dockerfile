# The whole app in one container. The host (Render) reads this file, builds the container on its own
# computers and runs it. Secrets (keys, database address) are NOT in here: they are set in the host's
# settings and arrive as environment variables when the container runs. See docs/deploy.md.

# ---- 1. The web pages (React) ------------------------------------------------------------------
FROM node:22-bookworm-slim AS pages
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Empty VITE_API_URL: the pages ask the same address they were opened from (the server serves both).
ENV VITE_API_URL=""
RUN npm run build

# ---- 2. The server (Python) --------------------------------------------------------------------
FROM python:3.12-slim-bookworm

# WeasyPrint (the PDF) needs Pango and HarfBuzz; the PDF is written in the Noto Arabic fonts.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*

# The app runs as an ordinary user (not root): give it a home and the app folder.
RUN useradd -m -u 1000 user
WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# The Jordan map file (HydroSHEDS, Lehner & Grill 2013, https://www.hydrosheds.org) is NOT built here:
# HydroSHEDS refuses downloads from cloud servers, and its license restricts re-sharing. The server
# fetches the team's own copy from a private repo when it starts (backend/app/map_data.py).
COPY backend/app ./app
COPY backend/scripts ./scripts

# The pages built in step 1, served by the same server (backend/app/main.py looks for ./static).
COPY --from=pages /app/frontend/dist ./static

RUN mkdir -p output data/processed && chown -R user:user /app
USER user
ENV HOME=/home/user PYTHONUNBUFFERED=1

# The host says which port to listen on in $PORT (Render: 10000); 7860 if it says nothing.
EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
