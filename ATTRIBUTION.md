# Attribution

A running list of what in this project isn't mine and where I used AI. I keep it up to date as I
work rather than writing it all at the end.

## AI use

**Claude Code (Anthropic)** wrote or edited these files:

- `src/config.py`: engine constants (window, timestep); gameplay tuning removed when it moved to data/.
- `src/input.py`: `ActionSet` plus the keyboard and tape input sources.
- `src/entities.py`: the `Entity` data type and the shared `step()` simulation (speed is now passed in from data).
- `src/state.py`: the `Mode` state machine and `GameState`; spawn, size and take limit read from the room; room-to-room progression; the armed start; and death resets all banked takes.
- `src/room.py`: the room loader (`Room` + `load_room`), parsing the tile grid into walls, hazards, exits, plates, doors, pulsing hazards, an optional vision cone per enemy and shifting walls; plus the campaign list.
- `data/room02.json`: "The Gauntlet": the two-plates-at-once gate with phase-offset patrols and pulsing gates. Generated to my design.
- `data/room03.json`: "The Labyrinth": a carved maze with gates, hunters and shifting walls. Generated to my design.
- `data/room04.json`: "The Wringer" (finale): a maze mixing rooms 2 and 3. Generated to my design.
- `src/devices.py`: the grid-world rules: tile collision, plates wired to doors, static and pulsing hazards, shifting walls and their crush, and the exit check.
- `src/enemy.py`: the sentry's `PATROL`/`CHASE` state machine, patrol and chase movement, the catch, and an optional vision cone.
- `src/assets.py`: the boot-time asset loader (texture + sounds loaded once, before the loop).
- `src/main.py`: the fixed-timestep loop and update/render split, all the drawing, and sound playback; loads the campaign and advances between rooms on solve.
- `tools/make_assets.py`: the generator script that produces the self-made assets below.
- `tools/balance_check.py`: the CP5 balancing harness that measures the room (escape / sneak / takes) from the shipped data.
- `docs/architecture.md`: the Checkpoint 2 architecture write-up.
- `docs/cp4-ai.md`: the Checkpoint 4 write-up explaining the enemy's state machine and movement.
- `docs/cp5-balance.md`: the Checkpoint 5 balancing write-up (before/after values and the evidence).
- `docs/gdd.md`: drafted from my design notes.
- `README.md`, `data/README.md`, `assets/README.md`, `docs/postmortem.md`, this file: documentation.

Written unaided: the choice of genre and twist, the decision to reject a
lab-activity-derived design, and the per-room design and balancing calls (the maze, the
two-plates-at-once gate, trap placement and difficulty) decided from playtesting.

## Third-party assets

None. Every asset in `assets/` is my own work, generated from scratch by
`tools/make_assets.py` (no third-party art, sound, font or music is used):

- `assets/player.png`: 48×48 player/afterimage sprite, drawn with PIL. A light,
  near-white avatar so the game can tint it (red for the live player, blue for afterimages).
- `assets/reset.wav`: short blip played when a take is banked, synthesised with the Python
  stdlib `wave` module.
- `assets/exit.wav`: a short rising chime played when the room is solved, likewise synthesised.

Running `python tools/make_assets.py` regenerates all three, so you can check they're really mine.
