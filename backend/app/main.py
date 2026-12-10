"""Placeholder app so hosting can be set up early. Member A replaces this with the real API."""
from fastapi import FastAPI

app = FastAPI(title="Flash-Flood Trip Guardian")


@app.get("/health")
def health():
    return {"status": "ok"}
