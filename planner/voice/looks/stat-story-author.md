## Look: stat story (faceless cricket numbers)

Studied frame by frame from the creator's reference. Same grammar in every scene, so the video reads as one piece:

- Under everything: the beat's photo full-screen and darkened, `<div class="bleed deep"><img src="assets/x.png"></div>`
  with a slow `KIT.push`. White type with ONE accent colour (orange, `var(--accent)`); nothing else is coloured.
- Top: `.heading` with `.h` (the subject in condensed caps, 2-5 words: "RUNS IN THE LAST 5 OVERS",
  "INDIA'S MOST RUNS") and `.sh` (one spaced line of context: "NEEDING 68+ WITH 6 WICKETS DOWN"). It stays put
  while the figure below changes.
- The figure, in the middle (between 22% and 70% of the height; the bottom 25% stays for captions):
  - giant number: `.big` 220-320 px (`.big accent` for the payoff), counted up with KIT.count, a `.caps` label
    under it ("TEAMS TRIED", "TIMES A TEAM NEEDED"), and a second line in accent for the twist ("0 WON").
  - dot grid: `.dotgrid` (e.g. `style="left:140px;right:140px;top:640px"`), `KIT.grid("#g", n, cols)` with n <= 600;
    its height is rows x (width / cols), so pick cols to keep it under ~520 px (n 300-500 -> 25-30 cols) and
    clear of the number above and the label below,
    then `KIT.light(tl, "#g", t, 0, n)` for the tries and `KIT.light(tl, "#g", t2, 0, k, "hit")` for the few that
    matter, each on its words.
  - bars: `.vbars` with two or three `.col`s (`.v` value, `.b` bar with a height in px grown by scaleY from 0,
    `.l` label); `.col.hot` for the hero; values counted up.
  - ranked list: `.rank` with up to 5 `.row`s (`.n`, `.who` with `<b>` name and `<span>` place/year, `.tag`), rows
    slide in from the left one by one; `.row.top` on the record row, `.row.dim` on rows the voice dismisses
    ("LOST"); the tags flip as he says them.
  - split: `.halves` with two `.half`s (each its own photo) and in each `.lab` a `.caps` name, a `.big` number
    (accent on the hero) and a `.caps` line ("OFF 26 BALLS"); the second half fills in when he gets to that player.
  - then vs now: two `.panel` cards stacked, each with a small photo, a `.big` year and two `.caps` lines; the
    newer one gets the accent border.
- Motion: things appear on the words (expo.out, small rise); numbers count; dots light in sweeps. Hard cuts between
  beats; the photo push carries the motion. No sparks, no italics, no gold: this look is white and orange only.
