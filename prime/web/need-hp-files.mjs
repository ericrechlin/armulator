// SPDX-License-Identifier: GPL-2.0-or-later
// Imported first by the checks that boot the firmware: stop with a clear message when
// HP's files have not been unpacked (python3 tools/fetch-hp-files.py).
import { existsSync } from 'node:fs';

if (!existsSync(new URL('../firmware/armfir.elf', import.meta.url))
    || !existsSync(new URL('../workspace/A/WINDOW/SYSTEM/SDKLIB.DLL', import.meta.url))) {
  console.error('HP files missing: run `python3 tools/fetch-hp-files.py` (see the README)');
  process.exit(2);
}
