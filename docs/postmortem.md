# Postmortem

Written at the end from a log I kept as I went, so the reasons are the ones I had at the
time, not ones reconstructed in December. The running log is at the bottom; the sections
below are the summing-up.

Afterimage is a top-down puzzle game. You are the only worker left in a facility built for a
whole crew, so you borrow your past selves: every run is recorded, and when you reset a room
your run plays back as a translucent "afterimage" that repeats your inputs frame for frame. A
ghost is a solid body, so it can stand on a pressure plate to hold a door, or block a gap,
while the live you does the next part. You solve a room by layering enough takes that one of
you finally reaches the exit, inside a take limit.

## What went right

**1. Deciding on determinism before writing gameplay.** The whole mechanic rests on a replay
being identical every time: fixed 1/60 s timestep, no wall-clock, no unseeded randomness, and
input stored as a value (an `ActionSet`) rather than read from the keyboard inside the
simulation. I set those as constraints on day one (see `docs/architecture.md`) instead of
retrofitting them. The payoff was direct: an afterimage is a pure function of its tape, so the
same code moves the live player and replays a ghost, and three ghosts solving a room together
stay in lockstep. When a sync bug did appear (below), the fix stayed inside this model rather
than forcing a redesign.

**2. Data-driven rooms and enemies.** A room is a JSON file: a tile grid plus devices and
enemy specs, loaded by `src/room.py`. Entities are plain data advanced by one shared `step()`.
This made content and balancing cheap and measurable. I added a second patrol to Room 3, tuned
all three patrols, and built the whole seven-room campaign by editing data, not engine code; the
final three rooms (Crossroads, Tempo, Lockstep) were slotted into the campaign without touching a
line of the engine, which is the data-driven payoff in one sentence. Because the sentry and device
logic is reusable, I could check each room with a headless harness that runs the real code against
the room data -- the later rooms were each verified solvable by simulating the actual solve before
they shipped. Balancing became numbers, not a feeling (`docs/cp5-balance.md`).

**3. Keeping the scope to one verb.** The game has exactly one mechanic: reset-and-record. No
new abilities were ever added. All of the difficulty comes from what each room asks of that one
verb (hold two plates at once, cross a patrol line, thread a maze, time a dash through pulsing
spikes, latch a door open and leave, cross a bridge that is only there half the time). Even the
three rooms added last introduced no new ability -- they only recombine devices the engine already
had. That discipline is the main
reason the game is finished, coherent, and playable end to end by the deadline rather than a
pile of half-built systems.

## What went wrong

**1. An afterimage could freeze partway through its replay.** A playtester's banked ghost would
move for a moment and then stop, so a take he was relying on to hold a plate became dead weight
and read like a glitch. The cause was that idle frames were being trimmed off each take when it
was banked, which shifted that ghost's timing relative to the others and broke the sync the
mechanic depends on. I fixed it by banking every take untrimmed, aligned to tick 0, so all
ghosts share one clock. The deeper cause (how the recording handles leading idle frames) is
noted as future work rather than rewritten this close to the deadline.

**2. The design documents fell behind the game.** The GDD, the CP2 architecture write-up, and
the CP4 notes all still describe a jumping platformer (jump, coyote time, an `on_ground` flag).
Early on I pivoted the movement to top-down, eight-direction, because it suited a layering
puzzle far better than a platformer did. The pivot was the right call, but I did not go back and
bring the earlier docs into line with it, so they now read as out of date.

**3. Balancing the enemies was fiddly.** Tuning the patrols to be fair but tense took many
passes, and one late experiment (letting a patrol detect through walls) made a room almost
unbeatable. The CP5 test harness caught it before it shipped, but only because I remembered to
re-run it on the changed room. The lesson is that the check needs to run on every change, not
just the ones I think are risky.

## Known bugs

- **Corner-grazing.** A chasing enemy can still clip the corner of a wall tile slightly at a
  tight turn. It never lets an enemy pass through a wall, and it does not affect solvability; it
  is a small visual roughness left after several collision fixes.
- **Leading-idle-frame recording.** The ghost-freeze fix (bank untrimmed) removes the symptom,
  but the underlying recording still treats leading idle frames in a way I would rather rewrite.
  Workaround if it is ever seen again: start moving at the very top of a take.

## What I would do differently

- **Keep the design docs in step with the build.** The top-down pivot should have been written
  back into the GDD and architecture notes the week it happened.
- **Automate the balance check.** The harness existed from CP5; it should have run on every data
  change automatically, not on memory, so a regression like the through-wall patrol could never
  reach a build.
- **Rework how takes are recorded.** Removing the idle-frame trimming entirely, rather than
  banking around it, would close the ghost-timing bug at the root.

## AI disclosure

