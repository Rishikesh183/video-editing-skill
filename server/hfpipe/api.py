"""HTTP API used by the CutAgent phone app (over LAN or Tailscale)."""

import hmac
import base64
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import config, photo, pipeline, planner, press, render, seo, store, team, usage, voice
from .media import probe, to_png
from .models import ORIENT, Job
from .plan import normalize, slug
from .srt import parse_srt

VIDEO_EXT = {".mp4", ".mov", ".m4v"}
SCREENSHOT_SIDE = 2800  # voice videos zoom right into screenshots, so they keep their detail
DASHBOARD = Path(__file__).with_name("dashboard.html")
JOIN = Path(__file__).with_name("join.html")
EDITOR_ROUTES = ("/health", "/jobs", "/styles", "/press/render")  # everything else is the creator's


def require_token(request: Request, authorization: str = Header(default="")) -> None:
    """Sets request.state.editor: "" for the creator, else the editor's name. Editors reach only their own jobs."""
    request.state.editor = ""
    path = request.url.path
    if not config.API_TOKEN or path in ("/dashboard", "/join"):  # static pages; their data calls need the token
        return
    supplied = authorization.removeprefix("Bearer ").strip()
    if hmac.compare_digest(supplied.encode(), config.API_TOKEN.encode()):
        return
    editor = team.find(supplied)
    if editor is None:
        raise HTTPException(401, "bad or missing token")
    request.state.editor = editor
    if path == "/photo/plan":
        raise HTTPException(403, "AI photo posts are for the channel owner. Start from the template instead.")
    if not any(path == p or path.startswith(p + "/") for p in EDITOR_ROUTES):
        raise HTTPException(403, "Only the channel owner can do this.")
    if "job_id" in request.path_params and _job(request.path_params["job_id"]).owner != editor:
        raise HTTPException(404, "job not found")


def _ask(job: Job, editor: str, kind: str, args: dict[str, Any]) -> dict[str, Any]:
    """An editor's AI request waits on the job. Nothing runs until the creator approves it (approve_request)."""
    job.request, job.request_note = {"kind": kind, "by": editor, "at": datetime.now(timezone.utc).isoformat(), "args": args}, ""
    return view(store.save(job))


app = FastAPI(title="hfpipe", dependencies=[Depends(require_token)])


def recover_interrupted() -> None:
    """Work runs inside this process, so a job still marked busy at start-up was cut off by a restart. Left alone it
    would stay busy forever and the app could never start it again."""
    for job in store.all_jobs():
        if job.status in ("planning", "rendering", "reviewing"):
            step = job.status
            job.status = "rendered" if job.exports else "error"
            job.error = f"Stopped while {step}: the PC server restarted. Start it again."
            store.save(job)


recover_interrupted()


def _job(job_id: str) -> Job:
    try:
        return store.load(job_id)
    except KeyError:
        raise HTTPException(404, "job not found") from None


def _editable(job: Job) -> None:
    if job.status in ("planning", "rendering", "reviewing"):
        raise HTTPException(409, f"job is {job.status}")
    if job.plan is None:
        raise HTTPException(409, "job has no plan yet")


def view(job: Job) -> dict[str, Any]:
    out = job.model_dump()
    out["visual_review_available"] = job.mode == "talking"
    assets = []
    if job.plan:
        for a in job.plan.assets_needed:
            # Every video gets fresh photos: nothing comes from earlier videos (the creator, 2026-11-14).
            ready = bool(a.file) or (job.mode != "voice" and render.photo_file(job, a.slot, fallback=False) is not None)
            assets.append({**a.model_dump(), "in_library": False, "ready": ready and a.slot not in job.withheld_photos})
    out["assets"] = assets
    out["missing_assets"] = [a["slot"] for a in assets if not a["ready"]]
    out["templates"] = ["story", "screen"] if job.mode == "voice" else sorted(set(render.available_templates()) | render.NATIVE_TEMPLATES)
    out["limits"] = usage.job_limits(job.id)
    out["seo"] = seo.load(job.id)
    out["seo_writing"] = seo.writing(job.id)
    out["seo_error"] = "" if out["seo"] or out["seo_writing"] else seo.error(job.id)
    return out


