#!/usr/bin/env python3
"""Play a cartridge without a window: tools/gba_play.py CORE CARTRIDGE PICTURE.png PICTURES [BUTTONS]

CORE is mGBA as a library (Debian and Ubuntu: the package libretro-mgba has mgba_libretro.so). It draws
PICTURES pictures with BUTTONS held (such as `right,down`) and writes the last to PICTURE.png.
"""
import ctypes
import struct
import sys
import zlib
from pathlib import Path

BUTTONS = {"b": 0, "select": 2, "start": 3, "up": 4, "down": 5, "left": 6, "right": 7, "a": 8, "l": 10, "r": 11}


class Game(ctypes.Structure):
    _fields_ = [("path", ctypes.c_char_p), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t), ("meta", ctypes.c_char_p)]


class Player:
    """A console with a cartridge in it. `picture` is what it shows: rows of (red, green, blue), of 0 to 255."""

    def __init__(self, core, cartridge):
        self.core = ctypes.CDLL(str(core))
        self.held, self.form, self.picture = set(), 0, None
        environment = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_uint, ctypes.c_void_p)(self._environment)
        video = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t)(self._video)
        sample = ctypes.CFUNCTYPE(None, ctypes.c_int16, ctypes.c_int16)(lambda left, right: None)
        batch = ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t)(lambda data, count: count)
        poll = ctypes.CFUNCTYPE(None)(lambda: None)
        state = ctypes.CFUNCTYPE(ctypes.c_int16, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint)(
            lambda port, device, index, button: int(port == 0 and device == 1 and button in self.held))
        self.kept = [environment, video, sample, batch, poll, state]
        self.core.retro_set_environment(environment)
        self.core.retro_init()
        self.core.retro_set_video_refresh(video)
        self.core.retro_set_audio_sample(sample)
        self.core.retro_set_audio_sample_batch(batch)
        self.core.retro_set_input_poll(poll)
        self.core.retro_set_input_state(state)
        data = Path(cartridge).read_bytes()
        self.data = ctypes.create_string_buffer(data, len(data))
        self.core.retro_load_game.restype = ctypes.c_bool
        if not self.core.retro_load_game(ctypes.byref(Game(str(cartridge).encode(), ctypes.addressof(self.data), len(data), None))):
            raise SystemExit(f"FAIL {cartridge}: the emulator does not take it")

    def _environment(self, command, data):
        if command == 10:       # which form pixels have
            self.form = ctypes.cast(data, ctypes.POINTER(ctypes.c_int))[0]
            return True
        return False

    def _video(self, data, width, height, pitch):
        if not data:            # as the one before
            return
        rows = []
        for y in range(height):
            row = ctypes.string_at(data + y * pitch, width * (4 if self.form == 1 else 2))
            if self.form == 1:
                rows.append([(p >> 16 & 255, p >> 8 & 255, p & 255) for (p,) in struct.iter_unpack("<I", row)])
            elif self.form == 2:
                rows.append([((p >> 11) * 255 // 31, (p >> 5 & 63) * 255 // 63, (p & 31) * 255 // 31) for (p,) in struct.iter_unpack("<H", row)])
            else:
                rows.append([((p >> 10 & 31) * 255 // 31, (p >> 5 & 31) * 255 // 31, (p & 31) * 255 // 31) for (p,) in struct.iter_unpack("<H", row)])
        self.picture = rows

    def play(self, pictures, held=()):
        self.held = {BUTTONS[name] for name in held}
        for _ in range(pictures):
            self.core.retro_run()
        return self.picture


def png(rows):
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    data = b"".join(b"\0" + bytes(c for pixel in row for c in pixel) for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(data)) + part(b"IEND", b""))


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        raise SystemExit(__doc__)
    shown = Player(sys.argv[1], sys.argv[2]).play(int(sys.argv[4]), sys.argv[5].split(",") if len(sys.argv) == 6 else ())
    if shown is None:
        raise SystemExit("FAIL it drew no picture")
    Path(sys.argv[3]).write_bytes(png(shown))
