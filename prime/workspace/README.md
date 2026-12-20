# `workspace/`: the calculator's two disks

The calculator has a system disk `A:` and a user disk `C:`. The two folders here are those disks.

- `A/` holds two files of HP's (`dummy.DAT`, which HP's download calls `armfir.dat`, and
  `WINDOW/SYSTEM/SDKLIB.DLL`). They are not in this repository:
  `python3 tools/fetch-hp-files.py` unpacks them.
- `C/` starts empty. On its first start the firmware writes its own files there (the 18
  built-in applications and its settings) in the emulator's memory; nothing is written back
  to this folder.

Both folders are ignored by git. Lookup is case-insensitive and accepts either separator
(`prime_core::vfs`); `A:\WINDOW\SYSTEM\SDKLIB.DLL` is `A/WINDOW/SYSTEM/SDKLIB.DLL` here.
Free space is not measured from the computer's disk: it is a fixed number from the feed
(`Feed::free_space`), so a run is the same on every machine.
