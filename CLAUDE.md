# CRICMAWA motion graphics server (hyper-frames-test)

PC "brain" for the CutAgent Android editor (`../cut-agent`, its own CLAUDE.md). The creator makes Telugu-English cricket
videos on YouTube (talking-head edits and voice-only explainers). The phone uploads a video + captions; this server plans
graphics with Claude Code (`claude -p`, the creator's Pro plan), renders scenes with HyperFrames (HTML+GSAP -> MP4), and
exports a CutAgent project bundle the phone imports. README.md is the full manual; read it before larger changes.

## Layout
- `server/hfpipe/`: FastAPI app. `api.py` routes, `pipeline.py` job steps (prepare -> plan -> render -> export ->
  optional review), `planner.py` / `review.py` / `voice.py` the Claude calls, `export.py` builds the phone project
  (clips, layers, titles, joins, captions, text layout), `native.py` app-native moments (titles, straps, cut-outs),
  `render.py` HyperFrames scenes, `sfx.py` sound effects, `tighten.py` pauses/retakes, `usage.py` plan-limit tracking,
  `plan.py` plan cleanup + photo rules, `photo.py` the photo editor's content call (cached; edits stay on the phone), `halfscreen.py` / `board.py` / `qa.py` / `presenter.py` the styles.
- `server/hfpipe/team.py`: editors (hashed tokens in `data/team.json`, `team.cmd add|list|remove`). An editor's AI request is
  stored on the job (`Job.request`) and runs only from `/team/requests/<id>/approve`, the creator's Start AI tap. Never add
  auto-approval, and route any new AI call an editor can trigger through `api._ask` (the Claude login is the creator's alone).
  New routes are closed to editors unless listed in `api.EDITOR_ROUTES`.
- `planner/`: prompts. `system.md` (templates + photo rules), `styles/<style>.md`, `voice/` (voice videos and
  `voice/looks/`), `lessons.md` = the creator's standing preferences (read by every plan and review).
- `templates/`: HyperFrames scene templates (`_voice/kit.css|js` for voice looks). `validator/`: builds CutAgent's own
  Kotlin validator from `../cut-agent`.
- `data/` (not in git): jobs (`data/jobs/<id>/job.json`, photos in `assets/`), caches,
  trials, `api-token.txt` (private, never print it).

## Run and check
- Start: `start-server.cmd` (localhost:8787; `tailscale serve --bg 8787` gives the phone HTTPS). Only ONE server: kill
  every `python ... -m hfpipe` before starting another. A restart marks busy jobs "Stopped ..." (`recover_interrupted`).
  Code changes need a server restart (the creator runs it in its own window; tell them to restart it).
- Tests: `cd server; uv run pytest -q` (all must pass; 169 on 2026-11-23). After changing app model classes (fonts,
  presets, fields), rebuild the validator: `cd validator; .\gradlew.bat installDist -q`, or exports fail validation.
- Check a job without Claude: `uv run python -I -c "...store.load('<id>'); export.build(job, '9:16')"` (warnings list)
  or `export.export_bundle(job, ratio)` (runs the app validator). A failed job is re-run from the phone with
  **Render graphics** (keeps the plan, no Claude usage); **Re-plan** spends usage.
- Shell: Windows + Git Bash. Long inline heredocs containing `'` break: write a patch script with the Write tool and
  run it with `python -I`. ffmpeg is 9.x (winget): pad audio with a length (`apad=whole_dur=`), never an endless `apad`
  after a mix of delayed inputs (it hangs). Pass long ffmpeg graphs / Claude prompts via file or stdin (32,767-char
  Windows command line).
- Claude CLI: `claude auth status` shows the login (Pro plan); relogin with `claude auth login`. Claude Code
  auto-updates and its npm shim vanishes for ~1 min; `config.claude_executable()` waits up to 90 s for it
  ("claude not found on PATH" failed a job on 2026-11-10 that way; it was not a logout).
  A model safety filter can block a normal request ("safeguards flagged ... reasoning_extraction" on Opus,
  2026-11-23): every claude -p call goes through `config.run_claude_cli`, which retries once on Sonnet.

## Rules that came from the creator (keep them)
- Never re-render or re-test a video they already finished; fix the pipeline for next time.
- Plan-limit budget: 10-15% of the 5-hour limit per 30-45 s video is fine. Planner = Opus at high effort with Sonnet
  fallback (`config.thinking()`); they prefer better edits over fewer tokens.
- Self-review is OFF by default (`HF_AUTO_REVIEW`); its fix round re-plans and re-renders, which looked like a loop.
  One fix round max; a re-plan must keep photo slot names unless that photo is wrong.
- Look: full frames, sparse quiet sound (clicks, no whooshes), no text on the creator's face or on other text, tight
  plates, Anton / Montserrat Black / Barlow Condensed, no small black text on yellow plates, punchy joins (whips, all
  leftward, zoom punch, flash zoom), jump-zoom at every tightened cut.
- Talking-head graphics keep the creator in a speaking circle (`presenter.py`); QA videos use the `qa-verdict`
  style (`qa.py`); voice videos have a "photo-story" look; ratings/stats videos use the paper `stat-board`
  (`board.py`, style `stats-board`); the half-screen style keeps the creator in a window/circle on top for the
  whole video over a themed stage (`halfscreen.py`); faceless looks `trade-story` / `stat-story` (voice kit). The
  creator's three complaints to design against: fonts not matching, dull backgrounds, flat edits. See README
  "Styles and looks added...".
- Photos: never reused between videos. The shared photo library was removed and deleted on 2026-11-14 at the
  creator's request (no `config.LIBRARY`, no `/library` routes, uploads stay in the job). Do not bring it back.
  No picture more than twice per video (`plan.limit_reuse`: the third use becomes `<slot>_alt2`, the fifth
  `_alt3`; logos exempt). Cut-outs are their own request `<player>_cutout` (flag `AssetSlot.cutout`, red CUT-OUT
  badge in the app) so the creator can send a ready transparent PNG; `render.already_cut` uses such a PNG as is.
  Unsent `_cutout` / `_altN` slots borrow the plain photo (`render.photo_file` fallback) and show as still needed.
- Upload copy (`seo.py`, prompt `planner/seo.md`): every Claude render also writes a YouTube title (+2 alternatives),
  description (hook, summary, chapters over 2 min, "Keywords:" line) and an Instagram caption + alt text, with
  search KEYWORDS in the text instead of tags/hashtags (the creator's ask, 2026-11-14). Sonnet, medium effort
  (`HF_SEO_MODEL`), in a background thread, stored in `data/jobs/<id>/seo.json` + `seo.txt` (own files: no race
  with job.json). App: "Upload copy" card under the render with Copy per field, Download .txt (Download/CutAgent),
  Rewrite with notes. API: `POST /jobs/{id}/seo`, `GET /jobs/{id}/seo.txt`; tests stub `seo.start`.
- Trial a change on real footage: `uv run --project server python -I scripts/trial_edit.py <old_job> <start> <end>`
  (real Claude plan + render + preview MP4 in data/trials; `--resume <trial_job>` re-renders on the cached plan).
  Only with the creator's go-ahead: it spends plan usage.
- When they let me decide while away, decide and list every decision at the end of the report.
- Small focused changes; test after each; report what is verified and what is not.

## Half-screen style (the benchmark: job 915bcf2b67cd, RCB retain/release, "picture perfect", 2026-11-10)
That edit was planned by the agent (Claude via `claude -p`) and exported by this pipeline; nobody hand-edited it.
- The creator stays in a 16:9 window (landscape take) or ringed circle (vertical take) on top the WHOLE video; below
  is one themed stage (`Plan.theme`: pitch/navy/crimson/night/royal) with stage moments back to back
  (`hold_until_next` holds every gap; `fill_stage` then covers skipped moments, 0 s and the end, never over a
  rendered explainer: the stage is never bare): stage-title (name + cut-out + verdict stamp + pill), stage-photos (cards into
  slots on "at" times), stage-number, stage-list, stage-quote, stage-text. Prompt: `planner/styles/half-screen.md`.
- Footage stays the main track with clip geometry under a hole in the full-canvas stage PNG (one video stream).
- `halfscreen.adapt` redraws moments made for other styles instead of dropping them: qa-choice/qa-reveal ->
  stage-title (verdict stamp at verdict_at), qa-title -> stage-title, headline -> stage-text. Other full-frame
  moments are skipped with a warning; rendered explainers are shrunk into the stage.
- A stage moment with no picture is centred in the stage (`halfscreen.center_text`); stage-text without a photo
  uses bigger type. Photo size thresholds are relative to the stage width (16:9 stages are narrow: an absolute
  0.3 hid every stage-text photo in landscape until 2026-11-23).
- The review's fix round keeps the job "reviewing" through re-plan and re-render (`plan(..., done=)`,
  `render_and_export(..., done=)`): an in-between "planned" made the app stop waiting mid-review.
- A photo card whose photo never arrived becomes a name tile (initials in the accent colour, `halfscreen.name_tile`).
- Verdict stamps are tilted title plates (green RETAIN/KEEP/YES, red otherwise), not pictures.
- Planner timing fields ("at", "stamp_at") may come as a number, a list of numbers or a list of {"at"}:
  `board._times` accepts all three.

## App limits that shape exports
- Per project: images <= 64 including up to 32 videos (`Timeline.kt`), titles <= 200, at most 8 image + text layers on screen at once
  (`export.MAX_LAYERS`). Over 64 images, export drops decorations first (`dc-`, `sg-slots-`, `sg-dim-`, `sg-stamp-`),
  then the LAST images: prefer titles over baked PNGs for anything repeated per moment.
- Titles support font, colour, plate (`decoration.background`, padding, cornerRadius), rotation, wrapWidth,
  alignment, entrance/exit presets, counters.

## Phone (Galaxy A15) facts
- Preview must stay one video stream (Media3 multi-input freezes on joins). See `../cut-agent/CLAUDE.md`.
- App 0.32.0 (versionCode 38), 2026-11-14. Build: in `../cut-agent`, Git Bash,
  `export JAVA_HOME="/c/Program Files/Android/Android Studio/jbr"; ./gradlew.bat --no-daemon
  -Dorg.gradle.jvmargs=-Xmx1536m testDebugUnitTest assembleRelease -q` (run in background; the laptop is short of
  RAM and the system has killed builds). Bump versionCode/versionName in `app/build.gradle.kts`.
- adb is wireless and drops often: `adb mdns services` shows the phone's IP:port, then `adb connect <ip:port>`. If it
  is listed but refuses, the pairing is lost: the creator opens Wireless debugging -> Pair device with pairing code
  and runs `adb pair <ip:port> <code>`. Install big APKs with `adb push` to /data/local/tmp + `pm install -r` (set
  `MSYS_NO_PATHCONV=1`, Windows paths). Never drive the phone UI while the creator is using it; test on a charged phone.
