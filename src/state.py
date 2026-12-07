"""Explicit game states (Mode enum) and GameState, which owns the entity collection and tapes."""
from __future__ import annotations

from dataclasses import dataclass, field

from enemy import Enemy
from entities import Entity, EntityKind
from input import ActionSet, KeyboardSource, TapeSource
from room import Room


from enum import Enum, auto


class Mode(Enum):
    TITLE = auto()               # start screen; shown on boot, the simulation is frozen until the player begins
    PLAYING = auto()             # performing the current take; recording to current_tape
    PAUSED = auto()              # frozen; the simulation does not advance
    ROOM_SOLVED = auto()         # a body reached the exit; waiting to run the room again


@dataclass
class GameState:
    mode: Mode
    room: Room                          # loaded from data/; supplies spawn, size, speed, limits, devices
    entities: list[Entity]              # THE collection: every player and afterimage
    tapes: list[list[ActionSet]]        # banked takes, each replayed as one afterimage
    current_tape: list[ActionSet]       # the take being recorded by the live player right now
    enemies: list = field(default_factory=list)   # CP4: the room's sentries, rebuilt fresh each take
    caught: bool = False                # set the tick the current take dies; consumed in main()
    moved_this_take: bool = False       # has the live player actually moved since this take began?
    reset_refused_ticks: int = 0        # >0 => show "move first" hint; counted down in main()
    tick: int = 0                       # ticks elapsed in the current take; drives pulsing hazards
    started: bool = False               # has the take begun? false => frozen at spawn until the first move

    # campaign progression: the ordered rooms and which one we're on (see room.room_sequence)
    rooms: list = field(default_factory=list)   # all campaign rooms, preloaded at boot
    room_i: int = 0                             # index of the current room in `rooms`

    # device state for the current take, reset every rebuild
    latched_open: set = field(default_factory=set)   # plate ids whose latched doors have been struck
    pressed: set = field(default_factory=set)         # plate ids held this tick (for rendering)
    open_cells: set = field(default_factory=set)      # door cells open this tick (for rendering)

    @classmethod
    def new(cls, room: Room, rooms: list | None = None, room_i: int = 0) -> "GameState":
        """Start a game. Pass the full campaign (`rooms`) to enable room-to-room progression;
        omit it and the game runs the single `room` on its own (restarting on solve)."""
        gs = cls(mode=Mode.PLAYING, room=room, entities=[], tapes=[], current_tape=[],
                 rooms=rooms if rooms is not None else [room], room_i=room_i)
        gs._rebuild_entities()
        return gs

    @property
    def is_last_room(self) -> bool:
        return self.room_i >= len(self.rooms) - 1

    @property
    def player(self) -> Entity:
        """The live, keyboard-driven body. Always the last entity in the collection."""
        return self.entities[-1]

    @property
    def takes_used(self) -> int:
        return len(self.tapes)

    def _spawn(self, source) -> Entity:
        """A body at the room's data-driven spawn, sized from the room data."""
        return Entity(
            x=self.room.spawn_x, y=self.room.spawn_y,
            source=source, kind=EntityKind.PLAYER if isinstance(source, KeyboardSource) else EntityKind.AFTERIMAGE,
            w=self.room.player_size, h=self.room.player_size,
        )

    # --- transitions: the only code that mutates mode or the collection ---

    def _rebuild_entities(self) -> None:
        """Rebuild the collection: one afterimage per banked tape (replaying from frame 0) plus a fresh player.

        The sentry and the device state are rebuilt here too, so every take -- and every afterimage
        replaying from frame 0 -- starts against the same sentry and the same closed doors.
        """
        self.entities = [self._spawn(TapeSource(list(tape))) for tape in self.tapes]
        self.entities.append(self._spawn(KeyboardSource()))
        self.current_tape = []
        self.moved_this_take = False
        self.started = False   # the take waits, frozen, until the player's first move (see main.update)
        self.tick = 0   # restart the pulse clock so every take and every replay sees the same spikes
        self.enemies = [Enemy.from_spec(spec) for spec in self.room.enemies]
        self.latched_open = set()
        self.pressed = set()
        self.open_cells = set()

    def reset_take(self) -> bool:
        """The core verb: bank the current take and start a new one alongside its afterimage.

        Returns False (and does nothing) if the live player never actually moved this take; banking
        a take that went nowhere would spawn an afterimage frozen at spawn, which is never useful.
        `moved_this_take` is set in the update loop whenever the player's position changes, so this
        catches both an idle reset (no keys) and holding into a wall (keys, but no motion). The
        caller (main) shows a hint when this returns False so the reset isn't a silent no-op.

        The whole take is banked as-is, with no leading trim. Every take is recorded from tick 0 of
        a fresh rebuild, so an untrimmed tape replays on the exact same clock as every other ghost:
        they all press their plates on the same ticks they did when recorded, which is what keeps a
        multi-ghost solve in sync. Trimming a different number of idle frames off each tape used to
        slide the ghosts out of phase, so a ghost could reach a held door before the ghost holding
        it had pressed its plate and get stopped short -- the ghost-sync desync. The boot case
        trimming was meant to catch (keystrokes lost before the window took focus) is already handled
        upstream: main's loop gates the sim on window focus, so no dead window frames get recorded.
        """
        if not self.moved_this_take:
            return False
        self.tapes.append(list(self.current_tape))   # bank the whole take, aligned to tick 0
        if self.takes_used >= self.room.take_limit:
            self.restart_room()
        else:
            self._rebuild_entities()
        return True

    def fail_take(self) -> None:
        """A death (hazard or sentry): reset the whole room. Every banked take is cleared and the
        room starts over from zero, so dying costs you all your afterimages, not just the current
        run. (A voluntary reset with R, by contrast, keeps your banked takes and adds one.)"""
        self.restart_room()

    def restart_room(self) -> None:
        """Clear every take and start the room over."""
        self.tapes = []
        self.mode = Mode.PLAYING
        self._rebuild_entities()

    def next_room(self) -> bool:
        """Advance to the next room in the campaign and start it fresh (takes cleared). Returns
        True if there was a next room; False if this was the last one (the caller decides what a
        finished campaign does -- here, main() loops back to the first room)."""
        if self.is_last_room:
            return False
        self.room_i += 1
        self.room = self.rooms[self.room_i]
        self.restart_room()
        return True

    def restart_campaign(self) -> None:
        """Go back to the very first room and start over (used after the last room is solved)."""
        self.room_i = 0
        self.room = self.rooms[0]
        self.restart_room()

    def go_to_room(self, i: int) -> bool:
        """Jump straight to room index `i` (room-navigation arrows), clearing takes and starting it
        fresh. Returns True if it moved to a different, valid room; False if `i` is out of range or the
        current room."""
        if i < 0 or i >= len(self.rooms) or i == self.room_i:
            return False
        self.room_i = i
        self.room = self.rooms[i]
        self.restart_room()
        return True

    def toggle_pause(self) -> None:
        if self.mode == Mode.PLAYING:
            self.mode = Mode.PAUSED
        elif self.mode == Mode.PAUSED:
            self.mode = Mode.PLAYING

    def solve(self) -> None:
        self.mode = Mode.ROOM_SOLVED
