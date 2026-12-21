## Look: trade card (faceless cricket news)

Studied frame by frame from the creator's reference. Same grammar in every scene, so the video reads as one piece:

- The photo fills the frame: `<div class="bleed"><img src="assets/x.png"><div class="tint" style="--tint:#1E5BD8"></div><div class="shade"></div></div>`
  held at one size. Tint = the team colour of the player in that beat (MI #1E5BD8,
  PBKS #D71920, CSK #F9CD05 at opacity .4, RCB #C8102E, KKR #3A225D, SRH #F26522, RR #EA1A85, DC #17449B,
  GT #1B2133, LSG #2D69B4, India #1C4FC4). A low moment (a loss streak, an injury, a failure) uses
  `class="bleed bw"` and no tint. Type always sits on the darkened part of the photo, never on a face.
- Top-left `.datepill` (e.g. "MUMBAI · 16 APR 2026 · 66 OFF 35 vs MI"; `.datepill hot` red for a loss); only facts
  given in the script/captions.
- The hero line: a `.spaced` kicker ("PUNJAB KINGS CAPTAIN", "WHAT PUNJAB NEEDED") over a `.gold` headline of 1-3
  words, 120-170 px, centred around 58-62% of the height ("SHREYAS IYER", "STABILITY", "HARDIK?"); `.gold.white`
  for a plain name, `.gold.red` for a bad fact ("6 LOSSES IN A ROW"). The headline lands on the word that says it
  with a short fade. Reserve a gold underline for the decisive change.
- Reasons and numbers live in a `.infocard` in the lower third (bottom edge at about 78% of the height): `.k`
  ("BENEFIT 1 · BATTING"), `.t` (the claim, 2-4 words), `.s` (one line of proof), and a `.stat` on the right with
  `.v` (the exact number revealed when said) and `.l` ("AVERAGE", "OVERS", "MATCHES"). Hold the card and stripe still.
- Chapters: when the story has numbered reasons, every scene from the first reason on shows the `.tracker` at the
  top (one `.step` per chapter, `.on` up to the current one), at the same place in every scene.
- Extras, only when the words carry them: `.results` dots for a run of matches (`i.w` win, `i.l` loss, lit one by
  one); a `.qbox` with a short quote and its source; `.yes` / `.no` pills under a final question.
- Keep the photo fixed. Reveal the figure on cue and hold it. Use one gold accent and reserve red for bad news.
