"""Afterimage entry point: the fixed-timestep loop and the update/render split (controls in README)."""
from __future__ import annotations

import math

import pyray as rl

import devices
from assets import Assets
from config import DT, HUD_TOP, TARGET_FPS, TITLE, WINDOW_H, WINDOW_W
from enemy import EnemyState, overlaps, update_enemy
from entities import EntityKind, step
from room import load_room, room_sequence
from state import GameState, Mode


# ---------------------------------------------------------------- update (logic only) ---

def update(state: GameState, dt: float) -> None:
    """Advance the simulation one fixed tick. Mutates state; never draws; never reads time."""
    if state.mode != Mode.PLAYING:
        return
    room = state.room

    # Armed start: the take stays frozen at spawn -- no ghost moves, no sentry moves, no clock, no
    # recording -- until the live player's first directional input. Because nothing advances during
    # the wait, every take (and every afterimage replaying it) begins from the same still spawn, so
    # the ghosts and sentries all start together and stay in sync. It also means a ghost never sits
    # idle at the start mirroring a pause you took before moving: the recording starts when you go.
    if not state.started:
        a0 = state.player.source.poll()
        if not (a0.up or a0.down or a0.left or a0.right):
            return
        state.started = True

    state.tick += 1        # advance the take's clock (drives the pulsing hazards, reset each take)

    # device state for this tick, from where the bodies are right now
    pressed = devices.pressed_plates(room, state.entities)
    for pid in pressed:
        if pid in room.latched:
            state.latched_open.add(pid)      # a latched plate stays open once struck
    open_cells = devices.open_door_cells(room, pressed, state.latched_open)
    state.pressed = pressed                  # stashed so render draws the same state
    state.open_cells = open_cells

    def is_solid(c: int, r: int) -> bool:
        # walls, closed doors, and any shifting wall that is up (solid) this tick
        return devices.solid_at(room, open_cells, c, r) or devices.shift_solid(room, (c, r), state.tick)

    for e in state.entities:
        before = (e.x, e.y)
        a = e.source.poll()
        step(e, a, dt, room.player_speed, is_solid, room.tile_size)
        if e.kind == EntityKind.PLAYER:
            state.current_tape.append(a)  # record the live player's intent, one ActionSet/tick
            if (e.x, e.y) != before:
                state.moved_this_take = True   # a real run (not idle/into-a-wall): worth banking

    # any body reaching the exit solves the room (not just the live player)
    if devices.any_at_exit(room, state.entities):
        state.solve()
        return

    # a hazard kills the current take and restarts the whole room (fail_take -> restart_room): every
    # banked afterimage is cleared and the room begins again from zero, so a death costs you all your
    # takes, not just the current run. Three lethal cases: a static spike (always bites), a pulsing
    # spike (only while it is up this tick), and a shifting wall that closed on the player (a crush).
    if (devices.on_hazard(room, state.player) or devices.on_pulse(room, state.player, state.tick)
            or devices.crushed_by_shift(room, state.player, state.tick)):
        state.fail_take()
        state.caught = True          # reuse the reset feedback (plays the reset sfx)
        return

    # CP4: the sentry advances in the same deterministic tick. Catching the player ends the take.
    # It hunts the live player only -- afterimages are faint echoes it can't see. (If it chased the
    # nearest of *all* bodies, a ghost could be parked next to it to pin it in CHASE forever, since
    # a ghost is never caught, and the live player would stroll past unopposed.)
    nav = (is_solid, room.tile_size)         # lets a pursuer (Warden) pathfind through the corridors
    # Pursuers travel cardinally between cell centres (see _seek_cell), so they never cut across static
    # wall corners -- static geometry needs no collision backstop. This predicate is the collision
    # backstop for the REAPPEARING shift walls only, so a pursuer can't clip through one that pops up.
    shift_block = lambda c, r: devices.shift_solid(room, (c, r), state.tick)
    # Your remaining objectives, for a pursuer that has lost sight of you to guard instead of trailing:
    # the plates not yet held (a held plate's door is open, so that one is "done"), or the exit once
    # every plate is held. pressed includes ghost-held plates, so this is the Warden "reading" the
    # ghosts -- it guards the plate you must still be heading for.
    ts = room.tile_size
    unpressed = [pid for pid in room.plates if pid not in pressed]
    guard_cells = [c for pid in unpressed for c in room.plates[pid]] if unpressed else list(room.exit_cells)
    guard_points = [(c * ts + ts / 2.0, r * ts + ts / 2.0) for (c, r) in guard_cells]
    for en in state.enemies:
        update_enemy(en, [state.player], dt, nav, guard_points, shift_block)
    for en in state.enemies:                 # a catch by any sentry restarts the room (clears banked takes)
        if overlaps(en, state.player):
            state.fail_take()
            state.caught = True
            break


