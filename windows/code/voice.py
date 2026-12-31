# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Is it a voice? A good guess, never certain.

A voice goes up and down in level and pitch all the time. Hiss, a whistle
and a bare carrier hardly change. Data sent in bursts may pass for a voice.
Needs numpy.

Knows nothing about the dongle, the speaker or the screen (brick rule).
"""

import collections

import numpy as np

VOICE, NO_VOICE, TOO_SHORT = 'VOICE', 'NO VOICE', 'TOO SHORT'
ORDER = '', TOO_SHORT, NO_VOICE, VOICE     # the later one says more

PIECE = 0.05          # seconds of sound measured at a time
PIECES = 40           # judged together: 2 seconds
LOWEST, HIGHEST = 250, 3200     # Hz: the part of the sound that is measured
BANDS = 10            # that part is cut into these, low notes to high
# How much they must change, in dB (standard deviation). From real clips: hiss, a
# whistle and a carrier gave up to 0.8 and 1.8, weak voices from 1.9 and 2.2
LEVEL_CHANGE = 1.3
BAND_CHANGE = 2.0
UNSTEADY = 2          # chunks left out when a signal begins: part of them is hiss
TINY = 1e-9           # stands in for no sound at all


def best(one, other):
    """Of two answers about the same signal or frequency, the one that says more."""
    return max(one, other, key=lambda answer: ORDER.index(answer) if answer in ORDER else 0)


class Judge:
    """Listens to one signal at a time."""

    def __init__(self, rate):
        self.size = round(PIECE * rate)
        notes = np.fft.rfftfreq(self.size, 1 / rate)
        first, last = np.searchsorted(notes, (LOWEST, HIGHEST))
        self.wide = (last - first) // BANDS
        self.part = slice(first, first + self.wide * BANDS)
        self.window = np.hanning(self.size)
        self.quiet()

    def quiet(self):
        """The signal has ended."""
        self.answer = ''
        self.voice_now = False     # in the last 2 seconds
        self.measured = collections.deque(maxlen=PIECES)
        self.weak()

    def weak(self):
        """The signal is there but was too weak just now: hiss came through. The
        chunk before may have some too."""
        self.unsteady = UNSTEADY
        self.waiting = b''
        self.left = np.zeros(0)

    def hear(self, sound):
        """One chunk, 16-bit, while the signal is strong enough. Gives the answer so far."""
        self.answer = self.answer or TOO_SHORT
        if self.unsteady:
            self.unsteady -= 1
            return self.answer
        ready, self.waiting = self.waiting, sound      # one chunk late, see weak()
        self.left = np.concatenate((self.left, np.frombuffer(ready, dtype=np.int16) / 32767))
        while len(self.left) >= self.size:
            piece, self.left = self.left[:self.size], self.left[self.size:]
            self.measured.append(self.measure(piece))
            if len(self.measured) == PIECES:
                level, *bands = np.std(self.measured, axis=0)
                self.voice_now = bool(level > LEVEL_CHANGE and np.mean(bands) > BAND_CHANGE)
                self.answer = best(self.answer, VOICE if self.voice_now else NO_VOICE)
        return self.answer

    def measure(self, piece):
        """The level, then each band compared with it, in dB."""
        power = np.abs(np.fft.rfft(piece * self.window)[self.part]) ** 2 + TINY
        level = 10 * np.log10(power.sum())
        return level, *(10 * np.log10(power.reshape(BANDS, self.wide).sum(axis=1)) - level)