def _save_upload(upload: UploadFile, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as f:
        shutil.copyfileobj(upload.file, f, 1 << 20)
    return dest


@app.get("/health")
def health(request: Request) -> dict[str, Any]:
    return {"ok": True, "member": request.state.editor, "validator": config.VALIDATOR.exists(), "templates": render.available_templates()}


@app.post("/jobs")
def create_job(
    request: Request,
    video: UploadFile = File(...),
    captions: UploadFile = File(...),
    script: str = Form(""),
    ratios: str = Form("9:16,16:9"),
    auto_plan: bool = Form(True),
    provider: str = Form(""),
    tighten: bool = Form(False),
    style: str = Form(""),
    pace: str = Form("auto"),
    mode: str = Form("talking"),
) -> dict[str, Any]:
    is_voice = mode == "voice"
    ext = Path(video.filename or "video.mp4").suffix.lower()
    if ext not in (voice.AUDIO_EXT if is_voice else VIDEO_EXT):
        raise HTTPException(400, f"file must be one of {sorted(voice.AUDIO_EXT if is_voice else VIDEO_EXT)}")
    wanted = [r.strip() for r in ratios.split(",") if r.strip()]
    if not wanted or any(r not in ORIENT for r in wanted):
        raise HTTPException(400, "ratios must be 9:16 and/or 16:9")
    if is_voice and len(wanted) > 1:
        raise HTTPException(400, "a voice video is made for one ratio")
    cues = parse_srt(captions.file.read().decode("utf-8", errors="replace"))
    if not cues:
        raise HTTPException(400, "captions file has no SRT cues")

    job_id = store.new_id()
    jdir = store.job_dir(job_id)
    path = _save_upload(video, jdir / f"source{ext}")
    try:
        info = probe(path)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(jdir, ignore_errors=True)
        raise HTTPException(400, f"could not read video: {e}") from e
    if not info.has_audio:
        shutil.rmtree(jdir, ignore_errors=True)
        raise HTTPException(400, "video has no audio track")
    provider = provider if provider in config.PROVIDERS else config.PLANNER_PROVIDER
    if is_voice:  # scene writing and review run through Claude Code
        provider = "claude"
    job = store.save(Job(id=job_id, ratios=wanted, video=info, captions=cues, script=script, provider=provider,
                         tighten=tighten and not is_voice,
                         pace=pace if not is_voice and pace in planner.PACES else "auto",
                         style=style if style in (voice.LOOKS if is_voice else planner.styles()) else "",
                         mode="voice" if is_voice else "talking", owner=request.state.editor))  # type: ignore[arg-type]
    if auto_plan and job.owner:
        return _ask(job, job.owner, "plan", PlanRequest(provider=provider, revise=False).model_dump())
    if auto_plan:
        job = pipeline.set_status(job, "planning")
        pipeline.submit(pipeline.plan, job_id, "", True, provider)
    return view(job)


@app.get("/jobs")
def list_jobs(request: Request) -> list[dict[str, Any]]:
    editor = request.state.editor
    return [{"id": j.id, "created": j.created, "status": j.status, "duration_s": j.video.duration_us / 1e6}
            for j in store.all_jobs() if not editor or j.owner == editor]


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    return view(_job(job_id))


class PlanRequest(BaseModel):
    notes: str = ""
    fresh: bool = True  # "Re-plan" asks the planner again; False reuses a cached plan for identical inputs
    provider: str = ""  # "claude" | "codex"; empty = the job's last choice
    revise: bool = True  # update the current plan (keep what works) instead of planning from scratch
    remember: bool = False  # also save the notes as a standing preference for all future plans
    style: str | None = None  # switch the job's editing style ("" = Auto); None keeps it
    pace: str | None = None


@app.post("/jobs/{job_id}/plan")
def replan(job_id: str, body: PlanRequest, request: Request) -> dict[str, Any]:
    job = _job(job_id)
    if job.status in ("planning", "rendering"):
        raise HTTPException(409, f"job is {job.status}")
    if request.state.editor:
        if body.remember:
            raise HTTPException(403, "Only the channel owner can save preferences for all videos.")
        return _ask(job, request.state.editor, "plan", body.model_dump())
    return _plan(job, body)


def _plan(job: Job, body: PlanRequest) -> dict[str, Any]:
    job_id = job.id
    allowed = voice.LOOKS if job.mode == "voice" else set(planner.styles())
    changed = False
    if body.style is not None and (body.style == "" or body.style in allowed):
        changed = job.style != body.style
        job.style = body.style
    if job.mode != "voice" and body.pace in planner.PACES:
        changed |= job.pace != body.pace
        job.pace = body.pace
    if body.remember and body.notes.strip():
        (voice.remember if job.mode == "voice" else planner.remember)(body.notes)
    if body.provider in config.PROVIDERS and job.mode != "voice":
        job.provider = body.provider
    job = pipeline.set_status(job, "planning")
    notes = body.notes
    if changed and job.mode != "voice":
        notes += "\nAdapt the current plan to the selected style and pace, replacing incompatible templates and timings. Keep photo slots."
    pipeline.submit(pipeline.plan, job_id, notes, body.fresh, job.provider, body.revise and job.plan is not None)
    return view(job)


class ScenePatch(BaseModel):
    start: float | None = None
    end: float | None = None
    mode: str | None = None
    template: str | None = None
    data: dict[str, Any] | None = None
    approved: bool | None = None


@app.patch("/jobs/{job_id}/scenes/{scene_id}")
@app.post("/jobs/{job_id}/scenes/{scene_id}")  # Android's HttpURLConnection cannot send PATCH
def edit_scene(job_id: str, scene_id: str, patch: ScenePatch) -> dict[str, Any]:
    job = _job(job_id)
    _editable(job)
    assert job.plan is not None
    scene = next((s for s in job.plan.scenes if s.id == scene_id), None)
    if scene is None:
        raise HTTPException(404, "scene not found")
    changes = patch.model_dump(exclude_none=True)
    if "data" in changes:
        changes["data"] = {**scene.data, **changes["data"]}
        changes["needs_input"] = [k for k in scene.needs_input if k not in patch.data]  # type: ignore[operator]
    updated = scene.model_copy(update=changes)
    scenes = [updated if s.id == scene_id else s for s in job.plan.scenes]
    if job.mode == "voice":  # beats keep their timing: only the brief, images and on/off change here
        job.plan = job.plan.model_copy(update={"scenes": scenes})
        job.status = "planned"
        return view(store.save(job))
    try:
        job.plan = normalize(job.plan.model_copy(update={"scenes": scenes}), job.video.duration_us / 1e6)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    job.status = "planned"
    return view(store.save(job))


@app.post("/jobs/{job_id}/assets/{slot}")
def upload_asset(job_id: str, slot: str, photo: UploadFile = File(...)) -> dict[str, Any]:
    job = _job(job_id)
    _editable(job)
    assert job.plan is not None
    slot = slug(slot)
    entry = next((a for a in job.plan.assets_needed if a.slot == slot), None)
    if entry is None:
        raise HTTPException(404, "no such asset slot in this plan")
    # Any image the phone hands over (jpg/png/webp/avif/heic, or a download with no extension):
    # to_png reads the content, not the name.
    ext = Path(photo.filename or "").suffix.lower()[:8] or ".img"
    jdir = store.job_dir(job_id)
    with tempfile.TemporaryDirectory() as tmp:
        raw = _save_upload(photo, Path(tmp) / f"upload{ext}")
        try:
            to_png(raw, jdir / "assets" / f"{slot}.png", *([SCREENSHOT_SIDE] if job.mode == "voice" else []))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"could not read photo: {e}") from e
    entry.file = f"assets/{slot}.png"
    job.withheld_photos.pop(slot, None)
    if job.mode=="talking":
        job.review=None
    return view(store.save(job))


