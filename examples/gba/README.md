# A ball for the Game Boy Advance

[ball.coil](ball.coil) is a Coil program that our own backend compiles for the console's processor, an
ARM7TDMI. The ball goes round the screen and comes back from its edges; the four arrows push it.
[start.s](start.s) is what the console does before the program, and [cartridge.ld](cartridge.ld) says where
things are in its memory.

Make the cartridge, at the top of the project (it needs `clang` with ARM, `ld.lld` and `llvm-objcopy`):

```sh
python3 tools/gba.py "$(which coil)" examples/gba/ball.coil ball.gba
```

To play it, open `ball.gba` in any Game Boy Advance emulator. In [mGBA](https://mgba.io) that is File, Load
ROM, or `mgba ball.gba`; its keys for the arrows are the keyboard's arrows. No file of the console's own
(a BIOS) is needed there.

Without a window, `tools/gba_play.py` draws a number of pictures with buttons held, and writes the last:

```sh
python3 tools/gba_play.py /usr/lib/x86_64-linux-gnu/libretro/mgba_libretro.so ball.gba ball.png 60 right,down
```

A real console starts only a cartridge that has Nintendo's own picture in its first bytes. It is not ours to
copy, so this one hasn't got it.
