# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The name a broadcast FM station sends along with its music (RDS). Needs numpy.

The name comes as slow data on a tone of 57 kHz, above the music: 1187.5 bits
a second, in groups of four blocks. Some groups hold two letters of the name.

Knows nothing about the dongle, the speaker or the screen (brick rule).
"""

import numpy as np

import sound_maths

RATE = sound_maths.RATE // sound_maths.FIRST_FACTOR    # samples a second wanted
FACTOR = 10                    # down to 24 thousand a second
TONE = 57000                   # Hz
ROOM = 2400                    # Hz: the data reaches this far each side of the tone
WAVE = 80                      # samples in which the tone goes round a whole number of times
BITS, SPAN = 19, 384           # this many bits last exactly this many of the slower samples
STARTS = 20                    # places a bit could start, one sample apart
MEMORY = 0.9                   # how much the older strengths count, for finding the start
BETTER = 1.1                   # another start must be this much stronger to be believed
BLOCK = 26                     # bits: 16 of data and 10 to check them
CHECK = 0x5B9                  # the sum the check bits are made with
FIRST, SECOND, FOURTH = 0x0FC, 0x198, 0x1B4    # marks in them: which block of the group it is
PARTS = 4                      # a name is four pairs of letters


def check_bits(data):
    """The 10 that go with these 16."""
    rest = data << 10
    for place in range(25, 9, -1):
        if rest >> place & 1:
            rest ^= CHECK << (place - 10)
    return rest


def block_data(block, mark):
    """The 16 bits, or None if this is not a whole block with that mark."""
    data = block >> 10
    return data if check_bits(data) ^ mark == block & 0x3FF else None


class Bits:
    """Finds the bits in the station's whole signal."""

    def __init__(self):
        self.count = 0         # samples so far, round and round WAVE
        self.tone = np.exp(-2j * np.pi * TONE / RATE * np.arange(WAVE))
        self.slower = sound_maths.Decimator(FACTOR, sound_maths.low_pass(161, ROOM, RATE))
        # Each bit is one whole wave, up then down or down then up
        length = SPAN / BITS
        wave = np.sin(2 * np.pi * (np.arange(STARTS) + 0.5) / length)
        self.matcher = sound_maths.Decimator(1, wave / STARTS)
        self.places = np.round(np.arange(BITS) * length).astype(int)
        self.waiting = np.zeros(0, dtype=complex)
        self.strengths = np.zeros(STARTS)
        self.start = 0
        self.last = 0j

    def process(self, whole):
        tone = np.resize(np.roll(self.tone, -self.count), len(whole))
        self.count = (self.count + len(whole)) % WAVE
        self.waiting = np.concatenate(
            (self.waiting, self.matcher.process(self.slower.process(whole * tone))))
        bits = []
        while len(self.waiting) >= SPAN + STARTS:
            looks = self.waiting[self.places + np.arange(STARTS)[:, None]]
            self.waiting = self.waiting[SPAN:]
            self.strengths = MEMORY * self.strengths + (np.abs(looks) ** 2).sum(axis=1)
            best = int(self.strengths.argmax())
            if self.strengths[best] > BETTER * self.strengths[self.start]:
                self.start = best
            waves = np.concatenate(([self.last], looks[self.start]))
            self.last = waves[-1]
            # A 1 is a wave the other way up from the one before
            bits += (np.real(waves[1:] * np.conj(waves[:-1])) < 0).tolist()
        return bits


class Station:
    """The name of one station, '' until all of it has come."""

    def __init__(self):
        self.name = ''
        self.bits = Bits()
        self.group = 0         # the latest 104 bits
        self.parts = {}        # place in the name -> two letters

    def hear(self, whole):
        """whole: the station's signal, before the music is picked out."""
        for bit in self.bits.process(whole):
            self.group = (self.group << 1 | bit) & (1 << 4 * BLOCK) - 1
            self.look()

    def look(self):
        """Is it a whole group now, with a piece of the name?"""
        one = (1 << BLOCK) - 1
        letters = block_data(self.group & one, FOURTH)
        if letters is None:
            return
        kind = block_data(self.group >> 2 * BLOCK & one, SECOND)
        if kind is None or kind >> 12 or block_data(self.group >> 3 * BLOCK, FIRST) is None:
            return
        self.letters(kind % PARTS, letters)

    def letters(self, place, pair):
        text = ''.join(chr(code) if 32 <= code < 127 else ' ' for code in pair.to_bytes(2, 'big'))
        if self.parts.get(place, text) != text:
            self.parts = {}    # a new name has begun
        self.parts[place] = text
        if len(self.parts) == PARTS:
            self.name = ''.join(self.parts[place] for place in range(PARTS)).strip()
