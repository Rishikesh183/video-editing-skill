# Cricket motion graphics for CutAgent (HyperFrames + Claude Code)

## Video thumbnails

- `POST /press/render` takes form field `design` as JSON, optional `photo` and optional `job_id` for that job's cover picture. It returns a base64 JPEG. Proofs are stateless. Manual proofing and layout changes spend no planner calls.
- SEO writes `thumbnail-landscape.jpg` and `thumbnail-portrait.jpg` in the job directory. The authenticated routes are `GET /jobs/{id}/thumbnail/landscape` and `GET /jobs/{id}/thumbnail/portrait`. Rewrite old upload copy once to add the covers. Thumbnail errors leave the upload text available.
- The same SEO call selects a roundup, comparison, feature or figure. It gets approved scene headings and checks local photo availability after replans. The renderer in `server/hfpipe/covers.py` uses the motion palette and up to three existing photos. For a split cover, separate labels in `detail` with ` · ` in photo order. The phone sends back the design version and job ID for proofs. The server looks up the matching photo slots in that job's saved SEO data. A replacement upload replaces the entire group. Existing covers keep the previous renderer until Rewrite.

## Photo editor in CutAgent 0.48.0

Restart the PC server once active jobs finish. Open **Photo editor** on the phone. Paste a story, stats or one
public X link. X imports text only, so paste any player names from images below the link in batting order.
The standalone news planner has been retired. News now opens as editable layers in Photo editor.

- POST /photo/plan takes a story, optional fresh flag and optional repeated previews files. The prompt in
  planner/photo-post.md selects xi, squad, news, statement, quote, hero or ranking. The Android app builds
  editable layers from measured text and photo dimensions in the selected format.
- Text-only plans are cached per story and schema version in data/photo-cache. The first photo is the lead by
  default. Tap a thumbnail to put it first. Local face detection helps keep heads and groups in frame.
- **Let AI choose and frame the photo** sends up to three JPEG previews (512 px long edge) to the configured
  PC and Claude. The PC validates and re-encodes them, passes them inline with no file tools and skips the story
  cache. It returns a 1-based photo index, a focal point in percent and a full-frame flag. Zero means no match.
  Hidden alternatives remain editable in Layers. Originals stay on the phone.
- To edit the crop choose **Frame → Show full photo** or drag and zoom within the frame. All later edits are
  local. **Template, no AI** and **Blank canvas** work offline. Find saved projects in Recent and exports in
  Pictures/CutAgent.

## Design references

