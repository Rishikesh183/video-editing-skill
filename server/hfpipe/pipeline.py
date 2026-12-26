"""Long-running steps, run one at a time on a single background worker."""

import logging
import shutil
import tempfile
from pathlib import Path
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import config, export, media, planner, render, review, seo, store, tighten, usage, voice
from .plan import align_to_mentions, normalize
from .models import Job

log = logging.getLogger("hfpipe")
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hfpipe")


def _fail(job_id: str, exc: BaseException) -> None:
    log.error("job %s failed: %s", job_id, traceback.format_exc())
    job = store.load(job_id)
    job.status, job.error = "error", str(exc)[-1000:]
    store.save(job)


def prepare(job_id: str) -> None:
    """Swap the upload for an upright, edit-friendly copy (once per job)."""
    job = store.load(job_id)
    if job.mode == "voice":
        voice.prepare(job)
        return
    jdir = store.job_dir(job_id)
    if job.video.file.startswith("upright"):
        before = (jdir / job.video.file).stat().st_mtime
        media.match_audio_length(jdir / job.video.file)  # jobs normalised before audio padding existed
        if (jdir / job.video.file).stat().st_mtime != before:
            job.video = media.probe(jdir / job.video.file)
            store.save(job)
        return
    source = jdir / job.video.file
    upright = media.normalize(source, jdir / "upright.mp4")
    job = store.load(job_id)
    job.video = media.probe(upright)
    if job.tighten:
        # Loudness normalisation can lift room tone above the silence threshold.
        gaps = tighten.silences(source)
        if sum(b-a for a, b in gaps) > job.video.duration_us / 1e6 * .65:
            # On a very quiet recording, fall back to the normalised audio for pause detection.
            gaps = tighten.silences(upright)
        cuts = tighten.plan_cuts(gaps, job.captions, keep=.16, video=source)
        if cuts:
            tight = tighten.render(upright, cuts, job.video.duration_us / 1e6, jdir / "upright-tight.mp4")
            media.match_audio_length(tight)
            removed = sum(c.end - c.start for c in cuts)
            job.captions = tighten.remap_captions(job.captions, cuts)
            job.cut_points = sorted({round(tighten.remap(c.start, cuts), 3) for c in cuts})
            job.video = media.probe(tight)
            kinds = {k: sum(1 for c in cuts if c.why.startswith(k)) for k in ("retake", "filler")}
            job.tightened = (f"Removed {removed:.1f}s: {len(cuts) - sum(kinds.values())} long pauses, "
                             f"{kinds['retake']} retakes, {kinds['filler']} filler lines")
    store.save(job)


def plan(job_id: str, notes: str = "", fresh: bool = False, provider: str = "", revise: bool = False,
         done: str = "planned") -> None:
    """`done` = the status once the plan is in; the review's fix round keeps "reviewing" so the app keeps waiting."""
    try:
        prepare(job_id)
        job = store.load(job_id)
        if job.mode == "voice":
            with usage.metered(job_id, "plan"):
                new_plan, captions = voice.plan_job(job, notes, revise)
            job = store.load(job_id)
            job.plan, job.captions, job.status, job.error = new_plan, captions, "planned", ""
            job.renders, job.exports = [], {}
            job.tightened = voice.gap_note(job)
            store.save(job)
            return
        with usage.metered(job_id, "plan"):
            new_plan = planner.plan_job(job, notes, fresh, provider or job.provider, revise)
        new_plan = normalize(align_to_mentions(new_plan, job.captions), job.video.duration_us / 1e6)
        job = store.load(job_id)
        job.plan, job.status, job.error = new_plan, done, ""
        job.renders, job.exports = [], {}
        job.review = None  # a new plan earns one fresh look after its first render
        store.save(job)
    except Exception as e:  # noqa: BLE001 - surfaced to the client via job.error
        _fail(job_id, e)


def render_and_export(job_id: str, done: str = "rendered") -> None:
    try:
        prepare(job_id)
        job = store.load(job_id)
        assert job.plan is not None
        if job.provider == "claude" and not job.owner:  # an editor's render never starts AI by itself; upload copy (title, description, caption) is written while the video renders
            seo.start(job_id)
        if job.mode == "voice":
            with usage.metered(job_id, "make"):
                voice.produce(job_id)
            return
        results = []
        for ratio in job.ratios:
            for scene in job.plan.scenes:
                if scene.approved:
                    results.append(render.render_scene(job, scene, ratio))
                    job.renders = results
                    store.save(job)
        exports, warnings = {}, []
        for ratio in job.ratios:
            rel, warn = export.export_bundle(job, ratio)
            exports[ratio] = rel
            warnings += [f"[{ratio}] {w}" for w in warn]
        job = store.load(job_id)
        job.renders, job.exports, job.status = results, exports, done
        job.error = "; ".join(warnings)[-1000:]
        store.save(job)
    except Exception as e:  # noqa: BLE001
        _fail(job_id, e)


