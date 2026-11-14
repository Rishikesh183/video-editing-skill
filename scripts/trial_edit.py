"""Trial edit: a clip of an old job through the real pipeline (Claude plans, server renders and exports), then a
preview MP4 and frames to judge it. Spends real plan usage.

uv run --project server python scripts/trial_edit.py <job_id> <start_s> <end_s> [--style s] [--ratio 9:16] [--tighten]
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from fastapi.testclient import TestClient  # noqa: E402

from hfpipe import config, store  # noqa: E402
from hfpipe.api import app  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("job")
parser.add_argument("start", type=float)
parser.add_argument("end", type=float)
parser.add_argument("--style", default="")
parser.add_argument("--ratio", default="9:16")
parser.add_argument("--tighten", action="store_true")
parser.add_argument("--resume", default="", help="an existing trial job id: skip creating and planning")
args = parser.parse_args()

client = TestClient(app)
out = config.DATA / "trials"
out.mkdir(parents=True, exist_ok=True)


def wait(job_id: str, busy: str) -> dict:
    while True:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] != busy:
            return job
        print(f"  {busy}... {len(job['renders'])} renders", flush=True)
        time.sleep(15)


def srt_time(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


if args.resume:
    job = client.get(f"/jobs/{args.resume}").json()
else:
    src = store.load(args.job)
    video = store.job_dir(args.job) / src.video.file
    clip = out / f"{args.job}-{args.start:g}-{args.end:g}.mp4"
    subprocess.run([config.tool("ffmpeg"), "-v", "error", "-y", "-ss", str(args.start), "-i", str(video), "-t",
                    str(args.end - args.start), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", str(clip)], check=True)
    cues = [c for c in src.captions if args.start <= c.start < args.end]
    srt = "\n".join(f"{i + 1}\n{srt_time(c.start - args.start)} --> {srt_time(min(c.end, args.end) - args.start)}\n{c.text}\n"
                    for i, c in enumerate(cues))
    with clip.open("rb") as v:
        r = client.post("/jobs", files={"video": (clip.name, v, "video/mp4"), "captions": ("c.srt", srt.encode("utf-8"))},
                        data={"ratios": args.ratio, "auto_plan": "true", "provider": "claude", "tighten": str(args.tighten).lower(),
                              "style": args.style})
    r.raise_for_status()
    job = r.json()
    print("trial job", job["id"], flush=True)
    job = wait(job["id"], "planning")
    if job["status"] != "planned":
        sys.exit(f"planning failed: {job['error']}")
print(json.dumps(job["plan"], indent=1, ensure_ascii=False)[:6000])
print("missing photos:", job["missing_assets"], flush=True)
client.post(f"/jobs/{job['id']}/render").raise_for_status()
job = wait(job["id"], "rendering")
print("status", job["status"], "error", job["error"] or "-")
for rr in job["renders"]:
    print(f"  {rr['scene_id']:14} {rr['ratio']:5} {rr['status']:7} {rr['detail'][:100]}")
print("exports:", job["exports"])
for rel in job["exports"].values() if isinstance(job["exports"], dict) else job["exports"]:
    bundle = store.job_dir(job["id"]) / rel
    prev = out / f"{job['id']}.mp4"
    subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "preview_edit.py"), str(bundle), "-o", str(prev), "--captions"], check=True)
    print("preview", prev)
