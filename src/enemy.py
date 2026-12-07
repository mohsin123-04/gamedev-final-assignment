"""The Sentry: a facility patrol enemy driven by a two-state machine (PATROL, CHASE).

Movement is a deliberate hybrid (the reasoning is written up in docs/cp4-ai.md):
  - PATROL walks authored waypoints (scripted). A facility patrol route is level content,
    not something worth solving at runtime.
  - CHASE steers straight at the nearest body (seek steering). The rooms are small, open and
    single-screen, so A* pathfinding would be cost for no benefit.

Everything here is a pure function of simulation state (body positions) and the fixed timestep
-- no wall-clock, no RNG -- because the afterimage replay architecture depends on determinism.
This module imports nothing from the rest of the game, so the AI stays decoupled: a "body" is
anything with x, y, w, h (a player or an afterimage Entity).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from enum import Enum, auto


class EnemyState(Enum):
    PATROL = auto()   # walking the authored waypoint route, scanning for a body
    CHASE = auto()    # a body was spotted; steer straight at the nearest one
    GUARD = auto()    # a pursuer that has lost sight: moves to guard your next objective (the nearest
    #                   un-held plate, or the exit once all plates are held) instead of trailing you


@dataclass
class EnemySpec:
    """The sentry's tunable values, loaded from room data (data/room01.json -> "enemy")."""
    spawn_x: float
    spawn_y: float
    size: int
    patrol_speed: float            # px/s along the waypoint route
    chase_speed: float             # px/s while seeking (kept below player_speed, so it is evadable)
    detect_radius: float           # PATROL -> CHASE once a body is this close AND inside the cone
    lose_radius: float             # CHASE -> PATROL only past this (larger => hysteresis, no flicker)
    give_up_ticks: int             # ticks with no body inside lose_radius before giving up the chase
    waypoints: list[tuple[float, float]]
    pursuer: bool = False          # a Warden: when chasing, it NAVIGATES the grid toward the player
    #                                (BFS pathfinding through the corridors) instead of seeking in a
    #                                straight line, so it can hunt through a maze without phasing walls.
    start_chasing: bool = False    # begin in CHASE (not PATROL): peels toward you on your first move
    #                                regardless of range. Still losable. Use for a relentless hunter.
    guard: bool = False            # a pursuer that, when it loses line-of-sight, goes to guard your
    #                                next objective (nearest un-held plate / the exit) instead of
    #                                chasing your position. Without it a pursuer is a pure chaser.
    los_lose: bool = False         # a pursuer that only detects/keeps you while it has LINE OF SIGHT
    #                                (a clear corridor). Break sight round a corner for give_up_ticks and
    #                                it gives up and wanders home -- it does NOT chase your last position.
    #                                Makes a chaser jukeable in a maze (walls actually shake it).
    vision_half_angle: float = math.pi   # half-width of the sight cone, radians. pi (the default) is
    #                                      a full 360 deg -> omnidirectional, so rooms that don't set
    #                                      a cone behave exactly as before. A smaller angle means the
    #                                      sentry only spots a body it is *facing*; you can slip behind.


@dataclass
class Enemy:
    """A live sentry. Built fresh from its spec at the start of every take (see state.py),
    so each take -- and therefore every afterimage replaying from frame 0 -- faces the same
    sentry behaviour from the same starting conditions."""
    spec: EnemySpec
    x: float
    y: float
    state: EnemyState = EnemyState.PATROL
    waypoint_i: int = 0            # the patrol waypoint currently being walked toward
    lost_ticks: int = 0            # consecutive ticks with no target in range (the give-up timer)
    target_x: float = 0.0          # last targeted body centre, kept only for the debug line
    target_y: float = 0.0
    has_target: bool = False       # whether a body is currently being tracked (drives rendering)
    face_x: float = 1.0            # unit vector the sentry is looking along (drives the vision cone)
    face_y: float = 0.0            # updated from movement each tick; the cone opens around it

    @classmethod
    def from_spec(cls, spec: EnemySpec) -> "Enemy":
        # Face the first waypoint that differs from spawn, so the cone points down the route from
        # tick 0 (spawn often sits exactly on waypoint 0). Fall back to facing right.
        fx, fy = 1.0, 0.0
        for wx, wy in spec.waypoints:
            dx, dy = wx - spec.spawn_x, wy - spec.spawn_y
            d = math.hypot(dx, dy)
            if d > 1e-6:
                fx, fy = dx / d, dy / d
                break
        # A hunter flagged start_chasing begins in CHASE, so it peels toward you on your very first move
        # instead of idling at home until you wander into detect range. It is still losable -- break
        # past its lose_radius for give_up_ticks and it drops to PATROL.
        start = EnemyState.CHASE if spec.start_chasing else EnemyState.PATROL
        return cls(spec=spec, x=spec.spawn_x, y=spec.spawn_y, face_x=fx, face_y=fy, state=start)

    @property
    def w(self) -> int:
        return self.spec.size

    @property
    def h(self) -> int:
        return self.spec.size

    @property
    def cx(self) -> float:
        return self.x + self.spec.size / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.spec.size / 2.0


