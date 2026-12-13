"""One-time setup: allow our app to SEND email from the team Gmail (Gmail API), and save the
permission (a "refresh token") straight into .env, so it is never printed or copied around.

Run from the backend folder, after GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET are in .env:
    python scripts/gmail_authorize.py

What happens:
1. It prints a Google link. Open it in your browser, signed in to the TEAM Gmail.
2. Google asks "allow Flood-Guardian to send email on your behalf?" You allow it.
3. Google sends your browser back to http://localhost:8765 - this script is listening there,
   catches the one-time code, swaps it for the refresh token, and writes it into .env.

The app gets ONE permission only: send email (gmail.send). It cannot read the inbox.
Run it again whenever the token expires (in "Testing" mode Google expires it after 7 days).
"""
import http.server
import secrets
import sys
import urllib.parse
from pathlib import Path

import requests

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app import config  # noqa: E402

ENV_FILE = config.ROOT / ".env"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
PORT = 8765
REDIRECT_URI = f"http://localhost:{PORT}"


def wait_for_code(expected_state: str) -> str:
    """Listen on localhost:8765 until Google sends the browser back with ?code=... (or an error)."""
    result = {}

    class Catch(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in query or "error" in query:
                result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Done. You can close this tab and go back to the terminal.</h2>".encode())

        def log_message(self, *args):          # keep the terminal quiet
            pass

    with http.server.HTTPServer(("0.0.0.0", PORT), Catch) as server:
        while not result:
            server.handle_request()
    if "error" in result:
        raise SystemExit(f"Google said: {result['error']}")
    if result.get("state") != expected_state:       # protects against a link that didn't come from us
        raise SystemExit("The answer didn't match this run (state mismatch). Run the script again.")
    return result["code"]


def save_to_env(name: str, value: str) -> None:
    """Replace the line NAME=... in .env, or add it at the end."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if not line.startswith(f"{name}=")] + [f"{name}={value}"]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    client_id, client_secret = config.get("GMAIL_CLIENT_ID").strip(), config.get("GMAIL_CLIENT_SECRET").strip()
    if not client_id or not client_secret:
        raise SystemExit("Put GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET in .env first.")

    state = secrets.token_urlsafe(16)
    link = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": SCOPE,
        "access_type": "offline",     # ask for a refresh token, not just a 1-hour pass
        "prompt": "consent",          # always ask, so Google always gives a new refresh token
        "state": state,
    })
    print("\n1. Open this link in your browser, signed in to the TEAM Gmail:\n")
    print(link)
    print(f"\n2. Allow it. (Waiting on {REDIRECT_URI} ...)")
    code = wait_for_code(state)

    answer = requests.post("https://oauth2.googleapis.com/token", timeout=20, data={
        "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": REDIRECT_URI, "grant_type": "authorization_code"}).json()
    if "refresh_token" not in answer:
        raise SystemExit(f"No refresh token came back: {answer.get('error')} {answer.get('error_description', '')}")
    if SCOPE not in answer.get("scope", ""):
        raise SystemExit("The 'send email' permission was not granted. Run again and tick it.")
    save_to_env("GMAIL_REFRESH_TOKEN", answer["refresh_token"])
    print("\n3. Done: GMAIL_REFRESH_TOKEN saved in .env (not printed, on purpose).")


if __name__ == "__main__":
    main()
