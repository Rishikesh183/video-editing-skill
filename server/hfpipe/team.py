"""Editors who help the creator: each has a private token for this server only, and sees only their own jobs.

Editors never start an AI call. What they ask for waits on the job (`Job.request`) until the creator taps Start AI.

    uv run --project server python -m hfpipe.team add Ravi      # new editor, or a new link for an existing one
    uv run --project server python -m hfpipe.team list
    uv run --project server python -m hfpipe.team remove Ravi   # works at once, no restart
"""

import argparse
import hashlib
import hmac
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

from . import config
from .models import now


def _path() -> Path:
    return config.DATA / "team.json"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def members() -> dict[str, dict[str, str]]:
    """name -> {hash, added}. Only the token's hash is kept: a lost link is replaced, never looked up."""
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _write(team: dict[str, dict[str, str]]) -> None:
    _path().parent.mkdir(parents=True, exist_ok=True)
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(team, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_path())


def _known(name: str) -> str | None:
    return next((n for n in members() if n.casefold() == name.strip().casefold()), None)


def add(name: str) -> tuple[str, str]:
    """(name, token). Adding someone again gives them a new token and cancels the old one; their jobs stay theirs."""
    name = " ".join(name.split())
    if not re.fullmatch(r"[\w .-]{1,30}", name):
        raise ValueError("Use a name of 1 to 30 letters, digits or spaces.")
    name = _known(name) or name
    token = secrets.token_urlsafe(32)
    _write({**members(), name: {"hash": _digest(token), "added": now()}})
    return name, token


def remove(name: str) -> bool:
    known = _known(name)
    if known is None:
        return False
    _write({n: m for n, m in members().items() if n != known})
    return True


def find(token: str) -> str | None:
    if not token:
        return None
    digest = _digest(token)
    return next((n for n, m in members().items() if hmac.compare_digest(m["hash"], digest)), None)


def invite(server: str, name: str, token: str) -> str:
    """The token sits after '#', so browsers never send it to any server or log it."""
    return f"{server.rstrip('/')}/join#n={quote(name)}&t={token}"


def server_address() -> str:
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
    return "https://" + json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")


def main() -> None:
    parser = argparse.ArgumentParser(prog="team", description="Editors who may use this graphics server")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("add", "remove"):
        p = sub.add_parser(action)
        p.add_argument("name", nargs="+")
        if action == "add":
            p.add_argument("--server", default="", help="https address; empty = this PC's Tailscale address")
    sub.add_parser("list")
    args = parser.parse_args()
    if args.action == "list":
        for name, m in members().items():
            print(f"{name}  (added {m['added'][:10]})")
        if not members():
            print("No editors yet. Add one: team add Ravi")
        return
    name = " ".join(args.name)
    if args.action == "remove":
        print(f"{name} can no longer use this server." if remove(name) else f"No editor called {name}.")
        return
    try:
        server = args.server or server_address()
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        raise SystemExit("Could not read this PC's Tailscale address. Start Tailscale, or pass --server https://...") from None
    try:
        name, token = add(name)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    print(f"\nInvite for {name}. Send it only to them; it works like a password:\n\n{invite(server, name, token)}\n")


if __name__ == "__main__":
    main()