@app.post("/jobs/{job_id}/render")
def start_render(job_id: str, request: Request, visual_review: bool | None = None) -> dict[str, Any]:
    job = _job(job_id)
    _editable(job)
    # Talking videos render on this PC alone. Voice scenes and the visual check are written by the AI.
    if request.state.editor and (job.mode == "voice" or visual_review):
        return _ask(job, request.state.editor, "render", {"visual_review": visual_review})
    return _render(job, visual_review)


def _render(job: Job, visual_review: bool | None) -> dict[str, Any]:
    job_id = job.id
    if job.mode == "talking" and visual_review is not None:
        job.review = None
    job = pipeline.set_status(job, "rendering")
    pipeline.submit(pipeline.render_and_review, job_id, visual_review)
    return view(job)


@app.get("/jobs/{job_id}/renders/{name}")
def get_render(job_id: str, name: str) -> FileResponse:
    _job(job_id)
    path = store.job_dir(job_id) / "renders" / Path(name).name
    if not path.exists():
        raise HTTPException(404, "render not found")
    return FileResponse(path, media_type="video/mp4")


@app.get("/jobs/{job_id}/export/{orient}")
def get_export(job_id: str, orient: str) -> FileResponse:
    job = _job(job_id)
    ratio = next((r for r, o in ORIENT.items() if o == orient), None)
    rel = job.exports.get(ratio or "")
    if not rel:
        raise HTTPException(404, "no export for that orientation; render first")
    return FileResponse(store.job_dir(job_id) / rel, media_type="application/zip", filename=Path(rel).name)


