"""Put the app online: upload this project to our Hugging Face Space, which then builds and runs it.

Once, in the backend folder (with the venv on):
    pip install huggingface_hub
    hf auth login          # paste a WRITE token from https://huggingface.co/settings/tokens
                           # (it is saved in your home folder, never in this project)
Each time you want the online version updated:
    python scripts/deploy_space.py YOUR-HF-NAME/flood-guardian

What it uploads: only what the build needs (Dockerfile, backend code, frontend code), in ONE commit, plus
the Space's own README (the settings Hugging Face needs). Never .env, the local database, data or outputs.
It stops if any file looks like it holds a key. The keys go in the Space's settings → Secrets, by hand.
"""
import re
import sys
from pathlib import Path

from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi

ROOT = Path(__file__).resolve().parents[2]                     # the project folder
SEND = ["Dockerfile", ".dockerignore", "backend/requirements.txt", "backend/app", "backend/scripts", "frontend"]
SKIP_PARTS = {"__pycache__", "node_modules", "dist", ".pytest_cache", "output", "data"}
SKIP_NAMES = re.compile(r"(^\.env$|\.env$|\.db$|\.sqlite$|\.pyc$)")
LOOKS_LIKE_A_KEY = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|GOCSPX-[0-9A-Za-z_\-]{20,}|1//0[0-9A-Za-z_\-]{30,}|hf_[A-Za-z0-9]{30,}")

SPACE_README = """---
title: Flash-Flood Trip Guardian
emoji: 🌊
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Flash-Flood Trip Guardian (team visionZ, RoboCraft 2.0.0)

An AI agent that checks a planned trip in Jordan against the rain over the land that drains into the wadi
and against official warnings, waits for the trip leader's decision, then watches the trip.
Code and documentation: see the team's GitHub repository.

Map data: HydroSHEDS (Lehner & Grill 2013, https://www.hydrosheds.org), downloaded during the build.
"""


def files_to_send() -> list[Path]:
    found = []
    for item in SEND:
        path = ROOT / item
        candidates = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        for p in candidates:
            rel = p.relative_to(ROOT)
            if SKIP_PARTS & set(rel.parts) or SKIP_NAMES.search(p.name):
                continue
            found.append(rel)
    return sorted(found)


def main() -> None:
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        sys.exit("Usage: python scripts/deploy_space.py YOUR-HF-NAME/flood-guardian")
    space = sys.argv[1]
    files = files_to_send()

    for rel in files:                                           # last line of defence against leaking a key
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if LOOKS_LIKE_A_KEY.search(text):
            sys.exit(f"STOPPED: {rel} contains something that looks like a key. Remove it, then try again.")

    api = HfApi()
    api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)
    sending = {rel.as_posix() for rel in files} | {"README.md"}
    old = [f for f in api.list_repo_files(space, repo_type="space") if f not in sending and f != ".gitattributes"]
    operations = [CommitOperationAdd(path_in_repo=rel.as_posix(), path_or_fileobj=str(ROOT / rel)) for rel in files]
    operations.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=SPACE_README.encode("utf-8")))
    operations += [CommitOperationDelete(path_in_repo=f) for f in old]   # files we removed from the project
    print(f"Uploading {len(files)} files to {space} (and removing {len(old)} old ones)...")
    api.create_commit(space, repo_type="space", operations=operations, commit_message="Update the app")
    owner, name = space.split("/")
    print(f"Done. Hugging Face is now building it (watch the 'Logs' tab):\n  https://huggingface.co/spaces/{space}\n"
          f"When it says Running, the app is at:\n  https://{owner.lower()}-{name.lower().replace('_', '-').replace('.', '-')}.hf.space")


if __name__ == "__main__":
    main()