def _seek(from_x: float, from_y: float, to_x: float, to_y: float, speed: float, dt: float) -> tuple[float, float]:
    """One tick of seek steering: a step of length `speed*dt` straight toward the target,
    clamped so a close target is reached exactly rather than overshot."""
    dx, dy = to_x - from_x, to_y - from_y
    dist = math.hypot(dx, dy)
    if dist == 0.0:
        return 0.0, 0.0
    step_len = min(speed * dt, dist)
    return dx / dist * step_len, dy / dist * step_len


def _move_collided(enemy: "Enemy", mx: float, my: float, blocks, ts) -> None:
    """Apply (mx, my) to a pursuer with axis-separated AABB collision against ONLY the cells `blocks`
    reports solid -- in practice the RAISED SHIFT WALLS (reappearing walls), not static walls/doors.
    Static geometry is already handled by the BFS nav (it never routes a pursuer into a wall), so
    colliding against it too made pursuers graze wall corners and crawl; restricting collision to the
    shift walls keeps movement smooth while still stopping a pursuer from clipping through a wall that
    pops up in its path. A blocked axis snaps the pursuer back to the wall's near edge, so a reappearing
    wall only ever knocks it back the way it came -- never shoves it forward past or alongside the block.
    Deterministic (`blocks` is a pure function of the tick), so replays stay in sync. Falls back to a
    raw move if no collision map is supplied."""
    if blocks is None or ts is None:
        enemy.x += mx
        enemy.y += my
        return
    is_solid = blocks
    w, h = enemy.w, enemy.h

    def resolve_x(dx: float) -> bool:
        enemy.x += dx
        if dx == 0.0:
            return False
        rows = range(int(math.floor(enemy.y / ts)), int(math.floor((enemy.y + h - 1) / ts)) + 1)
        hits = [c for c in range(int(math.floor(enemy.x / ts)), int(math.floor((enemy.x + w - 1) / ts)) + 1)
                for r in rows if is_solid(c, r)]
        if hits:
            enemy.x = (min(hits) * ts - w) if dx > 0 else ((max(hits) + 1) * ts)
            return True
        return False

    def resolve_y(dy: float) -> bool:
        enemy.y += dy
        if dy == 0.0:
            return False
        cols = range(int(math.floor(enemy.x / ts)), int(math.floor((enemy.x + w - 1) / ts)) + 1)
        hits = [r for r in range(int(math.floor(enemy.y / ts)), int(math.floor((enemy.y + h - 1) / ts)) + 1)
                for c in cols if is_solid(c, r)]
        if hits:
            enemy.y = (min(hits) * ts - h) if dy > 0 else ((max(hits) + 1) * ts)
            return True
        return False

    # A reappearing wall that rises into the pursuer's path simply stops it on the blocked axis, snapping
    # it BACK to the wall's near edge (the way it came) -- it is never carried forward past or alongside
    # the block. (An earlier velocity-preserving slide redirected the blocked speed onto the free axis,
    # which read as the patrol being shoved forward when a block closed on it; dropped on purpose.)
    resolve_x(mx)
    resolve_y(my)


def _nearest_body(enemy: Enemy, bodies) -> tuple[object, float]:
    """The body whose centre is closest to the sentry centre, with that distance.
    Returns (None, inf) if there are no bodies."""
    best, best_d = None, math.inf
    for b in bodies:
        d = math.hypot((b.x + b.w / 2.0) - enemy.cx, (b.y + b.h / 2.0) - enemy.cy)
        if d < best_d:
            best, best_d = b, d
    return best, best_d


