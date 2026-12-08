"""
`Assets.load()` is called a single time in main(), right after the window and audio
device come up and before the game loop starts. Every texture and sound the game needs
is pulled off disk and onto the GPU / into the mixer there, so no frame ever pays to
load an asset mid-play. `render()` and the event handlers just reference what is already
resident here.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import pyray as rl

# In a PyInstaller build, bundled files live under sys._MEIPASS; otherwise assets/ sits next to src/.
_BASE = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
ASSETS_DIR = _BASE / "assets"


@dataclass
class Assets:
    player_tex: rl.Texture2D     # drawn for the live player and every afterimage (tinted)
    font: rl.Font                # UI/text font (Cascadia Mono) -- far more legible than raylib's default
    reset_sfx: rl.Sound          # plays when a take is banked (R)
    exit_sfx: rl.Sound           # plays when a body reaches the exit

    @classmethod
    def load(cls) -> "Assets":
        """Load everything up front. Requires an initialised window + audio device."""
        player_tex = rl.load_texture(str(ASSETS_DIR / "player.png"))
        rl.set_texture_filter(player_tex, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
        # Load the font at a large base size and filter it bilinearly, so it stays crisp when the
        # draw calls scale it down to 16-56 px.
        font = rl.load_font_ex(str(ASSETS_DIR / "fonts" / "CascadiaMono.ttf"), 64, rl.ffi.NULL, 0)
        rl.set_texture_filter(font.texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
        return cls(
            player_tex=player_tex,
            font=font,
            reset_sfx=rl.load_sound(str(ASSETS_DIR / "reset.wav")),
            exit_sfx=rl.load_sound(str(ASSETS_DIR / "exit.wav")),
        )

    def unload(self) -> None:
        """Release GPU textures and sound buffers on shutdown."""
        rl.unload_texture(self.player_tex)
        rl.unload_font(self.font)
        rl.unload_sound(self.reset_sfx)
        rl.unload_sound(self.exit_sfx)
