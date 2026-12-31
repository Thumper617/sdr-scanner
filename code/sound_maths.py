# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The sums: dongle samples in, sound out. Voice, FM or AM, narrow or wide, and
broadcast FM radio in mono. Also the signal for a DMR, Fusion, dPMR, D-STAR
or NXDN decoder, and the voice it sends back.

Copied from Leo's rtlsdr_rx.py, with the filters changed for the faster
dongle. Needs numpy.

Knows nothing about the dongle, the speaker or the screen (brick rule).
"""

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

AUDIO_RATE = 48000     # sound samples a second
FIRST_FACTOR = 10      # 2.4 million samples a second -> 240 thousand
SECOND_FACTOR = 5      # 240 thousand -> 48 thousand
RATE = AUDIO_RATE * FIRST_FACTOR * SECOND_FACTOR   # dongle samples a second wanted
VOICE = 3500           # Hz: the top of the voice, less hiss gets through
VOLUME = 0.5           # until the volume knob (brick 3): the hiss is loud
LEVEL_TIME = 2400      # sound samples an AM signal's strength is averaged over, 0.05 s
STRETCH = 1024         # dongle samples tuned at a time: quicker than one by one
TINY = 1e-9            # stands in for no signal at all
MUSIC = 17000          # Hz: the top of the music. The stereo tone at 19 kHz is kept out
DIGITAL_FACTOR = 6     # the decoder's voice, 8000 a second -> 48 thousand
CUSHION = 0.12         # seconds of that voice kept waiting, as it comes in lumps
SOFTEN = 50e-6         # seconds: stations here send the high notes louder, this undoes it


@dataclass(frozen=True)
class Width:
    """One kind of signal."""
    channel: int       # Hz: kept each side of the signal
    deviation: int     # Hz: full-size FM sound swings about this far. 0 is AM
    taps: int          # more = a sharper edge to the filter
    digital: int = 0   # channels a decoder sends the voice back in. 0 is for the ear, no decoder


NARROW = Width(6000, 2500, 241)    # 12.5 kHz channels
WIDE = Width(8000, 5000, 81)       # 25 kHz channels
AM_NARROW = Width(4200, 0, 241)    # 8.33 kHz channels
AM_WIDE = Width(10000, 0, 81)      # 25 kHz channels. Some ground stations are well off the middle
DMR = Width(6000, 2500, 241, digital=2)       # 12.5 kHz channels
FUSION = Width(6000, 2500, 241, digital=1)    # 12.5 kHz channels
DPMR = Width(3000, 2500, 241, digital=1)      # 6.25 kHz channels
DSTAR = Width(3500, 2500, 241, digital=1)     # 12.5 kHz channels, but the signal is narrower
NXDN_6 = Width(2900, 2500, 241, digital=1)    # 6.25 kHz channels
NXDN_12 = Width(5500, 2500, 241, digital=1)   # 12.5 kHz channels
# No two may be the same: the scanner picks the decoder by them
RADIO = Width(110000, 75000, 121)  # broadcast FM radio


def low_pass(taps, cutoff_hz, rate):
    """A plain low-pass filter (windowed sinc), gain 1."""
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff_hz / rate * n) * np.hamming(taps)
    return h / h.sum()


def music_filter(rate):
    """Keeps the music, and turns the high notes back down."""
    fade = np.exp(-np.arange(round(10 * SOFTEN * rate)) / (SOFTEN * rate))
    return np.convolve(low_pass(241, MUSIC, rate), fade / fade.sum())


class Decimator:
    """Filters with h, then keeps every factor-th sample. Carries on smoothly
    from one block to the next."""

    def __init__(self, factor, h):
        self.factor = factor
        self.h = h
        self.tail = np.zeros(len(h) - 1)
        self.start = 0

    def process(self, x):
        if not len(x):
            return x
        joined = np.concatenate((self.tail, x))
        if self.factor == 1:
            out = np.convolve(joined, self.h, 'valid')
        else:   # only the samples that are kept: working them all out is too slow for some PCs
            out = sliding_window_view(joined, len(self.h))[self.start::self.factor] @ self.h[::-1]
        self.start = (self.start - len(x)) % self.factor
        self.tail = joined[len(joined) - len(self.tail):]
        return out


class FmVoice:
    """The sound is in the changes of frequency."""

    def __init__(self, deviation, rate):
        self.last = 1 + 0j
        self.swing = 2 * np.pi * deviation / rate

    def process(self, signal):
        joined = np.concatenate(([self.last], signal))
        self.last = signal[-1]
        return np.angle(joined[1:] * np.conj(joined[:-1])) / self.swing


class AmVoice:
    """The voice is in the changes of strength, compared with the average
    around that moment. So weak and strong signals sound equally loud. It is
    half of LEVEL_TIME late, to see a signal begin before it is heard."""

    def __init__(self):
        self.tail = np.zeros(LEVEL_TIME)

    def process(self, signal):
        joined = np.concatenate((self.tail, np.abs(signal)))
        self.tail = joined[len(signal):]
        total = np.cumsum(joined)
        level = (total[LEVEL_TIME:] - total[:-LEVEL_TIME]) / LEVEL_TIME
        now = joined[LEVEL_TIME // 2:][:len(signal)]
        # a crackle is no louder than a voice
        return np.minimum(now / np.maximum(level, TINY) - 1, 1)


class DigitalVoice:
    """The decoder's voice, made ready for the speaker."""

    def __init__(self, channels):
        self.channels = channels
        self.smooth = Decimator(1, low_pass(121, VOICE, AUDIO_RATE) * DIGITAL_FACTOR)
        self.waiting = np.zeros(0)
        self.playing = False

    def process(self, voice, count):
        """voice: what has come, 16-bit, all channels. count: sound samples wanted
        now. Silence where there is no voice."""
        mixed = np.frombuffer(voice, dtype=np.int16).reshape(-1, self.channels).mean(axis=1)
        spread = np.zeros(len(mixed) * DIGITAL_FACTOR)
        spread[::DIGITAL_FACTOR] = mixed
        self.waiting = np.concatenate((self.waiting, self.smooth.process(spread)))
        if len(self.waiting) >= CUSHION * AUDIO_RATE:
            self.playing = True
        out = np.zeros(count)
        if self.playing:
            ready = self.waiting[:count]
            out[:len(ready)] = ready
            self.waiting = self.waiting[count:]
            self.playing = len(self.waiting) > 0
        return np.clip(out, -32767, 32767).astype(np.int16).tobytes()


