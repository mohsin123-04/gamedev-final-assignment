"""Room devices: pressure plates, doors and hazards, plus the solid-tile test used for collision.

Everything here is a pure function of the room data and the current body positions -- no state of
its own, no wall-clock, no RNG -- so it stays inside the deterministic simulation the afterimage
replay depends on. A "body" is anything with x, y, w, h (the live player or an afterimage).

Plate / door rule:
  - A plate is PRESSED while any body overlaps one of its cells.
  - A HELD door is open only while its plate is pressed (lowercase plate id, e.g. "a", drives the
    door of the matching uppercase letter "A").
  - A LATCHED door opens the moment its plate is first pressed and stays open for the rest of the
    take (ids listed in the room's "latched"). The caller tracks which latches have been struck.
"""
from __future__ import annotations

from room import Room


def _overlaps_cell(body, c: int, r: int, ts: int) -> bool:
    """True if the body's AABB overlaps tile (c, r). Used for devices you WANT easy to trigger
    (plates, doors, the exit): any touch counts."""
    return (
        body.x < (c + 1) * ts and body.x + body.w > c * ts and
        body.y < (r + 1) * ts and body.y + body.h > r * ts
    )


# A body may graze this many px into a LETHAL tile before it bites. Without it a 1px clip of a spike
# tile kills you, which reads as dying "right outside" the trap. The forgiveness only shrinks lethal
# hitboxes (hazards, pulses, shift-crush), never plates/doors/exit, so it can only make play kinder.
HAZARD_FORGIVE = 7


def _overlaps_cell_lethal(body, c: int, r: int, ts: int) -> bool:
    """Like _overlaps_cell but against the tile shrunk by HAZARD_FORGIVE on every side, so edge grazes
    are safe and you only die when you are meaningfully ON the trap tile."""
    m = HAZARD_FORGIVE
    return (
        body.x < (c + 1) * ts - m and body.x + body.w > c * ts + m and
        body.y < (r + 1) * ts - m and body.y + body.h > r * ts + m
    )


def pressed_plates(room: Room, bodies) -> set[str]:
    """The set of plate ids currently held down by at least one body."""
    held: set[str] = set()
    for pid, cells in room.plates.items():
        for (c, r) in cells:
            if any(_overlaps_cell(b, c, r, room.tile_size) for b in bodies):
                held.add(pid)
                break
    return held


def open_door_cells(room: Room, pressed: set[str], latched_open: set[str]) -> set[tuple[int, int]]:
    """Which door cells are open this tick, from the pressed plates and the struck latches."""
    cells: set[tuple[int, int]] = set()
    for cell, pid in room.door_cells.items():
        if pid in room.latched:
            if pid in latched_open:
                cells.add(cell)
        elif pid in pressed:
            cells.add(cell)
    return cells


def solid_at(room: Room, open_cells: set[tuple[int, int]], c: int, r: int) -> bool:
    """True if tile (c, r) blocks movement: outside the grid, a wall, or a closed door."""
    if c < 0 or r < 0 or c >= room.cols or r >= room.rows:
        return True
    if (c, r) in room.walls:
        return True
    if (c, r) in room.door_cells and (c, r) not in open_cells:
        return True
    return False


def any_at_exit(room: Room, bodies) -> bool:
    """True if any body has reached an exit cell (the room's win condition)."""
    ts = room.tile_size
    return any(
        _overlaps_cell(b, c, r, ts)
        for b in bodies for (c, r) in room.exit_cells
    )


def on_hazard(room: Room, body) -> bool:
    """True if the body is on a static hazard cell (which ends its take). Forgiving hitbox."""
    ts = room.tile_size
    return any(_overlaps_cell_lethal(body, c, r, ts) for (c, r) in room.hazards)


def pulse_lethal(room: Room, cell: tuple[int, int], tick: int) -> bool:
    """Is a pulsing-hazard cell up (lethal) at this tick? Pure function of the tick, so a replay
    sees exactly what the live take saw. The spikes are up for the first `pulse_on` ticks of each
    `pulse_period`-tick cycle, shifted by the cell's phase offset."""
    if room.pulse_period <= 0 or cell not in room.pulse_cells:
        return False
    off = room.pulse_phase.get(cell, 0)
    return (tick + off) % room.pulse_period < room.pulse_on


def active_pulse_cells(room: Room, tick: int) -> set[tuple[int, int]]:
    """The pulsing-hazard cells that are up (lethal) this tick."""
    return {cell for cell in room.pulse_cells if pulse_lethal(room, cell, tick)}


def on_pulse(room: Room, body, tick: int) -> bool:
    """True if the body is on a pulsing-hazard cell that is up (lethal) this tick. Forgiving hitbox."""
    ts = room.tile_size
    return any(_overlaps_cell_lethal(body, c, r, ts) for (c, r) in active_pulse_cells(room, tick))


def shift_solid(room: Room, cell: tuple[int, int], tick: int) -> bool:
    """Is a shifting-wall cell solid (blocking) at this tick? Pure function of the tick, like the
    pulse, so replays are deterministic. The wall is up (solid) for the first `shift_on` ticks of each
    `shift_period` cycle, shifted by the cell's phase offset; the rest of the cycle it is open floor.
    Unlike a pulse spike this only BLOCKS movement -- it is never lethal."""
    if room.shift_period <= 0 or cell not in room.shift_cells:
        return False
    off = room.shift_phase.get(cell, 0)
    return (tick + off) % room.shift_period < room.shift_on


def active_shift_cells(room: Room, tick: int) -> set[tuple[int, int]]:
    """The shifting-wall cells that are up (solid) this tick."""
    return {cell for cell in room.shift_cells if shift_solid(room, cell, tick)}


def crushed_by_shift(room: Room, body, tick: int) -> bool:
    """True if the body is caught inside a shifting wall that is up (solid) this tick -- a crush.
    Movement already treats a solid shift cell as a wall, so this only fires when a cell closes while
    the body is standing on it. Lethal, which both removes the 'embedded in a wall' jank and makes a
    mistimed shift gate a real trap."""
    ts = room.tile_size
    return any(_overlaps_cell_lethal(body, c, r, ts) for (c, r) in active_shift_cells(room, tick))
