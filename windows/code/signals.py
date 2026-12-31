# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""How strong every signal in view is, and the squelch.

Strength is in dB above the noise. The noise is the middle value of
everything in view, so a few signals do not move it. A guide only, not
calibrated. Needs numpy.

Knows nothing about sound, the speaker or the screen (brick rule).
"""

import numpy as np

SLICES = 1024      # the view is cut into this many, about 2.3 kHz each
MIDDLE = 2         # slices each side of the dongle's own false signal, ignored
TINY = 1e-12       # stands in for no power at all

GAP = 3.0          # dB below its opening strength that it closes, so it does not chatter
HOLD = 2           # weak chunks it stays open for (about 0.1 s)


class View:
    """The strengths in one chunk of dongle bytes."""

    def __init__(self, data, rate):
        self.rate = rate
        raw = np.frombuffer(data, dtype=np.uint8).astype(np.float32) - 127.5
        iq = raw.view(np.complex64) / 127.5
        blocks = iq[:len(iq) // SLICES * SLICES].reshape(-1, SLICES)
        spectrum = np.fft.fft(blocks * np.hanning(SLICES).astype(np.float32), axis=1)
        power = np.fft.fftshift((np.abs(spectrum) ** 2).mean(axis=0)) + TINY
        noise = np.median(power)
        centre = SLICES // 2
        power[centre - MIDDLE:centre + MIDDLE + 1] = noise
        self.power = power / noise       # lowest frequency first, 1 = noise

    def strength(self, offset_hz, width_hz):
        """dB above the noise, for the channel offset_hz above the dongle's
        own frequency. width_hz is the room between channels."""
        slice_hz = self.rate / SLICES
        middle = SLICES // 2 + round(offset_hz / slice_hz)
        side = round(width_hz / 2 / slice_hz)
        return 10 * np.log10(self.power[middle - side:middle + side + 1].mean())

    def strip(self, step_hz, side):
        """The strength of every channel, step_hz apart, side of them each
        way from the middle. Lowest first."""
        return tuple(float(self.strength(place * step_hz, step_hz)) for place in range(-side, side + 1))


def opening_strength(level):
    """The squelch knob, 0 to 10 -> dB above the noise. 0 is always open, 3 is
    8 dB."""
    return 2.0 + 2.0 * level if level else float('-inf')


class Squelch:
    """Open or muted, from one strength for each chunk."""

    def __init__(self):
        self.open = False
        self.weak = 0      # weak chunks in a row

    def update(self, strength, open_at):
        """True if it is open now."""
        if strength >= (open_at - GAP if self.open else open_at):
            self.open = True
            self.weak = 0
        elif self.open:
            self.weak += 1
            self.open = self.weak <= HOLD
        return self.open