@app.get("/usage")
def get_usage(job_id: str | None = None) -> dict[str, Any]:
    return usage.summary(job_id)


class ReviewRequest(BaseModel):
    fix: bool = True  # also revise + re-render once for the defects found


@app.post("/jobs/{job_id}/review")
def start_review(job_id: str, body: ReviewRequest, request: Request) -> dict[str, Any]:
    job = _job(job_id)
    if job.status in ("planning", "rendering", "reviewing"):
        raise HTTPException(409, f"job is {job.status}")
    if not job.exports:
        raise HTTPException(409, "render the graphics before reviewing")
    if request.state.editor:
        return _ask(job, request.state.editor, "review", body.model_dump())
    return _review(job, body)


def _review(job: Job, body: ReviewRequest) -> dict[str, Any]:
    job = pipeline.set_status(job, "reviewing")
    pipeline.submit(pipeline.review_job, job.id, body.fix)
    return view(job)


class SeoRequest(BaseModel):
    notes: str = ""  # e.g. "more about the auction", "shorter title"


@app.get("/jobs/{job_id}/thumbnail/{orientation}")
def get_thumbnail(job_id: str, orientation: str) -> FileResponse:
    _job(job_id)
    if orientation not in ("portrait", "landscape") or not (seo.load(job_id) or {}).get("thumbnail"):
        raise HTTPException(404, "Thumbnail not ready")
    path = store.job_dir(job_id) / f"thumbnail-{orientation}.jpg"
    if not path.is_file():
        raise HTTPException(404, "Thumbnail missing. Rewrite upload copy to rebuild it.")
    return FileResponse(path, media_type="image/jpeg", filename=path.name, headers={"Cache-Control":"no-store"})


@app.post("/photo/plan")
def plan_photo(story: str = Form(..., min_length=1, max_length=6000), fresh: bool = Form(False),
               previews: list[UploadFile] | None = File(None)):
    """Story plan with optional small photo previews. All subsequent edits stay local."""
    try:
        text = press.resolve_story(story)
        if not 8 <= len(text) <= 6000:
            raise ValueError("Paste the story or stats in 8 to 6000 characters.")
        if len(previews or []) > 3:
            raise ValueError("Choose up to three photos.")
        images = [photo.preview(item.file) for item in previews or []]
        return photo.plan(text, fresh, images)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (planner.PlannerError, OSError) as exc:
        raise HTTPException(502, "The AI could not write this post. Try again or start from the template.") from exc


@app.post("/press/render")
def render_post(request: Request, design: str = Form(..., max_length=12000), job_id: str = Form(""),
                photo: UploadFile | None = File(None)):
    """Fast, stateless proof. The same bytes become the saved image; no planner call during editing."""
    try:
        spec = press.Design.model_validate_json(design)
    except ValueError:
        raise HTTPException(422, "Check the text lengths and use up to 24 names.") from None
    try:
        pic = None
        support = []
        if photo is not None:
            if (photo.size or 0) > 16*1024*1024:
                raise ValueError("Choose a photo under 16 MB.")
            pic = press.open_photo(photo.file)
        elif job_id:
            job = _job(job_id)
            if request.state.editor and job.owner != request.state.editor:
                raise HTTPException(404, "job not found")
            cover = (seo.load(job.id) or {}).get("thumbnail") or {}
            if spec.version.startswith("cover1-"):
                if spec.version != cover.get("version"):
                    raise ValueError("This cover has been rewritten. Reopen it to edit the new photos.")
                photos = list(press.cover_photos(job,cover).values())
                if photos:
                    pic, *support = photos
            else:
                pic = press.job_photo(job, cover.get("slot"))
        return {"jpeg": base64.b64encode(press.render(spec, pic, support)).decode("ascii")}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        raise HTTPException(422, "Could not open that picture. Try a JPEG or PNG.") from None


