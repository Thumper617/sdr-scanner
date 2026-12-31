# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The bands: a list of facts, and which band a frequency is in.

Knows nothing about the dongle, the sound or the screen (brick rule).
"""

import math
from dataclasses import dataclass
from fractions import Fraction

STEP = 12500                    # Hz: one narrow FM channel
FINEST = 3125                   # Hz: every channel outside the air band and CB is a multiple of this
AIR_STEP = Fraction(25000, 3)   # one air band channel, 8.33 kHz. Three fill an old 25 kHz one


@dataclass(frozen=True)
class Band:
    name: str       # as on its button
    low: int        # Hz
    high: int       # Hz
    start: int      # Hz: where its button goes
    channels: tuple = ()    # Hz: its numbered channels, 1 first
    step: Fraction = STEP   # Hz between channels
    am: bool = False        # AM, not FM
    radio: bool = False     # broadcast FM radio, much wider than a voice


PMR = tuple(446006250 + 12500 * place for place in range(16))
DPMR_STEP = 6250                # Hz: digital, half as wide. Each is beside a PMR channel, never on one
DPMR = tuple(446003125 + DPMR_STEP * place for place in range(32))
CB_STEP = 10000                 # Hz
CB = tuple(27601250 + CB_STEP * place for place in range(40))    # the UK ones, from Ofcom's IR 2027

BANDS = (
    Band('FM RADIO', 87500000, 108000000, 88000000, step=100000, radio=True),
    Band('4 m HAM', 70000000, 70500000, 70450000),
    Band('AIR BAND', 118000000, 137000000, 118000000, step=AIR_STEP, am=True),
    Band('2 m HAM', 144000000, 146000000, 145500000),
    Band('CB', CB[0], CB[-1], CB[0], CB, step=CB_STEP),
    Band('PMR', PMR[0], PMR[-1], PMR[0], PMR),
    Band('dPMR', DPMR[0], DPMR[-1], DPMR[0], DPMR, step=DPMR_STEP),
    Band('70 cm HAM', 430000000, 440000000, 433500000),
)


def band_at(hertz):
    """The band this frequency is in, or None. PMR and dPMR share the same
    space, so a numbered channel comes first."""
    return next((band for band in BANDS if hertz in band.channels),
                next((band for band in BANDS if band.low <= hertz <= band.high), None))


def step_at(hertz):
    """Hz between channels here."""
    band = band_at(hertz)
    return band.step if band else STEP


def am_at(hertz):
    """Is AM used here?"""
    band = band_at(hertz)
    return band is not None and band.am


def radio_at(hertz):
    """Is this broadcast FM radio?"""
    band = band_at(hertz)
    return band is not None and band.radio


def on_channel(hertz):
    """In whole Hz. In the air band, the nearest channel. The published numbers
    of the 8.33 kHz channels are not quite their frequencies: 118.005, 118.010
    and 118.015 are the three from 118.000 up."""
    if step_at(hertz) != AIR_STEP:
        return round(hertz)
    block, rest = divmod(round(hertz), 25000)
    place = rest // 5000 - 1 if rest in (5000, 10000, 15000) else round(rest / AIR_STEP)
    return round(block * 25000 + place * AIR_STEP)


def next_channel(hertz, clicks):
    """This many channels up or down. From between two channels, the first
    click goes to the nearest one that way."""
    step = step_at(hertz)
    if step == AIR_STEP:
        on_one = on_channel(hertz) == hertz
    else:
        on_one = step % FINEST == 0 and hertz % (FINEST if step <= STEP else step) == 0
    if on_one:
        return hertz + clicks * step
    band = band_at(hertz)
    first = band.low if band and band.channels else 0
    place = Fraction(hertz - first) / step
    return first + ((math.floor(place) if clicks > 0 else math.ceil(place)) + clicks) * step
