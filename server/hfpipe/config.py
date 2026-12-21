"""Paths and tool locations. Every value can be overridden with an environment variable."""

import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("HF_ROOT", Path(__file__).resolve().parents[2]))


def _load_env_file(path: Path) -> None:
    """KEY=VALUE lines from .env (no quotes needed). Real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(ROOT / ".env")
DATA = Path(os.environ.get("HF_DATA", ROOT / "data"))
TEMPLATES = Path(os.environ.get("HF_TEMPLATES", ROOT / "templates"))
PLANNER_DIR = ROOT / "planner"

JOBS = DATA / "jobs"
USAGE_DB = DATA / "usage.db"
RENDER_CACHE = DATA / "render-cache"

HYPERFRAMES_VERSION = os.environ.get("HF_HYPERFRAMES_VERSION", "0.9.20")
# The creator prefers better edits over saving tokens: the strongest model, thinking hard. A plan on Opus at high effort
# costs several times a Sonnet plan; Sonnet takes over if Opus is overloaded or not on the plan.
PLANNER_MODEL = os.environ.get("HF_PLANNER_MODEL", "opus")
PLANNER_EFFORT = os.environ.get("HF_PLANNER_EFFORT", "high")  # low, medium, high, xhigh, max
FALLBACK_MODEL = os.environ.get("HF_FALLBACK_MODEL", "sonnet")


def thinking() -> list[str]:
    """claude -p flags for how hard the planner, writer and reviewer think."""
    flags = ["--effort", PLANNER_EFFORT]
    if FALLBACK_MODEL and FALLBACK_MODEL != PLANNER_MODEL:
        flags += ["--fallback-model", FALLBACK_MODEL]
    return flags
VOICE_MODEL = os.environ.get("HF_VOICE_MODEL", PLANNER_MODEL)  # plans and writes the scenes of voice videos
# YouTube/Instagram title + description: a short writing job, Sonnet is plenty (well under 1% of the 5-hour limit).
SEO_MODEL = os.environ.get("HF_SEO_MODEL", "sonnet")
SEO_EFFORT = os.environ.get("HF_SEO_EFFORT", "medium")
# Photo posts: Claude only fills ~15 short fields; layout is code and edits are local, so low effort is enough.
PHOTO_EFFORT = os.environ.get("HF_PHOTO_EFFORT", "low")
PLANNER_PROVIDER = os.environ.get("HF_PLANNER_PROVIDER", "claude")  # default when the app does not choose
PROVIDERS = ("claude", "codex")
CODEX_BIN = os.environ.get("HF_CODEX_BIN", "codex")
CODEX_MODEL = os.environ.get("HF_CODEX_MODEL", "gpt-6-sol")  # a slug your ChatGPT login offers in Codex
CODEX_EFFORT = os.environ.get("HF_CODEX_EFFORT", "high")
# Optional Firebase mirror of the usage log (service-account JSON); empty = local SQLite only.
FIREBASE_CREDENTIALS = os.environ.get("HF_FIREBASE_CREDENTIALS", "")
FIREBASE_COLLECTION = os.environ.get("HF_FIREBASE_COLLECTION", "hf_usage")
API_TOKEN = os.environ.get("HF_API_TOKEN", "")

_validator_name = "cutagent-validator.bat" if sys.platform == "win32" else "cutagent-validator"
VALIDATOR = Path(
    os.environ.get("HF_VALIDATOR", ROOT / "validator" / "build" / "install" / "cutagent-validator" / "bin" / _validator_name)
)


def tool(name: str) -> str:
    """Resolve an executable on PATH (handles .cmd/.exe shims on Windows)."""
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} not found on PATH")
    return found


CLAUDE_BIN = os.environ.get("HF_CLAUDE_BIN", "claude")


SAFETY_STOP = "safeguards flagged"  # Claude Code's message when a model's safety filter blocks the request


def on_fallback_model(cmd: list[str]) -> list[str]:
    """The same claude -p call on the fallback model (Sonnet), without a --fallback-model of its own."""
    out, i = [], 0
    while i < len(cmd):
        if cmd[i] == "--fallback-model":
            i += 2
            continue
        if cmd[i] == "--model":
            out += ["--model", FALLBACK_MODEL]
            i += 2
            continue
        out.append(cmd[i])
        i += 1
    return out


def run_claude_cli(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    """Runs claude -p. If the model's safety filter blocks a normal cricket request (Opus flagged a Tilak Varma plan
    as "reasoning_extraction" on 2026-11-23 and the job failed), the call runs once more on the fallback model:
    `--fallback-model` only covers overload, not these stops."""
    proc = subprocess.run(cmd, **kw)
    blocked = SAFETY_STOP in (proc.stdout or "") + (proc.stderr or "")
    model = cmd[cmd.index("--model") + 1] if "--model" in cmd else ""
    if blocked and FALLBACK_MODEL and model != FALLBACK_MODEL:
        logging.getLogger("hfpipe").warning("%s safety filter stopped the call; retrying on %s", model, FALLBACK_MODEL)
        proc = subprocess.run(on_fallback_model(cmd), **kw)
    return proc


def claude_executable() -> str:
    """The real Claude Code binary. npm's claude.cmd shim runs through cmd.exe, which cuts
    multi-line arguments (the system prompt) at the first newline, so bypass it."""
    # Claude Code auto-updates itself; for about a minute its npm shim is missing (a job failed that way on
    # 2026-11-10). Wait for the update to finish instead of failing the job.
    for _ in range(18):
        if shutil.which(CLAUDE_BIN):
            break
        time.sleep(5)
    found = tool(CLAUDE_BIN)
    if found.lower().endswith((".cmd", ".bat")):
        exe = Path(found).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if exe.exists():
            return str(exe)
        raise RuntimeError(f"{found} is a cmd shim and claude.exe was not found next to it; set HF_CLAUDE_BIN")
    return found

# Default for legacy Claude clients. An explicit visual_review query parameter wins.
AUTO_REVIEW = os.environ.get("HF_AUTO_REVIEW", "0") == "1"
# The creator keeps talking in a circle inside rendered graphic scenes (the striver look): in a free corner, or
# beside the graphic shrunk into a card. A scene opts out with data {"presenter": false}.
PRESENTER = os.environ.get("HF_PRESENTER", "1") == "1"
