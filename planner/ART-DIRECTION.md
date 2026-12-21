# Talking-video art direction

The picker exposes Auto (empty id), Half-screen, Creator + graphics and [Quiz](quiz.md). Quiz loads its own turn instructions. Auto and Creator + graphics share [photo direction](photo-direction.md) and keep the camera steady. Older ids still resolve for saved edits. Voice jobs keep the separate voice planner.

## What goes to the model

The planner combines [talking.md](talking.md), either [creator.md](creator.md) or the [Half-screen guide](styles/half-screen.md), the short index in [direction.py](../server/hfpipe/direction.py), and the creator's standing lessons. A local match on editing notes, script, existing choices and caption words selects zero to two short files from [looks](looks). Editing notes carry the highest weight. The model chooses individual shots using the index and those notes. This is a shortlist, so an unexpected choice may have only its one-line description. No additional model round trip, repository checkout, runtime network fetch or third-party tool is needed. Both providers see the same context. The cache key includes the chosen text.

- **paper** uses headline strips and torn clippings for a decision or evidence. **press** uses serif type and rules for an attributed statement.
- **axis** shows a common baseline only for a pair of comparable nonnegative numbers. Wickets, ranges and ambiguous units stay as text. **process** draws connected steps.
- **route** orders two known locations along a schematic path. Use a supplied document or map for real geography.
- **ink** holds a memory over brushwork and distant ridges. **film** puts a turning point in a narrow pool of light. **reveal** leaves space around a single announcement.

The app keeps titles, reveal times, proof images and speech editable. The PC renders the camera morph with the art as a single muted clip so the phone needs one main stream. Change the scene or crop by updating the plan and rendering again. Graphics in Half-screen use separate stills and editable labels. In full-frame portrait explanations an optional ground or swing illustration shares the scene clock. The engine never has to invent a score or obtain a map to fill space.

## Auto shot selection

[Auto](auto.md) has its own compact instructions alongside the common brief and short list of looks. Select the smallest composition that carries the idea. Give every moment a focus and hold it long enough to read. Use a real photo when it adds evidence, context or emotion. Keep captions on camera between headlines. For a specific comparison, the paper look supports a supplied photo in each row. Empty slots leave the full measure of the line for text.

Visual cues sampled from the five supplied reels informed the Auto brief. These are editing observations, without audio analysis or exact frame timings.

| Reference | Reusable choice |
|---|---|
| [Object demonstration](https://www.instagram.com/reel/DfhhDQ9SnJf/) | Keep a short label stable while the featured objects move around the speaker. |
| [Archive collage](https://www.instagram.com/reel/DeJ_gTHs-FB/) | Contrast full camera with a photo-led explanation. Keep speech compact alongside a dense image. |
| [Cricket geography](https://www.instagram.com/reel/Dg9BRejMpYb/) | Give real geography the screen, then return to action. Request actual evidence for a map. |
| [Presenter diagram](https://www.instagram.com/reel/Dg6hJQtBkEB/) | Treat the live camera as part of the explanation. Ease into a smaller rounded portrait and let one word lead the composition. |
| [Player and contract](https://www.instagram.com/reel/Dg9qvBvt4Np/) | Place a name against a lower contrast ramp, bring in a player image and reveal the amount later. Give the source photo room when it becomes the story. |

## Design reading

These are original CutAgent instructions and drawings. The linked material informed the editing decisions. No external skills, prompts, demos, logos, source code, services or licensed assets are bundled. This file is for maintainers and is never loaded by the planner.

| Reference | Application |
| --- | --- |
| [After Effects MCP](https://github.com/DaxPerera/after-effects-mcp) | Treat masks, transforms and lettering as separate responsibilities. |
| [Lemo Opuscar](https://github.com/lemomo-ai/lemo-opuscar/blob/HEAD/DIRECTOR.md) | Motivate the move with the story and inspect the shot at rest. |
| [Varg](https://github.com/vargHQ/skills/tree/HEAD/maps-and-data-motion) | Use source timing and an honest baseline for comparisons. |
| [Motion3D](https://github.com/maomyu/motion3d-mcp) | Keep discovery separate from detailed direction. No MCP service is used. |
| [Motion graphics skills](https://github.com/charlie947/motion-graphics-skills/tree/HEAD/skills/animated-chart) | Preserve labels and exact values throughout a reveal. |
| [Motion video director](https://github.com/mattypark/Motion-graphics-skill/tree/HEAD/skills/motion-video-director) | Check sampled frames before release. |
| [iArt motion](https://github.com/iart-ai/motion-skills) | Separate camera, supporting visuals and explanatory shots. Pick a single dominant movement. |
| [Vox editorial](https://github.com/jaredcassoutt/vox-editorial) | Use paper layers, staggered evidence and restrained depth. |
| [Huashu](https://github.com/alchaincyf/huashu-art-motion) | Let the paper show through the marks. Use an already composed first frame. |
| [Kinetic typography](https://github.com/iart-ai/kinetic-typography-skills) | Distinguish a headline reveal from the pace of reading a sentence. |
| [Map animation](https://github.com/iart-ai/map-animation-skills) | Anchor place labels and trace connections in order. |