def render_and_review(job_id: str, visual_review: bool | None = None) -> None:
    """Explicit phone choice wins. Older clients keep the original server default."""
    before = store.load(job_id)
    requested = visual_review is True and before.mode == "talking"
    if requested:
        render_and_export(job_id, done="reviewing")
    else:
        render_and_export(job_id)
    job = store.load(job_id)
    if job.mode == "voice" or job.status == "error":
        return
    if not requested and before.owner:  # an editor's plain render: no AI look unless the creator approved one
        return
    if not requested and (visual_review is False or not config.AUTO_REVIEW or job.provider != "claude" or job.review is not None):
        return
    review_job(job_id, True)
    job = store.load(job_id)
    if job.status == "error" and job.exports:
        job.status, job.error = "rendered", f"Self-review did not finish: {job.error[-200:]}"
        store.save(job)


def review_job(job_id: str, fix: bool = True) -> None:
    """Look at the rendered edit and the photos; with `fix`, revise the plan for exactly the listed defects,
    re-render, and look once more. One round only: anything still listed is left for the creator."""
    original = store.load(job_id)
    try:
        job = store.load(job_id)
        if job.mode == "voice":  # scenes are re-checked and fixed, and the project exported again
            set_status(job, "reviewing")
            with usage.metered(job_id, "review"):
                voice.produce(job_id)
            return
        job = set_status(job, "reviewing")
        with usage.metered(job_id, "review"), tempfile.TemporaryDirectory(dir=store.job_dir(job_id)) as tmp:
            found = review.review(job, review.bundle_for(job))
            found["round"] = 1
            notes = review.fix_notes(found)
            if fix and notes:
                backups = {}
                try:
                    # Keep the app polling through the repair. Restore the importable zip on any failure.
                    if found.get("edit_issues"):
                        plan(job_id, notes, True, "", True, done="reviewing")
                    job = store.load(job_id)
                    if job.status == "error":
                        raise RuntimeError(job.error)
                    if original.plan and job.plan:
                        job.plan = review.restrict_fixes(original.plan, job.plan, found)
                        slots={a.slot for a in original.plan.assets_needed}
                        job.withheld_photos.update({i["slot"]:i["problem"] for i in found["photo_issues"] if i["slot"] in slots})
                        if job.plan == original.plan and job.withheld_photos == original.withheld_photos:
                            original.status, original.review = "rendered", found
                            store.save(original)
                            return
                        store.save(job)
                    for rel in original.exports.values():
                        path = store.job_dir(job_id) / rel
                        if path.exists():
                            backups[path] = shutil.copyfile(path, Path(tmp)/path.name)
                    render_and_export(job_id, done="reviewing")
                    job = store.load(job_id)
                    if job.status == "error":
                        raise RuntimeError(job.error)
                    checked = review.review(job, review.bundle_for(job))
                    if len(checked["edit_issues"])+len(checked["photo_issues"]) > len(found["edit_issues"])+len(found["photo_issues"]):
                        original.review = found
                        raise RuntimeError("More issues after revision. Kept the original edit.")
                    found = {**checked, "round":2}
                    for slot,problem in job.withheld_photos.items():
                        if not any(i["slot"]==slot for i in found["photo_issues"]):
                            found["photo_issues"].append({"slot":slot,"problem":"Replace this photo. "+problem})
                except Exception:
                    for path,backup in backups.items():
                        Path(backup).replace(path)
                    raise
        job = store.load(job_id)
        job.review, job.status = found, "rendered"
        store.save(job)
    except Exception as e:  # noqa: BLE001
        if original.mode == "talking" and original.exports:
            log.exception("Review failed for %s",job_id)
            original.status = "rendered"
            original.error = (original.error + " Visual review incomplete. Original render kept. " + str(e)[-200:]).strip()
            store.save(original)
        else:
            _fail(job_id, e)


def submit(fn, *args) -> None:
    _worker.submit(fn, *args)


def set_status(job: Job, status: str) -> Job:
    job.status, job.error = status, ""  # type: ignore[assignment]
    return store.save(job)