@app.post("/jobs/{job_id}/seo")
def write_seo(job_id: str, body: SeoRequest, request: Request) -> dict[str, Any]:
    """(Re)write the YouTube/Instagram title, description and keywords in the background; the app polls."""
    job = _job(job_id)
    if not job.captions and not job.script.strip():
        raise HTTPException(409, "no captions or script to write from")
    if request.state.editor:
        return _ask(job, request.state.editor, "seo", body.model_dump())
    seo.start(job_id, body.notes, force=True)
    return view(job)


@app.get("/team/requests")
def team_requests() -> list[dict[str, Any]]:
    """What editors are waiting for, oldest first, with enough of each video for the creator to decide."""
    waiting = [j for j in store.all_jobs() if j.request]
    return [{"id": j.id, "by": j.request["by"], "kind": j.request["kind"], "at": j.request["at"],
             "notes": j.request["args"].get("notes", ""), "duration_s": round(j.video.duration_us / 1e6, 1),
             "mode": j.mode, "style": j.style, "provider": j.provider, "script": j.script[:600],
             "captions": " ".join(c.text for c in j.captions)[:400]}
            for j in sorted(waiting, key=lambda j: j.request["at"])]  # type: ignore[index]


class ApproveRequest(BaseModel):
    at: str  # the request the creator was looking at: a newer one needs its own look


@app.post("/team/requests/{job_id}/approve")
def approve_request(job_id: str, body: ApproveRequest) -> dict[str, Any]:
    """The creator's Start AI tap: the only way an editor's request reaches Claude."""
    job = _job(job_id)
    if not job.request or job.request["at"] != body.at:
        raise HTTPException(409, "This request changed. Refresh the list and look again.")
    if job.status in ("planning", "rendering", "reviewing"):
        raise HTTPException(409, f"job is {job.status}")
    kind, args = job.request["kind"], job.request["args"]
    if kind == "render":
        _editable(job)
    elif kind == "review" and not job.exports:
        raise HTTPException(409, "render the graphics before reviewing")
    job.request, job.request_note = None, ""
    store.save(job)
    if kind == "plan":
        return _plan(job, PlanRequest(**args))
    if kind == "render":
        return _render(job, args["visual_review"])
    if kind == "review":
        return _review(job, ReviewRequest(**args))
    seo.start(job_id, args["notes"], force=True)
    return view(job)


class DeclineRequest(BaseModel):
    reason: str = ""


@app.post("/team/requests/{job_id}/decline")
def decline_request(job_id: str, body: DeclineRequest) -> dict[str, Any]:
    job = _job(job_id)
    job.request, job.request_note = None, "Not approved. " + (body.reason.strip()[:300] or "Ask the channel owner.")
    return view(store.save(job))


@app.get("/jobs/{job_id}/seo.txt")
def get_seo_text(job_id: str) -> FileResponse:
    _job(job_id)
    path = seo.text_path(job_id)
    if not path.exists():
        raise HTTPException(404, "no upload copy yet")
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=f"{job_id}-youtube-instagram.txt")


@app.get("/styles")
def list_styles(details: bool = False) -> list[str] | dict[str, list[str]]:
    styles = planner.styles()
    return {"styles": styles, "paces": list(planner.PACES)} if details else styles


@app.get("/lessons")
def get_lessons() -> dict[str, str]:
    path = config.PLANNER_DIR / "lessons.md"
    return {"text": path.read_text(encoding="utf-8") if path.exists() else ""}


class LessonRequest(BaseModel):
    text: str


@app.post("/lessons")
def add_lesson(body: LessonRequest) -> dict[str, Any]:
    return {"added": planner.remember(body.text)}


@app.get("/usage/dashboard")
def get_dashboard_data() -> dict[str, Any]:
    data = usage.dashboard()
    jobs = {j.id: j for j in store.all_jobs()}
    for row in data["jobs"]:
        j = jobs.get(row["job_id"])
        if j:
            row.update(created=j.created, status=j.status, video=j.video.file, duration_s=round(j.video.duration_us / 1e6, 1),
                       owner=j.owner, ratios=j.ratios, exports=len(j.exports), provider_choice=j.provider,
                       scenes=len(j.plan.scenes) if j.plan else 0)
    data["edits"] = {"jobs": len(jobs), "exported": sum(1 for j in jobs.values() if j.exports)}
    data["providers"] = {"claude": config.PLANNER_MODEL, "codex": config.CODEX_MODEL}
    return data


@app.get("/join", response_class=HTMLResponse)
def join_page() -> str:
    return JOIN.read_text(encoding="utf-8")


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page() -> str:
    return DASHBOARD.read_text(encoding="utf-8")


