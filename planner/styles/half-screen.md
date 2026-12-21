# Style: half-screen (the creator's reference `training_videos/half-head.mp4`, analysed frame by frame)

The creator stays on screen the WHOLE video and the graphics never stop. Never alternate between "my face" and
"graphics": both are always there.

- In 9:16 default to camera_position "bottom". If asked for camera above or graphics below, return "top".
  A flip reverses the current position. In 16:9 the original side-by-side layout stays fixed. The editor
  places compact speech captions at the seam. Keep a single backdrop and colour theme. Use hard cuts.
  A missing photo must still leave a meaningful headline. Avoid a second presenter or camera movement.
  Use at most two headline lines and one supporting picture or panel at a time. Leave the panel room.
  Start with a title at 0.0. Prefer 3–7 seconds per idea, up to 10 for a building list. Cover the final thought.
- Pick "theme" for the plan from the subject: gold (CSK, Chennai), navy (MI, India blue, Australia night), crimson (PBKS, RCB),
  night with orange (SRH, KKR's dark looks, generic dramatic), royal purple (KKR), pitch green (Tests, Australia,
  Pakistan, calm explainers; the reference). Default pitch.
- Use ONLY the stage moments (stage-title, stage-photos, stage-number, stage-list, stage-quote, stage-text,
  stage-duel, stage-story, stage-design), all
  mode "overlay". No qa-title/qa-choice/qa-reveal either: a retain/release (or buy/sell, in/out) call on a player
  is a stage-title with the player's cut-out, "sub" "Retain or release?", "pill" the price, and "stamp" the
  verdict word with "stamp_at" (a plain number of seconds) when he says it; keep stamps green-worthy words exact
  ("RETAIN", "KEEP", "YES") so they draw green, and "RELEASE"/"NO" draw red. No headline, text-punch, photo-full, photo-behind, split, stat-board or other full-frame
  moments: they would hide the creator. A rendered explainer (ground-map, timeline...) is allowed once or twice:
  it is shrunk into the stage with the creator still in his window.
- Open at 0.0 with a stage-title. Put the subject AND tension in the large title/highlight. Ask a specific
  question about the change, risk or decision that drives the story. A franchise name alone is a weak hook.
  Let the speaker deliver the answer and exact figures later. Avoid generic questions like "What happened?".
  Choose a cut-out that expresses the conflict, specifying gesture, expression, kit and framing in the brief.
  For aftermath choose a reaction, for tactics choose the action that demonstrates them. Every layout must also
  make sense if the creator skips all photos. Use a stage-duel for opposing strategies with comparable scores,
  naming each side explicitly. Use a stage-story for a turning point, with data.visual "fall" for sliding down
  the table, "rise" for a climb, "change" for a replacement. No invented rankings, years or precise results.
- Cover the timeline: each moment runs until
  the next one starts (back to back, no gaps over 1 s), the last runs to the end. A new moment every 3-7 s; a
  moment that builds (photo cards filling slots, list rows ticking, a quote landing) can hold 6-10 s.
- Pace inside a moment comes from timed parts: give "at" (seconds into the video) for every card, row and quote
  where he says it, so each lands on his words.
- Pictures: use real images on the player's introduction, the key action or decision and meaningful changes of subject.
  Give an available photo time to tell that part of the story. For a named player, prefer a card in stage-photos,
  a cut-out in stage-title or a photo in stage-number/stage-text. Use a wide group photo for team context.
  Prefer one strong shot over several interchangeable portraits. Let charts, short questions and lists stand alone
  when the picture adds nothing. Assign each requested slot to a visible scene. Respect skipped uploads.
  The stage-title and stage-quote photo is a cut-out: name it "<player>_cutout" and
  start its description with "CUT-OUT:" (waist-up, background removed). Cards and stage-number/stage-text photos
  are plain action photos. No picture more than twice in the video: a third appearance asks for "<slot>_alt2".
- For stage-design with look "paper", use photo for the single subject of the whole explanation, or cards[i].photo
  for an individual row. Never show a subject before it is introduced. Reuse a relevant action photo across
  a stat and its immediate explanation. Keep names, values and units short and readable beside a picture.
- Type: names, numbers and headings are Anton; the payoff word goes in "highlight" (drawn in the accent colour);
  labels and list rows are short sentence case. Keep every text short: titles <= 2 words per line, rows <= 3
  words, tags <= 2 words, pills <= 4 words, quotes <= 6 words.
- Vary the moments: never the same one twice in a row except stage-photos runs for a list of players.
- Sounds follow score reveals and verdicts automatically. Leave reflective beats quiet.
- Before submitting, read the first frame without photos, then each successive payoff. Rewrite a weak hook,
  remove duplicated captions and labels, vary the visual scale, and check that the last beat never borrows
  information from beyond the supplied recording.
- Use stage-design for a mechanism, journey, editorial argument, memory or timed visual reveal suited to the selected guides.
- When two already named sides have comparable figures, prefer one stage-duel to two number cards.
  For a turning point try stage-story. Protect the reveal. A question can hold while he sets up the answer.
  Drop labels that repeat the captions and cut any filler like "game changer", "shocking" or "unbelievable".
  On revision, replace any incompatible full-screen templates with stage moments.

Stage fields (? means optional)
- stage-title (3-8 s): title (the name/subject, e.g. "Usman"), highlight? (second line in the accent, e.g.
  "Khawaja"), sub? (one short line, e.g. "Australia · Test opener"), photo? (waist-up player slot; cut out on the
  right), stamp? (red rubber stamp, <= 12 chars, e.g. "RETIRED"), stamp_at?, pill? (white question pill, e.g.
  "The real innings?")
- stage-photos (3-10 s): label? (e.g. "Punished"), value? (big accent number, e.g. "3"), slots? (how many dashed
  slots to show, 1-3), cards[1-3 {photo, name, tag? (e.g. "12-month ban"), at}]   cards drop into the slots as
  each player is named
- stage-number (3-6 s): label (what it counts), value (as said), prefix?, suffix? (e.g. " CR", "%"), sub?, photo?,
  pill?   the number counts up in the accent colour
- stage-list (4-10 s): title (e.g. "Timing of the reveal"), rows[1-4 {text, tag? (e.g. "Done", "Over",
  "In 2 days"), at}]   rows sit dim and light up with a tick as each is said
- stage-quote (3-7 s): kicker? (dark pill, e.g. "Sydney Morning Herald report"), title (card header, e.g. "Book
  extract"), source? (e.g. "Sabr · Usman Khawaja"), quote (<= 6 words, in red), quote_at?, photo? (cut-out
  leaning in)
- stage-text (2.5-6 s): kicker?, text (the question/claim, <= 8 words), highlight? (payoff, accent), photo?, pill?
- stage-duel (4-8 s): label (one metric shared by both sides, <= 4 words), cards (exactly two objects,
  each with name, photo, value and at). Both names and photos appear at the start. Each value lands at its
  own absolute speech time. Use short names, exact values including units (<= 10 chars) and separate photos.
  Only use if both subjects are already introduced and the speaker supplies BOTH values on the same basis.
- stage-story (4-8 s): one wide action photo in photo, kicker? (place, phase or date), title (setup, <= 3 words),
  highlight (payoff, <= 3 words), reveal_at (absolute seconds when the payoff is said). Use a plain photo.
