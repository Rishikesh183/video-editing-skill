## Look: photo story (faceless cricket)

This video follows the creator's faceless references, studied frame by frame. Build each scene from these parts
and keep the same grammar in every scene so the video reads as one piece:

- Photo first. Most scenes show the beat's photo, either full-bleed (`<div class="bleed"><img src="assets/x.png"></div>`,
  the kit darkens its top and bottom so type reads on it) with a slow push (`KIT.push(tl, ".bleed img", 0, dur)`),
  or as a big rounded card (`.card-photo`) in the middle third with the numbers around it. Never a thumbnail.
- The top line: at the top-left (70 px in), a small `.kicker` (accent2 dash + spaced caps, e.g.
  "2ND ODI · WELLINGTON · 7 NOV 2026") and under it ONE headline sentence of 2-8 words in `.headline`, with the key
  words in the accent (`<span class="accent">`). Write it from the spoken words; Hinglish or Tenglish stays as
  spoken ("Kohli ka SENA record", "Itna bada kyun?"). It changes with each sentence; keep the same place.
- Numbers are the hero: a `.giant` number (180-300 px) for the one figure the voice is landing, counted up with
  KIT.count; a row of `.tile`s (big value + `.mono` label) for 2-4 related figures; `.pill`s for short facts
  ("Enters at 63/4", "Retired hurt", "Back in 48th over"); bar comparisons with `.bar` fills grown by scaleX
  (transformOrigin left) and values at their ends. Accent for the hero figure, `--bad` red for a collapse or a
  low score, muted grey for the comparison.
- Cut-outs: when the image is a player cut-out (transparent PNG), stand him at a side over a giant number or
  headline (he overlaps the bottom of the type).
- Credits: a tiny `.credit` line in a bottom corner when the brief names a photo source.
- Motion: photos push slowly the whole scene; type and tiles land with expo.out on the words that say them;
  numbers count up as they are said. Nothing bounces.