The numbered team sheet follows the separate roster and portrait in [RCB’s XI](https://x.com/RCBTweets/status/2054581847779328319).
The news composition uses the clear image and headline hierarchy in [InsideSport’s update](https://x.com/InsideSportIND/status/2037754990828339634).
The separate speaker credit takes its cue from [the ICC quote card](https://x.com/ICC/status/2025921935113343062).
No reference photos or team marks are bundled.

## Video editing

Auto reads neighbouring lines before choosing a `creator-stack` overlay. White player cards use `treatment: "card"` with `purpose: "lineup"` or `"player_stat"`. A known lineup `position` and `total` enable the progress strip. Use `treatment: "clipping"` with `mood: "story"`, `"opinion"` or `"news"` for a darkened shot and a paper highlight. Both take `name`, optional `photo`, immediate `detail` and a `value` with its absolute cue `at`. The phone imports editable layers. The separate `creator-scene` option `presenter: "card"` puts the speaker in a window on a graphic.

Your PC is the brain, your phone is the remote. In the CutAgent editor, **AI graphics** sends the talking
video and its captions to this server. Claude Code (your Pro plan) plans graphic scenes using only numbers
you said. You review them on the phone and add player photos. HyperFrames renders the scenes from
templates (no tokens). The phone imports a ready project for each ratio. Your voice runs underneath, graphics
cut in at the planned moments, and captions come across as an editable caption group.

```
Phone (CutAgent) ──HTTPS (tailscale serve)──► server/ (FastAPI, localhost:8787)
                                                ├─ planner/   claude -p (Sonnet, no tools) → plan JSON
                                                ├─ templates/ HyperFrames templates → MP4 per scene/ratio
                                                ├─ validator/ CutAgent's own Kotlin Validator on every export
                                                └─ data/      jobs (each with its own photos), usage.db (token log)
```

## Setup (once)

Needs Node 22+, FFmpeg, uv, JDK 17, Claude Code logged in to your Pro account, and Tailscale on the PC and phone.

```powershell
.\scripts\start-server.ps1          # builds the validator on first run, creates data\api-token.txt
tailscale serve --bg 8787           # in another terminal, once; prints https://<pc>.<tailnet>.ts.net
```

On the phone: open a project → **AI graphics** → settings. Enter the `https://…ts.net` address and the token from
`data\api-token.txt`.

## Editors (the CRICMAWA team)

Editors use CutAgent on their own phones with this PC. They never log in to the PC or to Claude, and see only their own
jobs. **Every AI step they ask for waits until the creator taps Start AI** (CutAgent home → Team requests). The Claude
login is for the creator alone, so do not add an automatic approval. Rendering a talking video uses no AI and starts
straight away; planning, voice videos, the visual check and the title/description wait.

1. Once, in the [Tailscale policy](https://login.tailscale.com/admin/acls/file), limit editors to this server. Replace
   the rule that allows everything (`"src": ["*"]`) with these two; without this step an editor can reach every open port
   on the PC:
   ```json
   {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
   {"src": ["autogroup:shared"], "dst": ["*"], "ip": ["tcp:443"]}
   ```
2. For each editor: Tailscale → Machines → this PC → Share → copy a single-use link. They install Tailscale on Android,
   sign in with their own account and accept it.
3. `.\team.cmd add Ravi` prints their invite link for CutAgent. It works like a password: send it only to them.
   `.\team.cmd list` shows everyone. `.\team.cmd remove Ravi` cuts access at once (also revoke the Tailscale share).
   Adding someone again gives a new link and cancels the old one.
4. Each editor needs their own captions key (a free Groq key) in Caption settings.

## Using it

1. Put your talking video on the main track and run **Captions** first, because the plan is built from them.
2. **AI graphics → Send to PC & plan**. An optional script helps Claude's planning.
3. Review the scenes. Switch any off, or tap one to fix its numbers. Saving costs no tokens.
4. Pick photos for the requested slots. They stay with this video only: every video asks for fresh photos
   (no shared photo library since 2026-11-14).
   Slots marked CUT-OUT (`<player>_cutout`) want a ready transparent PNG; skipped, the server cuts the plain photo
   out itself. No picture shows more than twice in a video (`plan.limit_reuse`): a third use asks for
   `<slot>_alt2`, which borrows the first photo if nothing is sent.
5. **Render graphics**, then **Import 9:16 / 16:9 project**. The new project opens in the editor.
   Under it, **Upload copy** has the YouTube title/description and Instagram caption (keywords in the text, no
   hashtags): Copy any field, Download as .txt, or Rewrite with a note.

Scenes that need a missing photo or template keep your face video. Nothing breaks.

## Planners: Claude or ChatGPT

The app's **Plan with Claude / ChatGPT** switch picks who plans. Both run on your own subscriptions through
their CLIs, with the same system prompt and plan schema:

- **Claude**: `claude -p` (Claude Code, Pro plan), model `HF_PLANNER_MODEL` (default `claude-opus-5-6`).
- **ChatGPT**: `codex exec` (Codex CLI logged in with ChatGPT), model `HF_CODEX_MODEL` (default `gpt-6-sol`;
  any slug your login lists in `~\.codex\models_cache.json`). Codex adds ~16k tokens of its own instructions.

When one plan's session limit is used up, switch and re-plan. Settings live in `.env` (copy `.env.example`).

## Tokens and the dashboard

Only planning and re-planning call a model. Every call is logged in `data\usage.db` with provider, tokens
and (for Claude) API-equivalent cost. Open **`/dashboard`** on the server (`http://127.0.0.1:8787/dashboard`, or
the Tailscale address on the phone) and paste the API token once: it shows edits, tokens per edit, the
last 5 hours and 7 days per provider, a 30-day chart, and every edit. Anthropic does not publish Pro limits
in tokens, so enter one reading from Claude's usage screen and the dashboard estimates % per edit and edits
left from then on. Optional Firebase mirror: `uv sync --project server --extra firebase` and set
`HF_FIREBASE_CREDENTIALS` in `.env`.

## Templates

`templates/<name>/template.html` with variables declared in `data-composition-variables`. `__W__`, `__H__`,
`__ORIENT__` and `__DUR__` are filled per ratio. Shared fonts, CSS and helpers live in `templates/_shared/`
(`HF.backdrop` photo background with slow zoom, grain, vignette, light sweep/leak, flash, shake, `HF.cutout`).
The bottom 25% of 9:16 and 20% of 16:9 are kept clear for captions.

When a scene has a `photo`, the server also makes a **player cut-out** (local background removal, cached in
`data\cutouts\`) for templates that declare `cutout`. Missing photos render with a plain animated background.

| Template | Fields | Look |
| --- | --- | --- |
| innings-compare | player, tagline, left/right label, runs, balls, photo | cut-out + count-up cards |
| player-spotlight | player, headline, stat_lines[≤3], photo | big cut-out, name slam + shake |
| bowling-figures | player, overs, runs, wickets, extras_note, photo | cut-out, figure count-up |
| team-total | team, runs, wickets, overs, top_scorers[≤3], photo | total count-up, scorer bars |
| chase-meter | team, target, note, photo | target slam, meter |
| milestone | player, value, label, photo | poster cut-out behind the number, rays |
| kinetic-text | text, style (typewriter / slam / countup), photo | typing with key sounds, slams, counters |
| quote-card | text, attribution, photo | word-by-word reveal |
| photo-reveal | title, caption, photo | camera flash + shutter, cut-out parallax, name bar |
| photo-stack | title, labels[≤3], photos[≤3] | polaroids drop in with impacts |
| photo-behind | photo, caption | **in the app**: you keep talking inside a red-ringed circle set into the photo (face-tracked framing; the circle takes the top corner away from the photo's subject). Your video stays the main track (`geometry`), the photo is an overlay with a baked round hole (`mask` circle + `invert` + `stroke`), so preview is one stream and lips move in preview. `native.PHOTO_BEHIND = "cutout"` restores the old shrink-aside cut-out |
| photo-overlay | photo, caption | **in the app**: photo card zooms in over your face with a shutter sound |

**Sound effects** are generated locally (`server/hfpipe/sfx.py`, royalty-free) into `data\sfx\`. Each template's
cues live in `server/hfpipe/cues.py` and are mixed into its render. App-built moments get them as audio items.

Preview a template without the server:

```powershell
uv run --project server python scripts/preview_template.py player-spotlight 9:16 vars.json --photo p.png --cutout p_cut.png --at 1,3
uv run --project server python scripts/preview_template.py kinetic-text 16:9 --render
```

Review a whole edit on the PC (approximate: no cut-out, captions or transitions):

```powershell
uv run --project server python scripts/rerun_job.py <job_id> [--stand-in photo.png]   # fresh plan + render
uv run --project server python scripts/preview_edit.py data\jobs\<job_id>\exports\<job_id>-portrait.zip
```

To add a template, write `template.html`, add its cues to `cues.py` and its fields to `planner/system.md`.

## Caching (no wasted tokens or renders)

- **Plans**: identical captions + script + notes reuse `data\plan-cache\` with no Claude call. *Re-plan* in
  the app always asks Claude again.
- **Renders**: same template + data + photos + sounds reuse `data
ender-cache\`.
- **Cut-outs**: one per photo, `data\cutouts\`.
- Downloading or re-importing a bundle never calls Claude.

## Checks

```powershell
cd server; uv run pytest -q                                   # 23 tests incl. the app validator
cd ..\..\cut-agent; .\gradlew.bat :app:testDebugUnitTest      # app tests incl. MotionBundleTest / MotionImportTest
```

## Notes

- Windows: `HYPERFRAMES_SKIP_SKILLS=1` is set by the server. Without it, `hyperframes init` hangs on a GitHub check.
- Bundles are zips holding `manifest.json`, `project.json` (cutagent-native v14), `sources.json` and `media/`. The
  phone copies the media into its managed sources, verifies SHA-256 and remaps source ids.
- Landscape exports from a portrait recording letterbox the face shots (`cover=false`).
- Uploads are converted once to an upright, 30 fps, 1 s-keyframe copy (`upright.mp4`) before planning: phones store
  portrait video sideways with a rotation flag, which shifted the first clip in the app; dense keyframes keep preview smooth.

## Voice videos (no camera)

For explainers where you record only your voice. **Home → Voice video** in the app:

1. Pick the recording. The app makes a project and generates captions with your caption service; tap **Add captions**.
2. The AI screen opens. Add a script if you have one (it fixes names and spellings), choose 16:9 or 9:16, send to the PC.
3. Claude plans the beats and requests real pictures for the hook and relevant subjects. All four looks support photos.
   Skipped screenshots become animated scenes. The author gets one retry if a scene ignores every supplied photo.
   A missing alternate photo can reuse the original under the filename the author expects.
4. **Make the video**: Claude writes each scene, the PC renders it, Claude looks at frames of the result and fixes what
   it finds once. About a minute per scene. Then import: scenes, voice, captions, sounds and music are all editable.

Claude plans and writes through Claude Code on your plan; ChatGPT is not used for this mode (model: `HF_VOICE_MODEL`,
default `HF_PLANNER_MODEL`). Every call shows on the dashboard. Measured on Sonnet with a Pro plan: a 44 s video took 4% of the 5-hour limit (about $0.43 API-equivalent), a 1:49 video about $0.92.

- Screenshots hold a fixed crop. Rings and short callouts appear on the spoken detail. The renderer ignores old camera moves on re-export. Screen joins use clean cuts.
- The voice author chooses emphasis by subject. Keep a photo still, underline a claim with `KIT.mark`, fade in a label with `KIT.fade`, draw a diagram connection or fill a comparison bar once. The scene checker rejects common zoom, overshoot and loop instructions. Only a closing graphic fades out. Local sampling checks twice a second. The AI gets early, middle and late views, plus up to one unusually sparse frame per graphic. Screenshots are checked while their annotations are visible.
- Colour themes are in `voice.THEMES`. Sounds are clicks, ticks and pops (`voice.SOUNDS`), no whooshes.
- Briefs: `planner/voice/` (`system.md` plan, `author.md` + `example.md` scenes, `screen.md` crops and annotations, `lessons.md` your
  standing preferences; **Remember this** adds to it). Scene kit: `templates/_voice/`. Scenes are saved in
  `data/jobs/<id>/voice/`, and only those whose brief, timing, words, theme or images changed are rewritten.
- The text limit of 200 captions fits about 7 minutes of speech.
- Test without the phone: `uv run --project server python scripts/voice_job.py plan voice.m4a captions.srt --script s.txt --id demo`,
  then `images demo slot=file ...`, then `produce demo`.

## Plan limits per edit

Each job step reads the real 5-hour and weekly usage from Claude Code before and after it runs (one tiny Haiku call each
way). The app shows what the edit took, and `/dashboard` shows the current levels and the figure per edit. Readings come in
whole percent, and anything else on the same Claude account during the job counts too.

## Phone preview and joins

- **One video stream in preview.** A second video stream freezes Media3's compositor at clip joins on a Galaxy A15: the sound and
  timecode run on over a stuck picture, and seeking does not recover it. So preview draws stills as overlays (`TimedPhoto`, which
  also plays keys, entrances, exits and rounded cards), and a silent moving cut-out shows as one still cut-out on the same keys
  (`CutoutStill`). Exports use the real layers, so the cut-out moves there. Video layers with sound still take a second stream.
- **No rebuild at joins.** Media3 rebuilds its whole GL chain (every shader, every caption and photo overlay with its bitmaps)
  whenever the next clip's effect list differs. All plain main-track clips share one `EditorEffect.timeline` that looks up
  the clip playing at each frame, so joins never rebuild. Stills with frames, shadows, colour looks or flips are baked
  into their overlay texture once, on a background thread (`TimedPhoto` / `PhotoBake`). While playing, the editor UI
  updates 25 times a second instead of every display frame (it was using a full CPU core and the preview's GPU).
- **Joins** are clean cuts for faceless videos and current Auto plans. Auto holds the speaker card and photos steady through the reveal. Legacy template projects retain their previous transition presets in `export.py`. Voice scenes follow `planner/voice/author.md`.
  The Punch pack is shader-only and runs half its length each side of the cut, so it adds no stream and moves no timing. New
  presets need the validator rebuilt: `cd validator; .\gradlew.bat installDist -q`.

## Getting edits right in fewer rounds

- **Lessons** (`planner/lessons.md`): the creator's standing preferences, read by every plan and review. Tick
  **Remember this for all future videos** on a re-plan note (or `POST /lessons`) to add one.
- **Update plan** revises the current plan (keeps what works) instead of planning from scratch.
- **Check visuals and fix issues** opts into a visual check when rendering a talking video. You can also run it later with **Review & fix on PC**. The selected planner sees contact sheets from the PC preview and uploaded photos. Each pass samples up to 60 frames across the requested ratios, prioritising camera transitions, cuts, comparison reveals and coverage of the entire edit. A correction is limited to flagged scenes, photos and caption cues, with at most one revision and recheck. Replace rejected photos in their existing slots and render again. A failed review preserves the original bundle. Extra AI calls use the selected subscription. The Android choice sends `visual_review=true` or `false` to the render endpoint. Older clients that omit the option retain the Claude-only `HF_AUTO_REVIEW` default.
- **Talking videos** offer Auto, Half-screen and Creator + graphics. See [art direction](planner/ART-DIRECTION.md)
  for the optional guides and the renderer. Other saved style files remain available to existing jobs.
- **Tighten pauses & retakes** (app checkbox, ticked by default): cuts long silences, filler lines and retakes before
  planning. A retake is a restarted sentence (even reworded a little) or a repeated statement; the later attempt is kept.
  Every cut changes the framing (wide <-> close) so it reads as a deliberate jump cut, with a short audio fade.
- **Thinking**: plans, scenes and reviews run on Opus 5.6 at high effort (`HF_PLANNER_MODEL`, `HF_PLANNER_EFFORT`: low ... max),
  falling back to Sonnet (`HF_FALLBACK_MODEL`). Expect several times the limit use of a Sonnet plan.

## Earlier styles and looks from the creator's training videos (2026-11-08)

- **Speaking circle in graphics** (`presenter.py`, `config.PRESENTER`, on by default): after a HyperFrames scene renders,
  the creator's own footage for that span is cut to a head-and-shoulders circle with a red ring and composited in. A
  corner is used only when it is truly empty (strong-edge share under `BUSY_LIMIT` with a wide margin); otherwise
  the "desk" layout shrinks the graphic into a rounded card over a blurred copy and puts the circle in the freed band
  (top in 9:16, left in 16:9). One MP4 out, so the phone preview stays one stream. Opt out per scene with
  `"presenter": false`, or globally with `HF_PRESENTER=0`.
- **QA style** (`planner/styles/qa-verdict.md`, `qa.py`): quick-fire questions answered on camera. `qa-title`,
  `qa-choice` (two folders, a player sticker with name plate and price tag that flies into the chosen folder on the
  verdict) and `qa-reveal` (team card with a "?" box that reveals the answer). All baked PNG overlays; back-to-back
  questions share one pair of folders; under this style the face shot never zooms (the board sits on his chest).
- **Photo story look for voice videos** (`voice.LOOKS`, `planner/voice/looks/photo-story-*.md`): faceless cricket
  stories over photos. Two new themes (`floodlit`, `headline`), kit parts `.bleed .card-photo .kicker .headline
  .giant .tile .pill .track/.bar .credit`, `KIT.mark` and `KIT.bar`. Photo stories ask for fresh photos
  for every video. Chosen on the phone's voice
  screen ("Look"), sent as the job's `style`.
- **Stat board** (`board.py`, template `stat-board`, style `planner/styles/stats-board.md`): the format for ratings,
  stats lists and records, from `training_videos/stats_ratings_example.mp4`. A white crumpled-paper page (drawn
  procedurally, one per banner) with a yellow banner in black italic caps; the board's title pops in, the player's
  waist-up cut-out with a brown name pill appears, then 1-4 "LABEL - VALUE" lines land on the words (`at` = seconds
  into the video; `hot` = red rating line). Boards cut straight to each other; captions step aside. The planner
  uses it for any ratings/stats run, with or without the style.
- **Half-screen style** (`halfscreen.py`, style `planner/styles/half-screen.md`, from `training_videos/half-head.mp4`):
  In portrait output, both camera orientations fill the bottom half with square edges. Compact captions sit on the
  seam. Ask for video on top to switch the halves. The graphics area uses a designed backdrop for
  the whole video (gradient, light pooling at the bottom, grain, dust) in a theme picked by the planner
  (`plan.theme`: pitch, navy, crimson, night, royal), with stage moments filling it back to back: `stage-title`
  (name in two Anton lines + cut-out + stamp + pill), `stage-photos` (cards dropping into dashed slots on their
  words), `stage-number`, `stage-list` (rows light up with tag + tick), `stage-quote` (paper card, red quote),
  `stage-text`. The stage is a full-canvas PNG with the window cut out; the footage stays the main track under it
  with clip geometry, so the phone keeps one video stream. Rendered explainers are shrunk into the stage with the
  window composited in (`halfscreen.composite`). No joins/transitions in this style; full-frame native moments and
  face overlays are skipped with a warning. Samples: `data/trials/half-screen-sample-*.mp4`.
- **Faceless looks** (voice videos, `voice.LOOKS`): `trade-story` (from `training_videos/hardik-trade.mp4`:
  team-tinted full-bleed photos, date pill, spaced kicker over a gold italic headline, dark info card
  with accent stripe and a timed figure, chapter tracker, results dots, YES/NO) on the `trade` theme, and
  `stat-story` (from `naman-dhir-chase.mp4`: darkened photos, white + one orange accent, Anton heading, giant
  numbers, dot grids `KIT.grid/KIT.light`, vertical bars, ranked lists, two-player halves; captions in Anton).
  Kit parts in `templates/_voice/kit.css` (`.tint .bw .deep .datepill .spaced .gold .infocard .tracker .results
  .qbox .yes/.no .heading .big .caps .dotgrid .vbars .rank .halves`) and `KIT.grid/light`. The phone's Look row includes Trade card and Stat story.
- **Type and spacing** (Nov 2026 feedback "font style, spacing and alignment looked odd"): headline lead-ins are
  Anton like their payoff (no more Montserrat over Anton), the payoff is at least 1.6x the lead-in; the app draws
  every title with a per-font line height (`FontBook.lineSpacing`: Anton 0.78, Montserrat 0.9), so two-line Anton
  no longer opens a 1.5 em gap; captions split by measured width so one never runs to a third line; the preview
  script wraps by measured width too.