class Receiver:
    """Dongle bytes in, sound out, for the signal offset_hz above the
    dongle's own frequency. width is one of the eleven above."""

    def __init__(self, offset_hz, width):
        self.tune(offset_hz)
        self.phase = 0.0
        self.whole = np.zeros(0)     # the latest FM signal before the sound is picked out
        middle_rate = RATE // FIRST_FACTOR
        if width is RADIO:
            self.steps = (Decimator(FIRST_FACTOR, low_pass(width.taps, width.channel, RATE)),
                          FmVoice(width.deviation, middle_rate),
                          Decimator(SECOND_FACTOR, music_filter(middle_rate)))
        else:
            self.steps = (Decimator(FIRST_FACTOR, low_pass(61, 80000, RATE)),
                          Decimator(SECOND_FACTOR, low_pass(width.taps, width.channel, middle_rate)),
                          FmVoice(width.deviation, AUDIO_RATE) if width.deviation else AmVoice())
            if not width.digital:
                self.steps += (Decimator(1, low_pass(31, VOICE, AUDIO_RATE)),)

    def tune(self, offset_hz):
        """A little up or down, with no break in the sound."""
        self.step = 2 * np.pi * offset_hz / RATE

    def process(self, data):
        raw = np.frombuffer(data, dtype=np.uint8).astype(np.float32) - 127.5
        iq = raw.view(np.complex64) / 127.5
        # The tuning wave: where each stretch starts, times the wave inside one stretch
        starts = np.exp(-1j * (self.phase + self.step * np.arange(0, len(iq), STRETCH)))
        inside = np.exp(-1j * self.step * np.arange(STRETCH))
        sound = iq * np.outer(starts, inside).ravel()[:len(iq)].astype(np.complex64)
        self.phase = (self.phase + self.step * len(iq)) % (2 * np.pi)
        for step in self.steps:
            sound = step.process(sound)
            if isinstance(step, FmVoice):
                self.whole = sound
            if not len(sound):
                return b''
        return (np.clip(sound * VOLUME, -1, 1) * 32767).astype(np.int16).tobytes()
