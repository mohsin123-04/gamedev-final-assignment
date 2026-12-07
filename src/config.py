"""Engine constants for Afterimage.

Gameplay tuning (player speed and size, take limit, spawn, exit) moved to data/ at CP3
and is loaded via src/room.py. What remains here is engine-level and not per-room: the
fixed timestep and the window itself.
"""

# Simulation
DT = 1.0 / 60.0            # fixed timestep: the sim only ever advances in exact 1/60 s steps

# Window. The play field is always 720 px tall; the window adds a HUD band above and below it so
# on-screen text (and the room-nav arrows) never sit on top of the grid. The world is drawn through a
# Camera2D offset by HUD_TOP, so nothing in the draw code has to know about the bands.
PLAYFIELD_H = 720
HUD_TOP = 72
HUD_BOTTOM = 56
WINDOW_W = 1280
WINDOW_H = PLAYFIELD_H + HUD_TOP + HUD_BOTTOM
TITLE = "Afterimage"
TARGET_FPS = 60
