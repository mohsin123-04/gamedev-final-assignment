"""Rooms as data: a room is a character grid plus tuning values, loaded from data/ at boot.

The grid is the level. Each character is one tile:
    #  wall (solid)            .  or space  floor
    S  spawn (one)             E  exit  (reach any to solve)
    ^  hazard (ends a take)
    a-z  pressure plate        A-Z  door, opened by the plate of the same letter
Plate/door ids pair by letter: plate "a" drives door "A". Plates in the "latched" list stay open
once struck; the rest hold open only while a body stands on them. Loaded once at boot (the CP3
"rooms are data" move), then handed to GameState.
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

from enemy import EnemySpec   # the sentry's tuning is loaded from room data too (CP4)

# data/ sits next to src/, both under the repo root (or under sys._MEIPASS in a PyInstaller build).
_BASE = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
DATA_DIR = _BASE / "data"
DEFAULT_ROOM = DATA_DIR / "room01.json"

# The campaign: the ordered list of room files the game plays through. Adding a room is a data
# change -- drop a roomNN.json in data/ and list it here; no gameplay code has to change.
ROOM_FILES = [
    "room01.json",   # 1. Antechamber   - the core loop (one plate, one sentry)
    "room05.json",   # 2. Crossroads    - juke a wall-respecting hunter while banking two ghosts
    "room07.json",   # 3. Lockstep      - latched plate + shifting-wall bands + wall-to-wall patrols
    "room02.json",   # 4. The Gauntlet  - series doors + out-of-phase patrols + pulses
    "room06.json",   # 5. Tempo         - a field of pulsing diamond spike-rings
    "room03.json",   # 6. The Labyrinth - a shifting maze with relentless pursuers
    "room04.json",   # 7. The Wringer   - the finale: three plates and two relentless pursuers
]


def room_sequence() -> list[Path]:
    """The campaign rooms as paths, in play order."""
    return [DATA_DIR / name for name in ROOM_FILES]


@dataclass(frozen=True)
class Room:
    """One room: its grid of devices plus the values that tune it. Immutable once loaded."""
    name: str
    tile_size: int
    cols: int
    rows: int

    # --- tuning (data/README.md) ---
    player_speed: float      # pixels/second every body (player + afterimages) moves at
    take_limit: int          # afterimages allowed before the room resets itself
    player_size: int

    # --- geometry, parsed from the grid (tile coordinates) ---
    spawn_x: float
    spawn_y: float
    walls: frozenset = frozenset()
    hazards: frozenset = frozenset()
    exit_cells: frozenset = frozenset()
    plates: dict = field(default_factory=dict)        # plate id -> list of (c, r) cells
    door_cells: dict = field(default_factory=dict)    # (c, r) -> plate id that opens it
    latched: frozenset = frozenset()                  # plate ids whose doors latch open

    # --- pulsing hazards: spike tiles that cycle safe <-> lethal on a fixed cadence ---
    # Lethal is a pure function of the take's tick, so replays stay deterministic. A cell marked
    # with a digit 1-9 in the grid belongs to that phase group; the group's tick offset comes from
    # the "pulse" block. pulse_period <= 0 disables them (the tiles then read as plain floor).
    pulse_cells: frozenset = frozenset()              # every pulsing tile
    pulse_phase: dict = field(default_factory=dict)   # (c, r) -> tick offset within the cycle
    pulse_period: int = 0                             # full cycle length in ticks
    pulse_on: int = 0                                # ticks per cycle the spikes are up (lethal)

    # --- shifting walls: tiles that cycle open (floor) <-> solid (wall) on a fixed cadence. Like the
    # pulse, solidity is a pure function of the take's tick, so replays stay deterministic -- but a
    # shift cell BLOCKS movement when up, it is not lethal. Drives the "shifting maze". Cells come from
    # a "shift" block in the room data ([[c, r, phase_offset], ...]); period <= 0 disables them.
    shift_cells: frozenset = frozenset()
    shift_phase: dict = field(default_factory=dict)   # (c, r) -> tick offset within the cycle
    shift_period: int = 0
    shift_on: int = 0                                 # ticks per cycle the wall is up (solid)

    # --- CP4: the room's sentries. A room may have zero, one, or several. ---
    enemies: tuple = ()

    @property
    def enemy(self) -> EnemySpec | None:
        """The first sentry, or None. Kept for single-sentry callers (and the balance tool)."""
        return self.enemies[0] if self.enemies else None


def _load_enemy_spec(e: dict) -> EnemySpec:
    """Build one EnemySpec from an enemy block."""
    return EnemySpec(
        spawn_x=float(e["spawn_x"]),
        spawn_y=float(e["spawn_y"]),
        size=int(e["size"]),
        patrol_speed=float(e["patrol_speed"]),
        chase_speed=float(e["chase_speed"]),
        detect_radius=float(e["detect_radius"]),
        lose_radius=float(e["lose_radius"]),
        give_up_ticks=int(e["give_up_ticks"]),
        waypoints=[(float(p[0]), float(p[1])) for p in e["waypoints"]],
        pursuer=bool(e.get("pursuer", False)),   # a Warden pathfinds toward the player while chasing
        start_chasing=bool(e.get("start_chasing", False)),   # begin in CHASE: relentless from frame 1
        guard=bool(e.get("guard", False)),       # pursuer guards your next objective when it loses sight
        los_lose=bool(e.get("los_lose", False)),  # pursuer only keeps you in line-of-sight (jukeable)
        # optional sight cone, authored in degrees (full width). Omitted => 360 => omnidirectional,
        # so older rooms are unchanged. Stored as a half-angle in radians for the dot-product test.
        vision_half_angle=math.radians(float(e.get("vision_cone_deg", 360.0)) / 2.0),
    )


def _load_enemies(d: dict) -> tuple:
    """Load the room's sentries: an "enemies" list (several), a single "enemy" block, or none."""
    if "enemies" in d:
        return tuple(_load_enemy_spec(e) for e in d["enemies"])
    if "enemy" in d:
        return (_load_enemy_spec(d["enemy"]),)
    return ()