# ---------------------------------------------------------------- render (draw only) ---

# The UI font, published to module scope at the top of render() so the small draw helpers below can
# reach it without threading `assets` through every function. _txt / _txtw mirror raylib's
# draw_text / measure_text argument order, so they are drop-in replacements that use the nicer font.
_FONT = None


def _txt(text: str, x, y, size, color, spacing: float = 1.0) -> None:
    font = _FONT if _FONT is not None else rl.get_font_default()
    rl.draw_text_ex(font, text, rl.Vector2(float(x), float(y)), float(size), spacing, color)


def _txtw(text: str, size, spacing: float = 1.0) -> int:
    font = _FONT if _FONT is not None else rl.get_font_default()
    return int(rl.measure_text_ex(font, text, float(size), spacing).x)


def _world_camera(state: GameState) -> rl.Camera2D:
    """A Camera2D that drops the play field below the top HUD band and centres it horizontally, so the
    grid never sits under the on-screen text."""
    world_w = state.room.cols * state.room.tile_size
    cam = rl.Camera2D()
    cam.offset = rl.Vector2(float((WINDOW_W - world_w) // 2), float(HUD_TOP))
    cam.target = rl.Vector2(0.0, 0.0)
    cam.rotation = 0.0
    cam.zoom = 1.0
    return cam


def render(state: GameState, assets: Assets) -> None:
    """Draw the current state. Reads only; never mutates the simulation."""
    global _FONT
    _FONT = assets.font
    rl.begin_drawing()
    rl.clear_background(rl.Color(18, 18, 24, 255))

    if state.mode == Mode.TITLE:
        _draw_title()
        rl.end_drawing()
        return

    rl.begin_mode_2d(_world_camera(state))     # everything in the play field is drawn through here
    _draw_room(state)

    ghost_count = max(len(state.entities) - 1, 1)
    for i, e in enumerate(state.entities):
        if e.kind == EntityKind.AFTERIMAGE:
            alpha = int(70 + 110 * (i + 1) / ghost_count)   # older ghosts (lower i) are fainter
            tint = rl.Color(120, 200, 255, min(alpha, 190))
        else:
            tint = rl.Color(235, 70, 70, 255)
        _draw_body(assets, e.x, e.y, e.w, e.h, tint)

    for en in state.enemies:
        _draw_enemy(assets, en)
    rl.end_mode_2d()                           # HUD, banners and nav are drawn in screen space below

    _draw_hud(state)
    if state.reset_refused_ticks > 0 and state.mode == Mode.PLAYING:
        msg = "Move before you reset -- a take that went nowhere makes no afterimage"
        mw = _txtw(msg, 22)
        _txt(msg, WINDOW_W // 2 - mw // 2, 84, 22, rl.Color(240, 200, 90, 255))
    if not rl.is_window_focused():
        _draw_banner("CLICK TO PLAY", "the window needs focus for the keys to work")
    elif state.mode == Mode.PAUSED:
        _draw_banner("PAUSED", "P to resume")
    elif state.mode == Mode.ROOM_SOLVED:
        if state.is_last_room:
            _draw_banner("ALL ROOMS CLEAR", "Enter to play again from Room 1")
        else:
            _draw_banner("ROOM SOLVED", "Enter for the next room")

    _draw_room_nav(state)

    rl.end_drawing()


def _draw_room(state: GameState) -> None:
    """Draw the tile grid: exit, walls, hazards, plates and doors."""
    room = state.room
    ts = room.tile_size

    for (c, r) in room.exit_cells:
        rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(30, 60, 45, 255))
        rl.draw_rectangle_lines(c * ts, r * ts, ts, ts, rl.Color(80, 200, 120, 255))

    for (c, r) in room.walls:
        rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(46, 46, 60, 255))
        rl.draw_rectangle_lines(c * ts, r * ts, ts, ts, rl.Color(62, 62, 80, 255))

    for (c, r) in room.hazards:
        rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(70, 20, 28, 255))
        _draw_spikes(c, r, ts)

    _draw_pulses(room, state.tick, ts)
    _draw_shifts(room, state.tick, ts)

    for pid, cells in room.plates.items():
        latched = pid in room.latched
        if latched:
            # A latching SWITCH stays on once struck, so it reads differently from a hold plate:
            # purple (plates are green, doors amber) and, once struck, a bright "locked on" ring.
            struck = pid in state.latched_open
            fill = rl.Color(190, 125, 235, 255) if struck else rl.Color(120, 80, 160, 255)
        else:
            down = pid in state.pressed
            fill = rl.Color(90, 190, 130, 255) if down else rl.Color(70, 72, 92, 255)
        for (c, r) in cells:
            inset = ts // 6
            rl.draw_rectangle(c * ts + inset, r * ts + inset, ts - 2 * inset, ts - 2 * inset, fill)
            if latched:
                ring = rl.Color(235, 205, 255, 255) if struck else rl.Color(175, 135, 215, 220)
                rl.draw_rectangle_lines(c * ts + inset, r * ts + inset, ts - 2 * inset, ts - 2 * inset, ring)
                rl.draw_rectangle_lines(c * ts + inset + 3, r * ts + inset + 3,
                                        ts - 2 * inset - 6, ts - 2 * inset - 6, ring)
            _draw_tile_label(pid.upper(), c, r, ts, rl.Color(20, 24, 28, 255))

    for (c, r), pid in room.door_cells.items():
        if (c, r) in state.open_cells:
            rl.draw_rectangle_lines(c * ts, r * ts, ts, ts, rl.Color(120, 100, 70, 120))
        else:
            rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(120, 96, 60, 255))
            rl.draw_rectangle_lines(c * ts, r * ts, ts, ts, rl.Color(160, 130, 85, 255))
            _draw_tile_label(pid.upper(), c, r, ts, rl.Color(30, 24, 16, 255))


