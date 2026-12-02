# CP5 - Balancing: Room 01

**Student:** Mohsin (100875639) · **Class:** CSCI 4160U Game Development

Three values in [`data/room01.json`](../data/room01.json) were retuned to shape the room's
difficulty. Nothing in the code changed; the values are data, loaded at boot by
[`src/room.py`](../src/room.py), so retuning never needs a recompile (the CP3 setup still holds).

## The shape I was tuning toward

Room 01 should be **flat and easy to move through, with one deliberate tension spike at the
sentry in the middle**. The difficulty should come from *routing past the sentry* (watching its
patrol and picking a moment to cross), not from running out of takes.

```
difficulty
   |              ___
   |             /   \        the sentry: time the crossing, or get chased
   |   _________/     \_________
   |  /                         \
   +------------------------------------> progress
     spawn        mid-room          exit
```

## What changed, and the evidence behind it

I measured the room with a small headless script,
[`tools/balance_check.py`](../tools/balance_check.py), that reuses the real sentry code
(`enemy.update_enemy`) against the room data, so these are numbers, not a feeling. Run it with
`.venv\Scripts\python tools\balance_check.py`.

| Value | Before | After | Why, from the numbers |
|---|---|---|---|
| `chase_speed` | 300 | **200** | Fleeing straight away at full speed, measured from the moment of detection: at **300** the sentry **catches you in 2.13 s** (the gap only closes, unevadable). At **200** you **escape in 4.65 s** and it gives up. Below `player_speed` (240), the chase is a threat you can beat, not an automatic catch. |
| `detect_radius` | 200 | **150** | Crossing the patrol line on row 7, checked across all 310 patrol phases: at **200**, **0 %** of timings get past unseen; there is no counterplay. At **150**, **16 %** of timings (50/310) get through, a window of about 0.8 s each patrol cycle, so a well-timed crossing is possible but not free. |
| `take_limit` | 4 | **3** | The puzzle needs **one afterimage at minimum** (one body holds plate `a` so another can take the open door to the exit). 4 left 3 spare takes; 3 leaves 2, still room for a mistake, but takes now mean something. |

`player_speed` stayed at **240**; it's the reference the other values are balanced against.

## Why this is the shape, not just "easier"

- The sentry went from **impossible to escape** (caught every time) to **escapable with effort**
  (about 4.6 s of fleeing to shake it): that is the tension spike being survivable, not removed.
- There was **no way to sneak past before** (seen on 100 % of timings); now there's a **real but
  narrow window**, which is the "route past it" skill the room is built around.
- Takes were tightened toward the true minimum so scarcity isn't the challenge; the sentry is.

The `chase_speed < player_speed` change also lines up the sentry with how
[`docs/cp4-ai.md`](cp4-ai.md) and the `enemy.py` comment always described it ("evadable"); the
old shipped value (300) had drifted above `player_speed` and contradicted that.

## Room 02: a harder variant, tuned the same way

[`data/room02.json`](../data/room02.json) ("The Gauntlet") is a second room that escalates the
difficulty *entirely through data*: same engine, same take limit, harder numbers. The game plays
Room 01 then advances into it (`room.room_sequence`). Run the harness on it with
`.venv\Scripts\python tools\balance_check.py room02.json`.

| Value | Room 01 | Room 02 | What it does to the difficulty |
|---|---|---|---|
| `chase_speed` | 200 | **250** | Above `player_speed` (240), so you **can't outrun it**; the harness shows the gap no longer opens (it slowly closes). Room 01 taught you the chase is escapable; Room 02 removes that safety net, so getting spotted costs you the take. |
| `detect_radius` | 150 | **210** | A bigger eye. Crossing the patrol line **at the door's row (row 7) is a 0 % window, a kill zone.** |
| `patrol_speed` | 170 | **230** | Sweeps its (longer, full-height) route faster, so the safe gaps come and go quicker. |
| `take_limit` | 3 | **3** | The *number* is unchanged, but Room 02 now has **two plates and two doors in series** (`a` opens door A, then `b` opens door B past it), so the structural minimum is **2 afterimages held at once**, not 1, leaving only a single spare take instead of two. Harder to route *and* harder to plan. |

**Still solvable, by evidence: it's a routing problem, not an impossible one.** Scanning a
rightward crossing of the patrol line at every row (same method as the sneak test) shows the window
depends entirely on *where* you cross:

```
row  7 (straight at the door):   0 %   <- kill zone, the obvious path
row  2 (top)                 :  39 %
row 13 (bottom)              :  50 %   <- widest window
```

So the room forces you to cross high or low (while the sentry is at the far end of its sweep) and
then travel the safe right-hand corridor (5 tiles from the patrol line, outside the 210 px eye) up to
the door and down to plate `a`. The plate sits far enough right that a body can hold it unseen.

**Hazards flank the patrol** (cols 9-13 across the middle rows) so a mistimed or panicked crossing
through the centre ends the take on spikes, not just on detection, and since `chase_speed` means you
can't outrun a sighting anyway, the only clean path is the timed crossing at an extreme row and the
hazard-free col-17 corridor. A breadth-first check over the floor tiles confirms spawn still reaches
plate `a`, the door, and both exits without ever touching a hazard; hard, but never a dead end.
Harder, deliberate, and measured, not "I cranked the numbers."
