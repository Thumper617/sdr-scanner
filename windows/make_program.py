# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Makes the ready-made program for Windows, and the zip file to give to other people, named
by the version. Run it on Windows, with PyInstaller. The zip is also opened here, to try it.

Only what is listed here goes in. The program's own text goes in too, in the folder source:
the licence asks for it.
"""

import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
CODE = HERE / 'code'
sys.path.insert(0, str(CODE))

import version

FOLDER = 'SDR-Scanner'         # what the zip opens into
NAME = 'SDR Scanner'           # the program
PAGES = ('TESTERS.txt', 'HOW_IT_WORKS.txt', 'SCANNER_GUIDE.png')


def build(folder):
    """The program and all it needs, in a folder in this folder."""
    PyInstaller.__main__.run([
        str(CODE / 'scanner.py'), '--name', NAME, '--windowed', '--icon', str(HERE / 'icon.png'),
        '--add-binary', f'{CODE / "rtlsdr.dll"};.', '--log-level', 'WARN', '--distpath', str(folder / 'made'),
        '--workpath', str(folder / 'work'), '--specpath', str(folder)])
    return folder / 'made' / NAME


def pack(program):
    """The new zip, beside this file."""
    source = [path for path in sorted(CODE.glob('*.py')) if not path.name.startswith('test_')]
    package = HERE / f'{FOLDER}-{version.VERSION}.zip'
    with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as new:
        for path in program.rglob('*'):
            new.write(path, Path(FOLDER) / path.relative_to(program))
        new.write(HERE / 'LICENSE', Path(FOLDER) / 'LICENSE.txt')
        for name in PAGES:
            new.write(HERE / name, Path(FOLDER) / name)
        for path in [*source, CODE / 'rtlsdr.dll', HERE / 'icon.png', HERE / 'LICENSE', Path(__file__)]:
            new.write(path, Path(FOLDER) / 'source' / path.relative_to(HERE))
    return package


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        made = pack(build(Path(work)))
    with zipfile.ZipFile(made) as package:
        # Only the last one's own parts go: a DSD-FME folder put beside them stays
        for name in {Path(name).parts[1] for name in package.namelist()}:
            old = HERE / FOLDER / name
            if old.is_dir():
                shutil.rmtree(old)
        package.extractall(HERE)
    print('Made', made)