def _draw_pulses(room, tick: int, ts: int) -> None:
    """Draw the pulsing-hazard tiles for the current tick: spikes up and red while lethal, amber
    the beat before they fire (telegraph), and dim dots (spikes retracted) while safe."""
    if not room.pulse_cells:
        return
    period, on = room.pulse_period, room.pulse_on
    warn = 18   # ~0.2 s of warning before the spikes come up, so a death is always readable
    for (c, r) in room.pulse_cells:
        off = room.pulse_phase.get((c, r), 0)
        phase = (tick + off) % period if period > 0 else 0
        if phase < on:                                   # UP: lethal right now
            rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(70, 20, 28, 255))
            _draw_spikes(c, r, ts)
        elif period > 0 and phase >= period - warn:      # about to fire: telegraph in amber
            rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(60, 46, 24, 255))
            rl.draw_rectangle_lines(c * ts, r * ts, ts, ts, rl.Color(210, 150, 60, 200))
        else:                                            # DOWN: safe to stand on, marked as a trap
            rl.draw_rectangle(c * ts, r * ts, ts, ts, rl.Color(34, 30, 34, 255))
            cx, cy, rad = c * ts + ts // 2, r * ts + ts // 2, max(ts // 12, 2)
            rl.draw_circle(cx, cy, rad, rl.Color(110, 70, 80, 180))


def _draw_shifts(room, tick: int, ts: int) -> None:
    """Draw the shifting-wall tiles for the current tick: a solid blue-grey block while up (blocking),
    an amber-edged telegraph the beat before it closes, and a faint open frame while passable."""
    if not room.shift_cells:
        return
    period, on = room.shift_period, room.shift_on
    warn = 18   # ~0.3 s of warning before a passage seals, so getting walled out is always readable
    for (c, r) in room.shift_cells:
        off = room.shift_phase.get((c, r), 0)
        phase = (tick + off) % period if period > 0 else 0
        x, y = c * ts, r * ts
        if phase < on:                                   # UP: solid wall right now
            rl.draw_rectangle(x, y, ts, ts, rl.Color(58, 66, 104, 255))
            rl.draw_rectangle_lines(x, y, ts, ts, rl.Color(120, 145, 205, 255))
        elif period > 0 and phase >= period - warn:      # about to seal: telegraph in amber
            rl.draw_rectangle(x, y, ts, ts, rl.Color(34, 40, 62, 255))
            rl.draw_rectangle_lines(x, y, ts, ts, rl.Color(210, 150, 60, 200))
        else:                                            # DOWN: open passage, marked as a shift gate
            rl.draw_rectangle_lines(x + ts // 4, y + ts // 4, ts // 2, ts // 2,
                                    rl.Color(90, 110, 165, 130))


