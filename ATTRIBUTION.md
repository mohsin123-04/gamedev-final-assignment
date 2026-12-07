# Attribution

A running list of what in this project isn't mine and where I used AI. I keep it up to date as I
work rather than writing it all at the end.

## AI use

**Claude Code (Anthropic)** wrote or edited these files:

- `src/config.py`: engine constants (window, timestep); gameplay tuning removed when it moved to data/.
- `src/input.py`: `ActionSet` plus the keyboard and tape input sources.
- `src/entities.py`: the `Entity` data type and the shared `step()` simulation (speed is now passed in from data); collision only blocks entry into a newly-entered cell, so a shifting wall that reappears on top of a body no longer shoves/teleports it.
- `src/state.py`: the `Mode` state machine (`TITLE`/`PLAYING`/`PAUSED`/`ROOM_SOLVED`) and `GameState`; spawn, size and take limit read from the room; room-to-room progression; the armed start; death resets all banked takes; and `go_to_room` for the room-navigation arrows.
- `src/room.py`: the room loader (`Room` + `load_room`), parsing the tile grid into walls, hazards, exits, plates, doors, pulsing hazards, an optional vision cone per enemy and shifting walls; plus the campaign list (reordered to my call so Lockstep plays as room 3).
- `data/room02.json`: "The Gauntlet": the two-plates-at-once gate with phase-offset patrols and pulsing gates. Generated to my design.
- `data/room03.json`: "The Labyrinth": a carved maze with gates, hunters and shifting walls. Generated to my design; later carved a second escapable patrol into the right pocket (set back behind a pillar/wall screen) and tuned all three patrols to a shared detection/chase profile, verified escapable by headless simulation.
- `data/room04.json`: "The Wringer" (finale): a maze mixing rooms 2 and 3. Generated to my design; take limit set to 4 (its true minimum: three ghosts holding the scattered plates plus the live run).
- `data/room05.json`: "Crossroads": an open arena where the live run jukes a wall-respecting pursuer (slower than you, loses you behind cover) while banking two ghosts on two held plates and reaching the exit, with static spike traps the pursuer can herd you into. I set the brief across several playtests (make it genuinely distinct from room 1, a pursuer to juke instead of a line to time, fix the old guard clipping walls, add traps, widen the detect radius); Claude designed the layout, enemy tuning and trap placement and checked it structurally solvable.
- `data/room06.json`: "Tempo": a field of five interlocking pulsing diamond spike-rings, each flickering on its own beat, with two plates trapped inside diamonds (two ghosts) before the gate and the exit. I set the brief across several playtests (diamond trap lines leaning both ways, irregular timing, a second plate, plates placed inside the rings); Claude designed the layout and pulse phasing and verified it solvable by headless simulation.
- `data/room07.json`: "Lockstep": a top-to-bottom descent timing two shifting-wall bands and two wall-to-wall patrol lines (two fast guards each, sweeping opposite ways), with a ghost holding a plate at the bottom and a latched plate (strike once, stays open) up top. I set the brief across several playtests (move the plate off the spawn, speed the patrols, two paired patrol lines); Claude designed the layout and tuning and verified it solvable by headless simulation.
- `src/devices.py`: the grid-world rules: tile collision, plates wired to doors, static and pulsing hazards, shifting walls and their crush, and the exit check.
- `src/enemy.py`: the sentry's `PATROL`/`CHASE` state machine, patrol and chase movement, the catch, and an optional vision cone; pursuers collide with reappearing (shift) walls so they can't phase through one (knocked back, never carried forward, when a wall closes on them); and a pathfinded patrol/return so a pursuer that gives up a chase retraces the corridors to its post instead of sliding home through walls.
- `src/config.py` (window): the play field is a fixed 720 px tall with a HUD band added above and below it, so the window grew to fit them.
- `src/assets.py`: the boot-time asset loader (texture + sounds loaded once, before the loop); also loads the UI font (Cascadia Mono, see third-party assets below).
- `src/main.py`: the fixed-timestep loop and update/render split, all the drawing, and sound playback; loads the campaign and advances between rooms on solve; wires pursuer shift-wall collision; draws the bottom-right room-navigation arrows (hidden on the first/last room) with click handling to jump rooms; the title/start screen (name, pitch, controls; any key or click begins); a steady "CHASER" label/tint for relentless pursuers so the readout no longer flickers as the player crosses their vision cone; renders the play field through a `Camera2D` offset into the HUD bands so text and the nav arrows never sit on the grid; draws all text in the bundled UI font; and gives latched plates a distinct purple look plus a one-line hint so they don't read like hold plates.
- `tools/make_assets.py`: the generator script that produces the self-made assets below.
- `tools/balance_check.py`: the CP5 balancing harness that measures the room (escape / sneak / takes) from the shipped data.
- `docs/architecture.md`: the Checkpoint 2 architecture write-up.
- `docs/architecture-diagram.svg`: the one-page architecture diagram (data → state, the fixed-timestep loop, one update tick), drawn to the architecture I designed.
- `docs/cp4-ai.md`: the Checkpoint 4 write-up explaining the enemy's state machine and movement.
- `docs/cp5-balance.md`: the Checkpoint 5 balancing write-up (before/after values and the evidence).
- `docs/gdd.md`: drafted from my design notes.
- `README.md`, `data/README.md`, `assets/README.md`, `docs/postmortem.md`, this file: documentation.
- `store/store.md`: the Steam store-kit text (description, tags, similar games, requirements, content and AI notes), drafted to my design.
- `store/screenshots/*.png`: captured from the shipped game by a one-off render script (my own game output, upscaled to 1920×1080); no third-party content.

Written unaided: the choice of genre and twist, the decision to reject a
lab-activity-derived design, and the per-room design and balancing calls for the original four
rooms (the maze, the two-plates-at-once gate, trap placement and difficulty) decided from
playtesting. The three later rooms (Crossroads, Tempo, Lockstep) are an exception: I set each
one's brief, its place in the difficulty curve, and drove the designs through repeated playtest
feedback (e.g. turning Crossroads into a pursuer-juke arena, Tempo into a diamond-ring field, and
Lockstep's risk into paired wall-to-wall patrols), but Claude designed and tuned the actual grid
layouts, which I then reviewed and playtested.

## Third-party assets

The game uses one third-party asset: the UI font (below). Every other asset in `assets/` is my own
work, generated from scratch by `tools/make_assets.py` (no third-party art, sound or music is used in
the game):

- `assets/player.png`: 48×48 player/afterimage sprite, drawn with PIL. A light,
  near-white avatar so the game can tint it (red for the live player, blue for afterimages).
- `assets/reset.wav`: short blip played when a take is banked, synthesised with the Python
  stdlib `wave` module.
- `assets/exit.wav`: a short rising chime played when the room is solved, likewise synthesised.

Running `python tools/make_assets.py` regenerates all three, so you can check they're really mine.

### Font

- `assets/fonts/CascadiaMono.ttf`: **Cascadia Mono** by Microsoft, used for all in-game text.
  Licensed under the SIL Open Font License 1.1 (OFL), which permits bundling. Source:
  <https://github.com/microsoft/cascadia-code>.

### Trailer music

The store trailer (`store/trailer.mp4`) uses one third-party track as background music. It is not
part of the game or `assets/`:

- **"The Complex"** by **Kevin MacLeod** (incompetech.com). Licensed under Creative Commons
  Attribution 4.0 (CC BY 4.0), <https://creativecommons.org/licenses/by/4.0/>. Source:
  <https://incompetech.com/>. Used only as background music in the trailer.