I used Claude Code (Anthropic) as a coding assistant. It wrote and edited the engine files and
generated the room data; the full file-by-file list is in `ATTRIBUTION.md`. The core design
decisions are mine and were made from playtesting: the genre and the recording twist, the choice
to reject a lab-activity-derived platformer, the determinism constraints, the layouts of the
original four rooms, and the balancing calls (trap placement, detection radii, take limits). The
three rooms added last (Crossroads, Tempo, Lockstep) are the exception worth naming plainly: I set
each one's brief and its slot in the difficulty curve, but Claude designed the actual grid layouts
and tuning, which I then reviewed and playtested. No new mechanic came with them -- they recombine
devices the engine already had. I can explain any line in the project and why it is there. The
three art/sound assets are my own, generated by `tools/make_assets.py`; the one third-party asset in
the game is the UI font (Cascadia Mono, SIL OFL), used for on-screen text. No third-party art, sound
or music is used in the game itself (the store trailer uses one CC-BY music track). Both are credited
in `ATTRIBUTION.md`.

---

## Running log

**2026-09-23** Concept locked: Afterimage, a recording/afterimage puzzle. Rejected a straight
platformer as too close to the Chapter 4 lab activity, and rejected several simpler concepts
(grid puzzle, dodge) for having too little to put in `data/` and no room to grow to December.
The determinism requirement (fixed timestep, no unseeded RNG, input as a value) is a design
constraint from day one rather than something to retrofit; if that turns out to be wrong, this
is the entry to revisit.

**2026-09-23** Repository set up to the required shape. Python + raylib (`pyray`) chosen over
the course's default Odin + raylib: the framework requirement is satisfied either way, and I am
faster in Python. Toolchain verified by running a movement spike.

**2026-11-03** CP4 (AI). Added the sentry: a two-state machine (PATROL/CHASE) with a hybrid of
scripted waypoints and seek steering (`src/enemy.py`, written up in `docs/cp4-ai.md`). The
design question was how an enemy belongs in a combat-less puzzle game at all; the answer was to
make it feed the core verb: catching the live player triggers the existing `reset_take()`, so a
caught take becomes a dead afterimage. Deliberately did **not** reach for A\*: the rooms at that
point were open and single-screen, so a straight seek was the honest fit and the rubric's
warning about A\*-for-show applied directly. (When Room 3 later added interior walls, grid BFS
was added just for that maze, which is the condition CP4 said would justify it.)

**2026-11-27** CP5/CP6. Balanced Room 1 and 2 from measured numbers (`tools/balance_check.py`,
`docs/cp5-balance.md`): dropped `chase_speed` 300→200 so the chase is escapable, tightened
`detect_radius` and `take_limit`. Playtested with two friends (`docs/cp6-playtest.md`): found
the afterimage-freeze bug and an "unfair" spike density, and that difficulty was front-loaded
(hard until the route is found, easy after). Feature freeze from 2026-11-27: bug-fixing and
polish only.

**2026-12** Final push. Built out the campaign to four rooms (added "The Labyrinth" and "The
Wringer"), gave pursuers collision against the reappearing shift walls, added the pathfinded
return-to-post, added the bottom-right room-navigation arrows, set the Wringer's take limit to its
true minimum (4), and steadied the relentless-pursuer label to a single "CHASER" so it no longer
flickers as the player crosses its vision cone.

**2026-12-06** Added three more rooms to smooth the difficulty curve and bring the campaign to
seven, then reworked them hard through playtesting. My first drafts were too safe, so I pushed each
somewhere distinct: Crossroads became an open arena where you juke a wall-respecting pursuer around
cover and static traps while banking two ghosts; Tempo became a field of interlocking pulsing
diamond spike-rings with two plates trapped inside them; and Lockstep became a top-to-bottom descent
timing two shifting-wall bands and two wall-to-wall patrol lines, keeping its latched plate. I set
each room's brief and drove the designs through repeated playtest notes; Claude designed the grids
and tuning, and each was verified solvable by simulating its actual solve headlessly (the pursuer
room by structural reachability plus a tuned-fair pursuer, since juking is a human-skill check).
The final play order is Antechamber -> Crossroads -> Lockstep -> The Gauntlet -> Tempo -> The
Labyrinth -> The Wringer. Because rooms are pure data and the campaign is just an ordered list
(`ROOM_FILES`), reordering cost no engine changes; I dropped the room numbers from the on-screen
names so the HUD's "ROOM x/7" is the single source of truth for order. Two presentation fixes landed
alongside: the HUD now sits in bands above and below the play field (the grid is drawn through a
`Camera2D`) instead of on top of it, and all text uses a bundled, far more legible font
(Cascadia Mono, OFL) instead of raylib's default.
