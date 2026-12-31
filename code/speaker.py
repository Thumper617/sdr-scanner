# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The PC's speakers, through aplay (part of Linux's alsa-utils).

Copied from Leo's rtlsdr_rx.py. Sound is 16-bit, one channel.

Knows nothing about the dongle, the sums or the screen (brick rule).
"""

import subprocess

CUSHION = 0.3      # seconds of silence sent first, so the speaker never runs dry
STOP_WAIT = 3.0    # seconds to wait for aplay to finish


class Speaker:
    """Raises OSError if aplay is missing or has stopped."""

    def __init__(self, rate):
        # Its own session: Ctrl+C then reaches the scanner only, which
        # closes the speaker itself.
        self.aplay = subprocess.Popen(['aplay', '-q', '-t', 'raw', '-r', str(rate),
                                       '-f', 'S16_LE', '-c', '1'],
                                      stdin=subprocess.PIPE, start_new_session=True)
        self.silence = bytes(2 * int(rate * CUSHION))

    def start(self):
        self.send(self.silence)

    def send(self, sound):
        """All of it at once: Python would hold back the last part."""
        self.aplay.stdin.write(sound)
        self.aplay.stdin.flush()

    def close(self):
        self.aplay.terminate()   # at once: up to a second of sound may be waiting
        try:
            self.aplay.stdin.close()
        except OSError:
            pass   # it had already gone
        try:
            self.aplay.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            self.aplay.kill()
            self.aplay.wait()
