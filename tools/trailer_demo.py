# -*- coding: utf-8 -*-
"""Hands-off trailer playthrough for Afterimage.

Generates a verified auto-solve of Room 1 (the core loop: run to a plate, reset so your
past self holds it, then walk through the opened door to the exit), then plays it back on
screen -- title card, the solve, and a short look at the maze room -- so you can screen-record
a clean trailer without playing live. The solve is produced by simulating the REAL game
engine, so what you watch is exactly what was verified.

    python tools/trailer_demo.py            # windowed playback to record
    python tools/trailer_demo.py --verify   # headless: just prove the solve works

No repo state is changed; this is a dev/recording tool like tools/balance_check.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import pyray as rl  # noqa: E402

import devices  # noqa: E402
from input import ActionSet  # noqa: E402
from room import load_room, room_sequence  # noqa: E402
from state import GameState, Mode  # noqa: E402
import main as game  # noqa: E402

DT = 1.0 / 60.0


class Ctl:
    """A live-player input source whose current ActionSet is set each tick by the controller."""
    def __init__(self) -> None:
        self.cur = ActionSet()

    def poll(self) -> ActionSet:
        return self.cur


def _center(e) -> tuple[float, float]:
    return e.x + e.w / 2.0, e.y + e.h / 2.0


def _seek(e, target: tuple[float, float], dead: float = 4.0) -> tuple[ActionSet, bool]:
    cx, cy = _center(e)
    dx, dy = target[0] - cx, target[1] - cy
    reached = abs(dx) <= dead and abs(dy) <= dead
    return ActionSet(right=dx > dead, left=dx < -dead, down=dy > dead, up=dy < -dead), reached


def _cell_center(cell, ts: float) -> tuple[float, float]:
    c, r = cell
    return (c + 0.5) * ts, (r + 0.5) * ts


def _fresh(rooms, i: int, ghost_tape=None) -> GameState:
    st = GameState.new(rooms[i], rooms=rooms, room_i=i)
    if ghost_tape is not None:
        st.tapes = [list(ghost_tape)]
        st._rebuild_entities()
    return st


def _run_waypoints(st, waypoints, start_wait, max_ticks, stop, tail_idle=0):
    """Drive the live player through `waypoints`; return (status, tape). status in
    {"solved","onplate","done","caught","timeout"}."""
    ctl = Ctl()
    st.player.source = ctl
    wp = 0
    for t in range(max_ticks):
        a = ActionSet()
        if t >= start_wait and wp < len(waypoints):
            a, reached = _seek(st.player, waypoints[wp])
            if reached:
                wp += 1
        ctl.cur = a
        game.update(st, DT)
        if st.caught:
            return "caught", list(st.current_tape)
        if stop == "solve" and st.mode == Mode.ROOM_SOLVED:
            return "solved", list(st.current_tape)
        if stop == "plate" and wp >= len(waypoints):
            for _ in range(tail_idle):          # settle on the plate so the ghost holds it
                ctl.cur = ActionSet()
                game.update(st, DT)
                if st.caught:
                    return "caught", list(st.current_tape)
            return "onplate", list(st.current_tape)
    return "timeout", list(st.current_tape)


def solve_room1(rooms):
    """Return (tape1, tape2) that solve Room 1, verified by simulation, or None.

    The sentry patrols the middle column (col 11) up and down, and the only way into the exit
    corridor is the door at rows 7-8. Crossing that column at mid-height is a coin-flip against the
    sentry, and you can't wait for a safe moment because idling freezes the whole sim (the armed
    start). So BOTH runs go up and over the TOP of the column -- where the sentry only ever is for
    an instant -- and come down the far-right side, well outside its detection radius. No timing
    search needed; the geometry does the work.
    """
    r = rooms[0]
    ts = r.tile_size
    plate_cell = r.plates["a"][0]           # 'a' at col 16, row 2 (top-right of the main room)
    px, py = _cell_center(plate_cell, ts)
    exit_cell = sorted(r.exit_cells)[0]     # 'E' in the right corridor, row 7
    ex, ey = _cell_center(exit_cell, ts)
    sx = r.spawn_x + r.player_size / 2.0
    top_y = 1.5 * ts                        # row 1: above the sentry's topmost point
    down_col_x = px                         # col 16: 5 tiles right of the sentry, always out of range

    # Take 1: up, across the top, down onto the plate. The ghost will sit here holding the door open.
    wp1 = [(sx, top_y), (px, top_y), (px, py)]
    # Take 2: up, across the top, down the far-right column to row 7, then right through the (now open)
    # door to the exit.
    wp2 = [(sx, top_y), (down_col_x, top_y), (down_col_x, ey), (ex, ey)]

    st = _fresh(rooms, 0)
    status, tape1 = _run_waypoints(st, wp1, 0, 600, stop="plate", tail_idle=16)
    if status != "onplate" or "a" not in devices.pressed_plates(st.room, [st.player]):
        return None
    st2 = _fresh(rooms, 0, ghost_tape=tape1)
    status2, tape2 = _run_waypoints(st2, wp2, 0, 900, stop="solve")
    if status2 != "solved":
        return None
    return tape1, tape2


def scenic_room3(rooms, max_ticks=300):
    """A short, safe wander in the maze room to show the enemies moving; truncated before any catch."""
    i = min(2, len(rooms) - 1)
    r = rooms[i]
    ts = r.tile_size
    sx, sy = r.spawn_x + r.player_size / 2.0, r.spawn_y + r.player_size / 2.0
    # a gentle there-and-back near spawn; direction chosen below by what survives
    routes = [
        [(sx + 3 * ts, sy), (sx, sy)],
        [(sx, sy + 3 * ts), (sx, sy)],
        [(sx - 3 * ts, sy), (sx, sy)],
        [(sx, sy - 3 * ts), (sx, sy)],
    ]
    best = []
    for route in routes:
        st = _fresh(rooms, i)
        status, tape = _run_waypoints(st, route, 0, max_ticks, stop="none")
        if status == "caught":
            tape = tape[: max(0, len(tape) - 24)]     # cut well before the catch
        if len(tape) > len(best):
            best = tape
    return i, best


def _enc(tape):
    return [(1 if a.up else 0) | (2 if a.down else 0) | (4 if a.left else 0) | (8 if a.right else 0) for a in tape]


def verify():
    rooms = [load_room(p) for p in room_sequence()]
    sol = solve_room1(rooms)
    if not sol:
        print("FAIL: no Room 1 auto-solve found")
        return 1
    tape1, tape2 = sol
    ri, scenic = scenic_room3(rooms)
    print(f"OK: Room 1 solved. take1={len(tape1)} ticks, take2={len(tape2)} ticks "
          f"({(len(tape1)+len(tape2))/60:.1f}s of solve). scenic room {ri+1}={len(scenic)} ticks.")
    return 0


# ----------------------------------------------------------------- windowed playback ---

def play():
    rooms = [load_room(p) for p in room_sequence()]
    sol = solve_room1(rooms)
    if not sol:
        print("Could not generate the solve; aborting.")
        return
    tape1, tape2 = sol
    scenic_i, scenic = scenic_room3(rooms)

    from config import TITLE, WINDOW_W, WINDOW_H  # noqa: E402
    from assets import Assets  # noqa: E402
    rl.is_window_focused = lambda: True            # never show the CLICK-TO-PLAY banner
    rl.init_window(WINDOW_W, WINDOW_H, TITLE)
    rl.init_audio_device()
    rl.set_target_fps(60)
    assets = Assets.load()

    def feed(st, tape):
        src = Ctl()
        st.player.source = src
        for a in tape:
            src.cur = a
            game.update(st, DT)
            game.render(st, assets)
            if rl.window_should_close():
                return False
        return True

    def hold(st, frames):
        for _ in range(frames):
            game.render(st, assets)
            if rl.window_should_close():
                return False
        return True

    # 1) title card
    st = GameState.new(rooms[0], rooms=rooms, room_i=0)
    st.mode = Mode.TITLE
    if not hold(st, 150):
        return
    st.mode = Mode.PLAYING

    # 2) Room 1 core loop: run to the plate, reset (a ghost appears), walk through, win.
    if not feed(st, tape1):
        return
    rl.play_sound(assets.reset_sfx)
    st.reset_take()
    if not feed(st, tape2):
        return
    rl.play_sound(assets.exit_sfx)
    if not hold(st, 110):
        return

    # 3) a look at the maze room (enemies sweeping, shifting walls)
    st.go_to_room(scenic_i)
    if scenic:
        if not feed(st, scenic):
            return
    if not hold(st, 90):
        return

    assets.unload()
    rl.close_audio_device()
    rl.close_window()


if __name__ == "__main__":
    if "--verify" in sys.argv:
        raise SystemExit(verify())
    play()