def _draw_spikes(c: int, r: int, ts: int) -> None:
    """A row of little triangles, so a hazard tile reads as dangerous."""
    n = 3
    step_w = ts / n
    base = (r + 1) * ts - 4
    col = rl.Color(220, 80, 90, 255)
    for k in range(n):
        x0 = c * ts + k * step_w
        rl.draw_triangle(
            rl.Vector2(x0, base), rl.Vector2(x0 + step_w, base),
            rl.Vector2(x0 + step_w / 2, r * ts + 6), col,
        )


def _draw_tile_label(text: str, c: int, r: int, ts: int, color: rl.Color) -> None:
    w = _txtw(text, 16)
    _txt(text, c * ts + ts // 2 - w // 2, r * ts + ts // 2 - 8, 16, color)


def _draw_body(assets: Assets, x: float, y: float, w: int, h: int, tint: rl.Color) -> None:
    """Draw the preloaded player texture scaled to the entity's data-driven size, in `tint`."""
    tex = assets.player_tex
    src = rl.Rectangle(0, 0, float(tex.width), float(tex.height))
    dst = rl.Rectangle(x, y, float(w), float(h))
    rl.draw_texture_pro(tex, src, dst, rl.Vector2(0, 0), 0.0, tint)


def _draw_enemy(assets: Assets, enemy) -> None:
    """Draw the sentry and make its state machine legible for the demo: the patrol route, the
    detection circle, a line to its target while chasing, and a label of the current state."""
    cx, cy = int(enemy.cx), int(enemy.cy)
    chasing = enemy.state == EnemyState.CHASE

    wps = enemy.spec.waypoints
    for i in range(len(wps)):
        ax, ay = wps[i]
        bx, by = wps[(i + 1) % len(wps)]
        rl.draw_line(int(ax), int(ay), int(bx), int(by), rl.Color(90, 80, 60, 120))
        rl.draw_circle_lines(int(ax), int(ay), 5, rl.Color(150, 130, 90, 160))

    # sight: a full ring for an omnidirectional sentry, or a cone sector for a coned one so the
    # player can read exactly what the sentry can and cannot see (slip behind the blind arc). A
    # pursuer (Warden) has no meaningful ring -- it always sees you -- so it draws none.
    radius = enemy.spec.detect_radius
    half = enemy.spec.vision_half_angle
    if enemy.spec.pursuer:
        pass                                 # a pursuer draws no ring -- it is simply always coming
    elif half >= math.pi:
        ring = rl.Color(235, 90, 70, 110) if chasing else rl.Color(210, 170, 70, 80)
        rl.draw_circle_lines(cx, cy, radius, ring)
    else:
        ang = math.degrees(math.atan2(enemy.face_y, enemy.face_x))
        halfd = math.degrees(half)
        center = rl.Vector2(float(cx), float(cy))
        fill = rl.Color(235, 90, 70, 70) if chasing else rl.Color(210, 170, 70, 45)
        edge = rl.Color(235, 90, 70, 150) if chasing else rl.Color(210, 170, 70, 120)
        rl.draw_circle_sector(center, radius, ang - halfd, ang + halfd, 28, fill)
        rl.draw_circle_sector_lines(center, radius, ang - halfd, ang + halfd, 28, edge)

    # A relentless pursuer (pursuer with no line-of-sight gate) is always hunting, so show it with a
    # steady "CHASER" label and chase tint instead of letting the PATROL/CHASE readout (and colour)
    # flicker as the player crosses its vision cone each tick. A sight-gated (los_lose) pursuer or a
    # plain sentry keeps its live state readout, where PATROL vs CHASE actually tells the player
    # whether it currently sees them.
    relentless = enemy.spec.pursuer and not enemy.spec.los_lose
    if relentless:
        tint = rl.Color(255, 120, 60, 255)
    else:
        tint = rl.Color(255, 120, 60, 255) if chasing else rl.Color(230, 190, 90, 255)
    _draw_body(assets, enemy.x, enemy.y, enemy.w, enemy.h, tint)

    label = "CHASER" if relentless else enemy.state.name   # the state machine, on screen
    lw = _txtw(label, 18)
    _txt(label, cx - lw // 2, int(enemy.y) - 22, 18, tint)


def _draw_hud(state: GameState) -> None:
    _txt(f"MODE: {state.mode.name}", 16, 14, 24, rl.RAYWHITE)
    _txt(f"TAKES: {state.takes_used} / {state.room.take_limit}", 16, 44, 24, rl.RAYWHITE)
    label = f"ROOM {state.room_i + 1}/{len(state.rooms)}: {state.room.name}"
    rw = _txtw(label, 20)
    _txt(label, WINDOW_W - rw - 16, 16, 20, rl.Color(170, 170, 180, 255))
    if state.room.latched:   # only where it applies, in the same purple as the plate
        _txt("purple plates latch: strike once and they stay open for good",
                     16, WINDOW_H - 52, 18, rl.Color(190, 125, 235, 255))
    _txt(
        "move: arrows/WASD    R: reset take    P: pause    hold the plate, open the door, reach the green exit",
        16, WINDOW_H - 30, 18, rl.Color(170, 170, 180, 255),
    )


def _draw_title() -> None:
    """The start screen: the name, the one-line pitch, how it plays, and a prompt to begin."""
    def center(text: str, y: int, size: int, color: rl.Color) -> None:
        w = _txtw(text, size)
        _txt(text, WINDOW_W // 2 - w // 2, y, size, color)

    dim = rl.Color(175, 180, 195, 255)
    accent = rl.Color(120, 200, 255, 255)
    center("AFTERIMAGE", 120, 84, rl.RAYWHITE)
    center("A top-down puzzle about cooperating with your past selves", 224, 24, accent)

    center("You are the only worker in a facility built for a crew.", 320, 22, dim)
    center("Record a run, then reset: your past run replays as a solid afterimage", 356, 22, dim)
    center("that holds the plates and blocks the gaps. Stack enough of yourself to reach the exit.", 392, 22, dim)

    center("Move: Arrows / WASD      Reset (bank a take): R      Pause: P", 470, 22, rl.RAYWHITE)

    center("Press any key to begin", 560, 28, rl.Color(240, 200, 90, 255))


def _draw_banner(title: str, hint: str) -> None:
    rl.draw_rectangle(0, WINDOW_H // 2 - 70, WINDOW_W, 140, rl.Color(0, 0, 0, 160))
    tw = _txtw(title, 56)
    _txt(title, WINDOW_W // 2 - tw // 2, WINDOW_H // 2 - 56, 56, rl.RAYWHITE)
    hw = _txtw(hint, 26)
    _txt(hint, WINDOW_W // 2 - hw // 2, WINDOW_H // 2 + 8, 26, rl.Color(180, 180, 190, 255))


# --- room-navigation arrows (bottom-right): jump between campaign rooms ---
NAV_BTN = 46          # button size (px)
NAV_PAD = 14          # margin from the window edge
NAV_GAP = 8           # space between the two buttons


def _room_nav_rects(state: GameState):
    """The back/forward arrow rects at the bottom-right. Returns (back, fwd); either is None when it
    does not apply -- no back arrow on the first room, no forward arrow on the last."""
    y = float(WINDOW_H - NAV_PAD - NAV_BTN)
    fwd_x = float(WINDOW_W - NAV_PAD - NAV_BTN)
    back_x = fwd_x - NAV_BTN - NAV_GAP
    back = None if state.room_i <= 0 else rl.Rectangle(back_x, y, NAV_BTN, NAV_BTN)
    fwd = None if state.is_last_room else rl.Rectangle(fwd_x, y, NAV_BTN, NAV_BTN)
    return back, fwd


def _draw_room_nav(state: GameState) -> None:
    """Draw the room-navigation arrows, highlighting whichever the mouse is over."""
    back, fwd = _room_nav_rects(state)
    m = rl.get_mouse_position()

    def draw_btn(rect, glyph: str) -> None:
        hover = (rect.x <= m.x <= rect.x + rect.width and rect.y <= m.y <= rect.y + rect.height)
        bg = rl.Color(62, 64, 84, 235) if hover else rl.Color(40, 42, 56, 200)
        rl.draw_rectangle_rec(rect, bg)
        rl.draw_rectangle_lines_ex(rect, 1.0, rl.Color(120, 125, 150, 220))
        fs = 30
        w = _txtw(glyph, fs)
        _txt(glyph, int(rect.x + rect.width / 2 - w / 2), int(rect.y + rect.height / 2 - fs / 2),
                     fs, rl.RAYWHITE)

    if back is not None:
        draw_btn(back, "<")
    if fwd is not None:
        draw_btn(fwd, ">")


# ---------------------------------------------------------------- events + loop ---

def handle_events(state: GameState, assets: Assets) -> None:
    """Edge-triggered input (state transitions and the reset verb); per frame, not per tick."""
    if state.mode == Mode.TITLE:
        # Any key or click dismisses the start screen and begins the first room.
        if rl.get_key_pressed() != 0 or rl.is_mouse_button_pressed(rl.MouseButton.MOUSE_BUTTON_LEFT):
            state.mode = Mode.PLAYING
        return
    if rl.is_key_pressed(rl.KeyboardKey.KEY_P):
        state.toggle_pause()
    if state.mode == Mode.PLAYING and rl.is_key_pressed(rl.KeyboardKey.KEY_R):
        if state.reset_take():                       # only if a take was actually banked
            rl.play_sound(assets.reset_sfx)          # preloaded at boot, not loaded here
        else:
            state.reset_refused_ticks = 120          # ~2 s hint: an idle run makes no ghost
    if state.mode == Mode.ROOM_SOLVED and rl.is_key_pressed(rl.KeyboardKey.KEY_ENTER):
        if not state.next_room():        # advance through the campaign...
            state.restart_campaign()     # ...and loop back to room 1 after the last room

    # room-navigation arrows (bottom-right): click to jump to the previous/next room
    if rl.is_mouse_button_pressed(rl.MouseButton.MOUSE_BUTTON_LEFT):
        m = rl.get_mouse_position()
        back, fwd = _room_nav_rects(state)

        def _inside(rect) -> bool:
            return rect is not None and (rect.x <= m.x <= rect.x + rect.width
                                         and rect.y <= m.y <= rect.y + rect.height)

        if _inside(back):
            state.go_to_room(state.room_i - 1)
        elif _inside(fwd):
            state.go_to_room(state.room_i + 1)


def main() -> None:
    rl.init_window(WINDOW_W, WINDOW_H, TITLE)
    rl.init_audio_device()
    rl.set_target_fps(TARGET_FPS)
    rl.set_window_focused()   # grab keyboard focus on boot so the first inputs actually register

    # Boot-time loads: every room and every asset come in once, before the loop.
    rooms = [load_room(p) for p in room_sequence()]
    assets = Assets.load()
    state = GameState.new(rooms[0], rooms=rooms, room_i=0)
    state.mode = Mode.TITLE   # boot to the start screen; the first key/click begins play
    accumulator = 0.0

    while not rl.window_should_close():
        handle_events(state, assets)

        # Only run the sim while the window actually holds keyboard focus. On a fresh boot the OS
        # can take a moment to hand focus to a window launched from a terminal; until it does, key
        # presses go nowhere. Recording a take into that dead window would leave the first take (and
        # so its afterimage) empty -- which is exactly the "first ghost does nothing on boot, but
        # works after a restart" bug. Gating on focus also auto-pauses cleanly on alt-tab.
        focused = rl.is_window_focused()
        was_solved = state.mode == Mode.ROOM_SOLVED
        if focused:
            # Cap the frame delta: a slow frame (boot, a drag, an alt-tab stall) must not
            # fast-forward the fixed-step sim through a burst of ticks. 0.25 s = at most 15 ticks.
            accumulator += min(rl.get_frame_time(), 0.25)
            while accumulator >= DT:    # UPDATE: fixed, deterministic, no drawing
                update(state, DT)
                accumulator -= DT
        else:
            accumulator = 0.0           # don't bank up elapsed time while unfocused
        if state.mode == Mode.ROOM_SOLVED and not was_solved:
            rl.play_sound(assets.exit_sfx)   # fired on the transition, so it plays exactly once
        if state.caught:                     # the current take died this frame
            rl.play_sound(assets.reset_sfx)
            state.caught = False
        if state.reset_refused_ticks > 0:    # fade out the "move first" hint
            state.reset_refused_ticks -= 1

        render(state, assets)           # RENDER: reads state, never mutates it

    assets.unload()
    rl.close_audio_device()
    rl.close_window()


if __name__ == "__main__":
    main()
