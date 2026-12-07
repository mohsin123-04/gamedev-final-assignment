# data/

Tuning and level values that get loaded at runtime instead of being hardcoded. `src/room.py`
(`load_room`) reads them once at boot and hands back a `Room`.

## The rooms (a campaign)

There is more than one room, and the list of them is data too. `src/room.py` holds `ROOM_FILES`,
the ordered sequence the game plays through. **Play order is the list order**, not the file
numbers, so a room can slot anywhere in the campaign without renaming files. Solve a room and the
game advances to the next; solve the last and it loops back to the first. **Adding a room is a data
change**: write a `roomNN.json` in the same format and add its name to `ROOM_FILES` where you want
it to appear. The on-screen names carry no numbers; the HUD's "ROOM x/7" is the source of truth for
order.

The campaign, in play order:

1. `room01.json`: "Antechamber", the first room (the core loop: one plate, one sentry).
2. `room05.json`: "Crossroads", an open arena: juke a wall-respecting pursuer around cover and
   static traps while banking two ghosts on two held plates.
3. `room07.json`: "Lockstep", a top-to-bottom descent timing two shifting-wall bands and two
   wall-to-wall patrol lines, with a held plate at the bottom and a latched plate (strike once,
   stays open) up top.
4. `room02.json`: "The Gauntlet", a deliberately harder variant; the sentries are faster, see
   further, and chase *above* player speed (so they can't be outrun), while the take limit stays
   tight. The difficulty is in routing past them. Evidence in
   [`../docs/cp5-balance.md`](../docs/cp5-balance.md).
5. `room06.json`: "Tempo", a field of five interlocking pulsing diamond spike-rings with two plates
   trapped inside them, timed through to the gate and exit.
6. `room03.json`: "The Labyrinth", a shifting maze with relentless pursuers.
7. `room04.json`: "The Wringer", the finale: three scattered plates and two relentless pursuers.

## `room01.json`

A room is a tile grid (the level layout) plus some tuning numbers. Both are data, so you can edit
the file, run the game again, and see it change without touching any code.

### Three numbers you can change to see the behaviour change

| Key | What it does | Try it |
|---|---|---|
| `player_speed` | How fast every body moves, in pixels per second (the live player and all the afterimages). At 240 that works out to 4.0 px per tick. | Set it to `480` and everything moves twice as fast; `120` and it's half speed. |
| `take_limit` | How many afterimages you get before the room resets. The HUD shows it as `TAKES: n / limit`. | Set it to `2` and the room restarts after two resets instead of three. |
| `enemy.detect_radius` | How close a body has to get before the sentry notices it and starts chasing. It's inside the `enemy` block. | Bump it to `400` and the sentry sees you from way across the room; drop it to `80` and you can sneak past. |

The other top-level keys are data too: `tile_size` (pixels per grid cell), `player_size` (the
body's hitbox), and `latched` (which plates stay down once you step on them).

### The level is the grid

`grid` is a list of strings that all have to be the same length. Each character is one tile. This
is what replaced the old `exit_x` number from CP3. The exit, the walls and the hazards are all
just positions in the grid now, so editing the map counts as a data change on its own.

```
#  wall (solid)        .  or space  floor
S  spawn (one)         E  exit  (reach any to solve)
^  hazard (ends a take)
a-z  pressure plate    A-Z  door, opened by the plate with the same letter
```

Plates and doors match up by letter, so plate `a` opens door `A`. Move the `E` tiles, knock out a
`#` to open a path, or shift the `^` hazards, then run the game again and the room is different.

Two more devices are timed on the take's clock (and so stay deterministic on replay):

- **Pulsing hazards.** A digit `1`-`9` in the grid is a spike tile that cycles safe <-> lethal.
  A `pulse` block gives the cycle (`period`), how long it is up (`on`), and a per-digit tick
  `phases` offset so lanes fire out of step. Tempo (`room06.json`) is built on one.
- **Shifting walls.** A `shift` block lists `cells` as `[col, row, phase]` that cycle open <->
  solid (`period` / `on`). They block movement when up and crush a body caught inside; they are
  never in the grid itself. The Labyrinth and Lockstep (`room07.json`) use them as timed gates.
- **Latched plates.** A plate id listed in the top-level `latched` array opens its door the moment
  it is first struck and keeps it open for the rest of the take, instead of only while held down.
  Lockstep uses one.

### `enemy` (CP4)

An optional block that drops one sentry into the room. Leave it out and there's no enemy. Its
settings live in the data file for the same reason everything else does: the AI is tuned here, not
in code. There's more on how it works in [`docs/cp4-ai.md`](../docs/cp4-ai.md).

| Key | What it does |
|---|---|
| `spawn_x`, `spawn_y`, `size` | Where the sentry starts and how big its hitbox is. |
| `patrol_speed` | Speed along its waypoint route while patrolling. |
| `chase_speed` | Speed while chasing a body. It's set below `player_speed` (200 vs 240 as shipped) so the chase is something you can outrun rather than a guaranteed catch. See the balancing notes in [`docs/cp5-balance.md`](../docs/cp5-balance.md). |
| `detect_radius` | A body this close switches the sentry from patrol to chase. |
| `lose_radius` | It only gives up and goes back to patrol once everything is past this bigger radius. The gap between the two radii stops it flickering between states. |
| `give_up_ticks` | How many ticks in a row with nothing inside `lose_radius` before it goes back to patrolling (90 ticks is 1.5 seconds at 60 fps). |
| `waypoints` | The patrol route, a list of `[x, y]` points it walks in order and loops. |

### Numbers, for reference

```
player_speed   120 -> 2.0 px/tick     240 -> 4.0 px/tick     480 -> 8.0 px/tick
take_limit       2 -> restarts after 2 takes     4 -> after 4
detect_radius  a body inside this radius switches the sentry from patrol to chase
```
