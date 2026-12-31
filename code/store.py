# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""What is remembered after the scanner is closed: the saved channels, the
scan blocks and a few settings. One small file in the user's own settings folder.

Knows nothing about the dongle, sound or the screen (brick rule).
"""

import json
import os
import pathlib
from typing import NamedTuple


def settings_file():
    folder = os.environ.get('XDG_CONFIG_HOME') or pathlib.Path.home() / '.config'
    return pathlib.Path(folder) / 'sdr-scanner' / 'settings.json'


class Block(NamedTuple):
    """A scan block."""
    name: str
    low: int            # Hz
    high: int           # Hz
    mode: str = ''      # how to listen to it, such as AM. '': not known, from an older file
    wide: bool = False


def block_kept(name, low, high, mode='', wide=False):
    return Block(str(name), int(low), int(high), str(mode), bool(wide))


class Store:

    def __init__(self, path):
        self.path = path
        self.channels = {}       # Hz -> name
        self.modes = {}          # Hz -> (mode, wide or not), for the channels that have one
        self.blocks = []         # Block
        self.settings = {}       # name -> whole number
        self.damaged = False     # the file could not be read, and was put aside
        try:
            kept = json.loads(path.read_text(encoding='utf-8'))
            channels = {int(hertz): str(name) for hertz, name, *_mode in kept['channels']}
            modes = {int(hertz): (str(mode), bool(wide))     # older files have none
                     for hertz, _name, *more in kept['channels'] if more for mode, wide in [more]}
            blocks = [block_kept(*block) for block in kept.get('blocks', [])]    # older files have none
            settings = {str(name): int(value) for name, value in kept['settings'].items()}
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            self.damaged = True
            os.replace(path, path.with_suffix('.damaged'))
            return
        self.channels, self.modes, self.blocks, self.settings = channels, modes, blocks, settings

    def save(self):
        """OSError if it cannot. The old file stays whole until the new one
        is ready."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix('.new')
        channels = [(hertz, name, *self.modes.get(hertz, ()))
                    for hertz, name in sorted(self.channels.items())]
        new.write_text(json.dumps({'channels': channels,
                                   'blocks': self.blocks, 'settings': self.settings}, indent=1), encoding='utf-8')
        os.replace(new, self.path)
