# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The PC's speakers, through the sound system built into Windows (waveOut).

Sound is 16-bit, one channel.

Knows nothing about the dongle, the sums or the screen (brick rule).
"""

import ctypes
import time

CUSHION = 0.3      # seconds of silence sent first, so the speaker never runs dry
MOST = 1.0         # seconds of sound waiting to be played: any more and send() waits
STUCK = 3.0        # seconds with nothing played: the speaker has stopped
LOOK = 0.01        # seconds between looks while waiting

DEFAULT_SPEAKER = 0xFFFFFFFF   # WAVE_MAPPER: the one chosen in Windows
PCM = 1
PLAYED = 1         # WHDR_DONE


class Format(ctypes.Structure):
    """WAVEFORMATEX"""
    _fields_ = [('kind', ctypes.c_uint16), ('channels', ctypes.c_uint16),
                ('rate', ctypes.c_uint32), ('bytes_a_second', ctypes.c_uint32),
                ('bytes_a_sample', ctypes.c_uint16), ('bits', ctypes.c_uint16),
                ('extra', ctypes.c_uint16)]


class Piece(ctypes.Structure):
    """WAVEHDR: one piece of sound. Windows sets PLAYED in flags when it is finished with."""
    _fields_ = [('data', ctypes.c_char_p), ('length', ctypes.c_uint32),
                ('recorded', ctypes.c_uint32), ('user', ctypes.c_size_t),
                ('flags', ctypes.c_uint32), ('loops', ctypes.c_uint32),
                ('next', ctypes.c_void_p), ('reserved', ctypes.c_size_t)]


def check(answer):
    if answer != 0:
        raise OSError(f'Windows sound error {answer}')


class Speaker:
    """Raises OSError if there is no speaker or it has stopped."""

    def __init__(self, rate):
        self.windows = ctypes.WinDLL('winmm')
        self.windows.waveOutOpen.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.POINTER(Format),
            ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32]
        for call in ('waveOutPrepareHeader', 'waveOutWrite', 'waveOutUnprepareHeader'):
            getattr(self.windows, call).argtypes = [ctypes.c_void_p, ctypes.POINTER(Piece),
                                                    ctypes.c_uint32]
        for call in ('waveOutReset', 'waveOutClose'):
            getattr(self.windows, call).argtypes = [ctypes.c_void_p]
        self.waiting = []       # pieces Windows still has: they must be kept until played
        self.most = int(2 * rate * MOST)
        self.silence = bytes(2 * int(rate * CUSHION))
        self.speaker = ctypes.c_void_p()
        check(self.windows.waveOutOpen(ctypes.byref(self.speaker), DEFAULT_SPEAKER,
                                       ctypes.byref(Format(PCM, 1, rate, 2 * rate, 2, 16, 0)),
                                       0, 0, 0))

    def start(self):
        self.play(self.silence)

    def send(self, sound):
        """Waits only if too much is still to be played."""
        self.clear_played()
        if not self.waiting:     # it ran dry: a new cushion, or it would keep crackling
            self.play(self.silence)
        self.play(sound)
        give_up = time.monotonic() + STUCK
        while sum(piece.length for piece in self.waiting) > self.most:
            if time.monotonic() > give_up:
                raise OSError('The speaker has stopped')
            time.sleep(LOOK)
            self.clear_played()

    def play(self, sound):
        piece = Piece(data=sound, length=len(sound))
        check(self.windows.waveOutPrepareHeader(self.speaker, piece, ctypes.sizeof(piece)))
        self.waiting.append(piece)
        check(self.windows.waveOutWrite(self.speaker, piece, ctypes.sizeof(piece)))

    def clear_played(self):
        while self.waiting and self.waiting[0].flags & PLAYED:
            piece = self.waiting.pop(0)
            self.windows.waveOutUnprepareHeader(self.speaker, piece, ctypes.sizeof(piece))

    def close(self):
        self.windows.waveOutReset(self.speaker)     # at once: this ends every piece
        for piece in self.waiting:
            self.windows.waveOutUnprepareHeader(self.speaker, piece, ctypes.sizeof(piece))
        self.windows.waveOutClose(self.speaker)
        self.waiting = []