def load_room(path: Path = DEFAULT_ROOM) -> Room:
    """Read a room data file, parse its grid into devices, and build a Room."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)

    grid: list[str] = d["grid"]
    rows = len(grid)
    cols = len(grid[0])
    if any(len(line) != cols for line in grid):
        raise ValueError(f"{path.name}: all grid rows must be the same length ({cols})")

    ts = int(d["tile_size"])
    player_size = int(d["player_size"])

    walls: set = set()
    hazards: set = set()
    exit_cells: set = set()
    plates: dict = {}
    door_cells: dict = {}
    pulse_by_group: dict = {}   # digit char -> list of cells in that phase group
    spawn = None

    for r, line in enumerate(grid):
        for c, ch in enumerate(line):
            cell = (c, r)
            if ch == "#":
                walls.add(cell)
            elif ch == "^":
                hazards.add(cell)
            elif ch == "E":
                exit_cells.add(cell)
            elif ch == "S":
                spawn = cell
            elif ch.isdigit():
                pulse_by_group.setdefault(ch, []).append(cell)
            elif ch.islower() and ch.isalpha():
                plates.setdefault(ch, []).append(cell)
            elif ch.isupper() and ch.isalpha():
                door_cells[cell] = ch.lower()
            # "." or " " is floor: nothing to record

    # pulsing-hazard config: a "pulse" block gives the cycle length, how long the spikes stay up,
    # and a per-group tick offset so different lanes fire out of phase.
    pulse_cfg = d.get("pulse", {})
    pulse_period = int(pulse_cfg.get("period", 0))
    pulse_on = int(pulse_cfg.get("on", 0))
    phases = pulse_cfg.get("phases", {})
    pulse_phase: dict = {}
    pulse_cells: set = set()
    for grp, cells in pulse_by_group.items():
        off = int(phases.get(grp, 0))
        for cell in cells:
            pulse_phase[cell] = off
            pulse_cells.add(cell)

    # shifting-wall config: a "shift" block gives the cadence and the cells, each with its own phase
    # offset so different passages open and close out of step. A cell is solid for the first
    # `shift_on` ticks of each `shift_period`-tick cycle (plus its offset), and open floor otherwise.
    shift_cfg = d.get("shift", {})
    shift_period = int(shift_cfg.get("period", 0))
    shift_on = int(shift_cfg.get("on", 0))
    shift_phase: dict = {}
    shift_cells: set = set()
    for entry in shift_cfg.get("cells", []):
        sc_, sr_, off = int(entry[0]), int(entry[1]), int(entry[2])
        shift_cells.add((sc_, sr_))
        shift_phase[(sc_, sr_)] = off

    if spawn is None:
        raise ValueError(f"{path.name}: grid has no spawn 'S'")
    if not exit_cells:
        raise ValueError(f"{path.name}: grid has no exit 'E'")

    sc, sr = spawn
    spawn_x = sc * ts + (ts - player_size) / 2.0   # centre the body in its spawn tile
    spawn_y = sr * ts + (ts - player_size) / 2.0

    return Room(
        name=d["name"],
        tile_size=ts,
        cols=cols,
        rows=rows,
        player_speed=float(d["player_speed"]),
        take_limit=int(d["take_limit"]),
        player_size=player_size,
        spawn_x=spawn_x,
        spawn_y=spawn_y,
        walls=frozenset(walls),
        hazards=frozenset(hazards),
        exit_cells=frozenset(exit_cells),
        plates={pid: list(cells) for pid, cells in plates.items()},
        door_cells=door_cells,
        latched=frozenset(d.get("latched", [])),
        pulse_cells=frozenset(pulse_cells),
        pulse_phase=pulse_phase,
        pulse_period=pulse_period,
        pulse_on=pulse_on,
        shift_cells=frozenset(shift_cells),
        shift_phase=shift_phase,
        shift_period=shift_period,
        shift_on=shift_on,
        enemies=_load_enemies(d),
    )
