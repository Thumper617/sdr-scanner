#!/usr/bin/env python3
# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Makes the Windows installer, from the zip that make_program.py made. Run it on Linux, with
NSIS on the PC. The instructions are taken fresh from this folder, the program from the zip.
"""

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'code'))

import version

FOLDER = 'SDR-Scanner'         # what the zip opens into
PAGES = {'TESTERS.txt': 'TESTERS.txt', 'HOW_IT_WORKS.txt': 'HOW_IT_WORKS.txt',
         'SCANNER_GUIDE.png': 'SCANNER_GUIDE.png', 'LICENSE': 'LICENSE.txt'}
SOURCE = ('installer.nsi', 'make_installer.py')     # the licence asks for these too
SIZES = [(size, size) for size in (16, 24, 32, 48, 64, 128, 256)]


def gather(folder):
    """All that goes in the installer, in one folder."""
    with zipfile.ZipFile(HERE / f'{FOLDER}-{version.VERSION}.zip') as package:
        package.extractall(folder)
    files = folder / FOLDER
    for name, new in PAGES.items():
        (files / new).write_bytes((HERE / name).read_bytes())
    for name in SOURCE:
        (files / 'source' / name).write_bytes((HERE / name).read_bytes())
    Image.open(HERE / 'icon.png').save(files / 'icon.ico', sizes=SIZES)
    return files


def make(files, folder):
    """The installer, in this folder."""
    installer = folder / f'{FOLDER}-Setup-{version.VERSION}.exe'
    subprocess.run(['makensis', '-V2', '-WX', f'-DVERSION={version.VERSION}', f'-DFILES={files}',
                    f'-DOUT={installer}', str(HERE / 'installer.nsi')], check=True)
    return installer


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        try:
            print('Made', make(gather(Path(work)), HERE))
        except (OSError, subprocess.CalledProcessError) as error:
            sys.exit(f'No installer made: {error}')
