# libhpcalcs

`web/link.js` talks to the calculator over USB. Parts of what it knows about
the messages come from reading libhpcalcs, the connectivity library of the hplp
project (https://github.com/debrouxl/hplp), which is free software under the
GNU General Public License, version 2 or (at your option) any later version.

- Author: Lionel Debroux. Copyright (C) 2013 Lionel Debroux.
- Code patterns and snippets there come from libticables and libticalcs:
  Romain Lievin, Benjamin Moody and the other libti* contributors (their names
  are in `AUTHORS`, as the project gives them).

What `web/link.js` takes from it, in our own code and not copied: the command
bytes (`src/prime_cmd.h`), the layout of a file message and the two CRC-16 and
where they start and end (`src/prime_cmd.c`), the screenshot marker, the file
type numbers and their names (`src/typesprime.h`), the rule that programs and
notes go without a byte order mark, and the idea of reading a whole backup as
files followed by an empty message of its own command.

What it does not take: the first protocol's framing of reports is superseded
by the second protocol of this firmware, which libhpcalcs does not know; that
part (message and frame numbers, acknowledgements) comes from what the firmware
does, seen in `crates/prime-core/tests/usb.rs`.

`COPYING` is the license text of the library as it ships, and `AUTHORS` its
authors file, unchanged. Its source files are not in this repository.
