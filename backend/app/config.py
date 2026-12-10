"""Reads settings and keys from the .env file in the project root."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]   # .../flood-guardian
load_dotenv(ROOT / ".env")


def get(name: str, default: str = "") -> str:
    """Return a setting from .env (or the environment), or `default` if it's missing."""
    return os.getenv(name, default)


def flag(name: str) -> bool:
    """True when a switch like OFFLINE_CACHE is set to 1."""
    return get(name, "0").strip() == "1"