def _in_cone(enemy: Enemy, body, dist: float) -> bool:
    """True if `body` is inside the sentry's sight cone this tick: within detect_radius AND within
    vision_half_angle of the way the sentry is facing. A half-angle of pi accepts every direction,
    so an unconed sentry is pure radius detection, exactly as before."""
    spec = enemy.spec
    if dist > spec.detect_radius:
        return False
    if spec.vision_half_angle >= math.pi:
        return True
    tx = (body.x + body.w / 2.0) - enemy.cx
    ty = (body.y + body.h / 2.0) - enemy.cy
    td = math.hypot(tx, ty)
    if td == 0.0:
        return True                                   # on top of the sentry: always seen
    dot = (tx / td) * enemy.face_x + (ty / td) * enemy.face_y
    return dot >= math.cos(spec.vision_half_angle)


def _next_step_toward(enemy: Enemy, tx: float, ty: float, nav) -> tuple[float, float] | None:
    """For a pursuer: BFS the room grid from the enemy's cell to the target's cell and return the
    top-left position of the first cell on the shortest path, so it walks the corridors instead of
    through walls. `nav` is (is_solid, tile_size). Returns None if already in the target cell or
    boxed in. Deterministic (fixed neighbour order), so it stays inside the replay architecture."""
    is_solid, ts = nav
    sc, sr = int(enemy.cx // ts), int(enemy.cy // ts)
    tc, tr = int(tx // ts), int(ty // ts)
    if (sc, sr) == (tc, tr):
        return None
    prev = {(sc, sr): None}
    q = deque([(sc, sr)])
    while q:
        c, r = q.popleft()
        if (c, r) == (tc, tr):
            break
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c + dc, r + dr)
            if n in prev or is_solid(n[0], n[1]):
                continue
            prev[n] = (c, r)
            q.append(n)
    if (tc, tr) not in prev:
        return None
    cur = (tc, tr)                              # walk the parents back to the first step from start
    while prev[cur] is not None and prev[cur] != (sc, sr):
        cur = prev[cur]
    return (cur[0] * ts + (ts - enemy.spec.size) / 2.0, cur[1] * ts + (ts - enemy.spec.size) / 2.0)


def _has_los(enemy: Enemy, tx: float, ty: float, nav) -> bool:
    """True if nothing solid sits between the sentry centre and the target point. Walks the segment in
    quarter-tile steps and fails on the first solid cell. Pure function of positions + the solid map
    (walls, closed doors, raised shift walls), so it is deterministic and replay-safe."""
    is_solid, ts = nav
    x0, y0 = enemy.cx, enemy.cy
    n = int(math.hypot(tx - x0, ty - y0) / (ts * 0.25)) + 1
    for i in range(n + 1):
        f = i / n
        c, r = int((x0 + (tx - x0) * f) // ts), int((y0 + (ty - y0) * f) // ts)
        if is_solid(c, r):
            return False
    return True


def _nearest_point(enemy: Enemy, points):
    """The point (x, y) closest to the enemy centre, or None if the list is empty."""
    best, best_d = None, math.inf
    for px, py in points:
        d = math.hypot(px - enemy.cx, py - enemy.cy)
        if d < best_d:
            best, best_d = (px, py), d
    return best


def update_enemy(enemy: Enemy, bodies, dt: float, nav=None, guard_points=None, collide=None) -> None:
    """Advance the sentry one fixed tick: run the state machine, then move. Mutates `enemy`.
    `nav` (is_solid, tile_size) lets a pursuer pathfind the grid. `guard_points` is the list of world
    centres a pursuer guards when it has lost sight of you (your remaining objectives -- see main).
    `collide` (optional (c, r) -> bool) is the set of cells a pursuer is physically blocked by during
    movement -- in practice the raised shift walls only, so it cannot clip through a reappearing wall
    while static-wall navigation stays smooth (that is already handled by `nav`)."""
    spec = enemy.spec
    target, dist = _nearest_body(enemy, bodies)
    if target is not None:
        enemy.target_x = target.x + target.w / 2.0
        enemy.target_y = target.y + target.h / 2.0

    # --- a GUARD pursuer: line-of-sight detection + guard-your-objective when it loses you ---
    if spec.pursuer and spec.guard:
        # It sees you only with a clear line (walls break sight), so you can shake it around a corner.
        seen = (target is not None and _in_cone(enemy, target, dist)
                and (nav is None or _has_los(enemy, enemy.target_x, enemy.target_y, nav)))
        enemy.has_target = seen
        if seen:
            enemy.state = EnemyState.CHASE
            enemy.lost_ticks = 0
        elif enemy.state == EnemyState.CHASE:
            enemy.lost_ticks += 1
            if enemy.lost_ticks >= spec.give_up_ticks:
                enemy.state = EnemyState.GUARD      # stop trailing; go cut off the next objective
                enemy.lost_ticks = 0
        # Movement: chase you on sight, otherwise head to the nearest objective you still need. It does
        # NOT go to where it last saw you -- a held plate tells it that objective is done, so it guards
        # the remaining one you must be heading for (or the exit once every plate is held).
        goal = None
        if seen:
            goal = (enemy.target_x, enemy.target_y)
        elif guard_points:
            goal = _nearest_point(enemy, guard_points)
        if goal is not None:
            step = _next_step_toward(enemy, goal[0], goal[1], nav) if nav else None
            if step is not None:
                mx, my = _seek(enemy.x, enemy.y, step[0], step[1], spec.chase_speed, dt)
            elif nav is not None:
                _is_solid, _ts = nav                 # no route -- hold rather than cut through walls
                on_cell = (int(enemy.cx // _ts) == int(goal[0] // _ts)
                           and int(enemy.cy // _ts) == int(goal[1] // _ts))
                mx, my = (_seek(enemy.x, enemy.y, goal[0]-enemy.w/2.0, goal[1]-enemy.h/2.0, spec.chase_speed, dt)
                          if on_cell else (0.0, 0.0))
            else:
                mx, my = _seek(enemy.x, enemy.y, goal[0]-enemy.w/2.0, goal[1]-enemy.h/2.0, spec.chase_speed, dt)
        else:
            mx, my = _patrol_step(enemy, dt, nav)
        _move_collided(enemy, mx, my, collide, nav[1] if nav else None)
        mlen = math.hypot(mx, my)
        if mlen > 1e-9:
            enemy.face_x, enemy.face_y = mx / mlen, my / mlen
        return

    # --- a PURE-CHASE pursuer: relentless. Radius+cone to spot you, then tracks your position
    # omnidirectionally and pathfinds straight at you; only gives up past lose_radius for give_up_ticks.
    # No line-of-sight gate and no guarding -- it is simply always coming at you. ---
    if spec.pursuer:
        tcx = (target.x + target.w / 2.0) if target is not None else 0.0
        tcy = (target.y + target.h / 2.0) if target is not None else 0.0
        los = (not spec.los_lose) or (target is not None and nav is not None and _has_los(enemy, tcx, tcy, nav))
        seen = target is not None and _in_cone(enemy, target, dist) and los
        enemy.has_target = enemy.state == EnemyState.CHASE or seen
        if enemy.state == EnemyState.PATROL:
            if seen:
                enemy.state = EnemyState.CHASE
                enemy.lost_ticks = 0
        else:  # CHASE -- lose you past lose_radius, OR (in los_lose mode) once a wall breaks sight
            if target is None or dist > spec.lose_radius or (spec.los_lose and not los):
                enemy.lost_ticks += 1
                if enemy.lost_ticks >= spec.give_up_ticks:
                    enemy.state = EnemyState.PATROL
                    enemy.lost_ticks = 0
            else:
                enemy.lost_ticks = 0
        if enemy.state == EnemyState.CHASE and target is not None:
            step = _next_step_toward(enemy, enemy.target_x, enemy.target_y, nav) if nav else None
            if step is not None:
                mx, my = _seek(enemy.x, enemy.y, step[0], step[1], spec.chase_speed, dt)
            elif nav is not None:
                # BFS found no corridor route to you (walls, incl. raised shift walls, seal every path).
                # Do NOT cut straight through walls -- hold until a route opens. (If we are already on
                # your cell, a direct nudge is fine; that is not a through-wall move.)
                _is_solid, _ts = nav
                on_cell = (int(enemy.cx // _ts) == int(enemy.target_x // _ts)
                           and int(enemy.cy // _ts) == int(enemy.target_y // _ts))
                mx, my = _seek(enemy.x, enemy.y, target.x, target.y, spec.chase_speed, dt) if on_cell else (0.0, 0.0)
            else:
                mx, my = _seek(enemy.x, enemy.y, target.x, target.y, spec.chase_speed, dt)
        else:
            mx, my = _patrol_step(enemy, dt, nav)
        _move_collided(enemy, mx, my, collide, nav[1] if nav else None)
        mlen = math.hypot(mx, my)
        if mlen > 1e-9:
            enemy.face_x, enemy.face_y = mx / mlen, my / mlen
        return

    # --- a plain SENTRY: unchanged two-state patrol/chase (radius+cone, omnidirectional once alerted) ---
    seen = target is not None and _in_cone(enemy, target, dist)
    enemy.has_target = enemy.state == EnemyState.CHASE or seen
    if enemy.state == EnemyState.PATROL:
        if seen:
            enemy.state = EnemyState.CHASE
            enemy.lost_ticks = 0
    else:  # CHASE
        if target is None or dist > spec.lose_radius:
            enemy.lost_ticks += 1
            if enemy.lost_ticks >= spec.give_up_ticks:
                enemy.state = EnemyState.PATROL
                enemy.lost_ticks = 0
        else:
            enemy.lost_ticks = 0

    if enemy.state == EnemyState.CHASE and target is not None:
        mx, my = _seek(enemy.x, enemy.y, target.x, target.y, spec.chase_speed, dt)
    else:
        mx, my = _patrol_step(enemy, dt, nav)
    enemy.x += mx
    enemy.y += my

    # look where you are going: the cone follows the sentry's motion. A stationary tick keeps the
    # previous facing (so a sentry paused on a waypoint still stares down the route it was walking).
    mlen = math.hypot(mx, my)
    if mlen > 1e-9:
        enemy.face_x, enemy.face_y = mx / mlen, my / mlen


def _patrol_step(enemy: Enemy, dt: float, nav=None) -> tuple[float, float]:
    """Scripted waypoint walk, PATHFINDED when `nav` is given: BFS toward the current waypoint and seek
    the next cell on that route, so a patrol follows the corridors instead of sliding straight toward
    the waypoint through walls. This matters most when a pursuer gives up a chase and walks back to its
    post -- it must retrace the maze, not cut home through the walls. On arrival, advance to the next
    waypoint (the route loops). Falls back to a straight seek when there is no nav or no route (e.g. the
    enemy is already in the waypoint's own cell, where a direct nudge crosses no wall)."""
    spec = enemy.spec
    if not spec.waypoints:
        return 0.0, 0.0
    wx, wy = spec.waypoints[enemy.waypoint_i]
    step = _next_step_toward(enemy, wx + spec.size / 2.0, wy + spec.size / 2.0, nav) if nav else None
    if step is not None:
        mx, my = _seek(enemy.x, enemy.y, step[0], step[1], spec.patrol_speed, dt)
    else:
        mx, my = _seek(enemy.x, enemy.y, wx, wy, spec.patrol_speed, dt)
    # _seek clamps the final step onto the waypoint, so check arrival after applying it.
    if math.hypot(wx - (enemy.x + mx), wy - (enemy.y + my)) <= 1.0:
        enemy.waypoint_i = (enemy.waypoint_i + 1) % len(spec.waypoints)
    return mx, my


CATCH_COVER = 0.75   # fraction of the body an enemy must overlap to catch it (1.0 = fully on top of you)

def overlaps(enemy: Enemy, body) -> bool:
    """Catch test: the enemy must substantially COVER the body, not merely graze an edge. We require the
    overlap to span at least CATCH_COVER of the body on BOTH axes, so a glancing corner-clip is a near
    miss you survive and only being squarely on top of you is lethal."""
    ox = min(enemy.x + enemy.w, body.x + body.w) - max(enemy.x, body.x)
    oy = min(enemy.y + enemy.h, body.y + body.h) - max(enemy.y, body.y)
    if ox <= 0.0 or oy <= 0.0:
        return False
    return ox >= body.w * CATCH_COVER and oy >= body.h * CATCH_COVER
