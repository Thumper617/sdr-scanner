# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The Last Heard list: one line for each signal, the newest first.

It is told the time and the frequency while a signal is there. Frequencies
are in Hz.

Knows nothing about the dongle, sound or the screen (brick rule).
"""

from dataclasses import dataclass, replace

import voice


@dataclass(frozen=True)
class Line:
    clock: str      # the time of day it began
    hertz: int
    began: float    # seconds
    ended: float    # seconds: when last heard
    live: bool      # it is there now
    name: str = ''  # the one the station sends, '' if none
    mode: str = ''  # such as FM
    sound: str = ''  # voice or not, see voice.py

    @property
    def length(self):
        """Such as 12 s, or 2 min 05 s."""
        seconds = max(1, round(self.ended - self.began))
        if seconds < 60:
            return f'{seconds} s'
        return f'{seconds // 60} min {seconds % 60:02} s'


class LastHeard:
    """The lines are never changed, only replaced, so one thread can read
    them while another adds to them."""

    def __init__(self, most, gap):
        self.most = most     # lines kept
        self.gap = gap       # seconds: a reply within this stays on the same line
        self.lines = ()

    def hear(self, now, clock, hertz, near=0, name='', mode='', sound=''):
        """A signal is there. Within near Hz of the newest line it is the same
        one, fine tuned. name: the one the station sends, if it has come."""
        if self.lines:
            newest, *older = self.lines
            if abs(newest.hertz - hertz) <= near and now - newest.ended <= self.gap:
                self.lines = (replace(newest, hertz=hertz, ended=now, live=True,
                                      name=name or newest.name, mode=mode,
                                      sound=voice.best(newest.sound, sound)), *older)
                return
        self.quiet()
        self.lines = (Line(clock, hertz, now, now, True, name, mode, sound), *self.lines)[:self.most]

    def quiet(self):
        """No signal, or we are no longer listening to it."""
        if self.lines and self.lines[0].live:
            self.lines = (replace(self.lines[0], live=False), *self.lines[1:])
