# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The RTL-SDR dongle: opens it, tunes it and hands over what it receives.

Copied from Leo's rtlsdr_rx.py. It runs faster here, to see about 2 MHz at
once. Needs the RTL-SDR library (librtlsdr).

Knows nothing about sound, channels or the screen (brick rule).
"""

import ctypes
import ctypes.util

RATE = 2400000         # samples a second
READ_BYTES = 262144    # one chunk (2 bytes a sample), about 0.05 s

NO_LIBRARY = 'The RTL-SDR library is not installed'
NO_DONGLE = 'No dongle found: is it plugged in?'
BUSY = 'The dongle is busy: is another program using it?'
BAD_SETTINGS = 'The dongle would not take its settings'
STOPPED = 'The dongle has stopped'


class DongleError(Exception):
    """Something the user should be told, in plain words."""


class Dongle:
    """The dongle itself. It streams: every chunk is handed over as it
    arrives, so none is lost while the sums run."""

    def __init__(self):
        name = ctypes.util.find_library('rtlsdr')
        if not name:
            raise DongleError(NO_LIBRARY)
        try:
            lib = self.lib = ctypes.CDLL(name)
        except OSError:
            raise DongleError(NO_LIBRARY) from None
        lib.rtlsdr_get_device_count.restype = ctypes.c_uint32
        lib.rtlsdr_open.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32]
        for call, kind in (('rtlsdr_set_sample_rate', ctypes.c_uint32),
                           ('rtlsdr_set_center_freq', ctypes.c_uint32),
                           ('rtlsdr_set_tuner_gain_mode', ctypes.c_int),
                           ('rtlsdr_set_tuner_gain', ctypes.c_int)):
            getattr(lib, call).argtypes = [ctypes.c_void_p, kind]
        for call in ('rtlsdr_reset_buffer', 'rtlsdr_close', 'rtlsdr_cancel_async'):
            getattr(lib, call).argtypes = [ctypes.c_void_p]
        lib.rtlsdr_get_tuner_gains.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
        self.handler = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32,
                                        ctypes.c_void_p)
        lib.rtlsdr_read_async.argtypes = [ctypes.c_void_p, self.handler, ctypes.c_void_p,
                                          ctypes.c_uint32, ctypes.c_uint32]
        self.device = None

    def open(self, gain=None):
        """gain: fixed, in dB (the nearest the dongle has), or None for
        automatic."""
        if self.lib.rtlsdr_get_device_count() == 0:
            raise DongleError(NO_DONGLE)
        device = ctypes.c_void_p()
        if self.lib.rtlsdr_open(ctypes.byref(device), 0) != 0:
            raise DongleError(BUSY)
        self.device = device
        if (self.lib.rtlsdr_set_sample_rate(device, RATE) != 0
                or self.lib.rtlsdr_set_tuner_gain_mode(device, int(gain is not None)) != 0
                or (gain is not None and not self.fix_gain(gain))):
            self.close()
            raise DongleError(BAD_SETTINGS)

    def fix_gain(self, gain):
        """True if the dongle took it. The library counts in tenths of a dB."""
        count = self.lib.rtlsdr_get_tuner_gains(self.device, None)
        if count <= 0:
            return False
        gains = (ctypes.c_int * count)()
        self.lib.rtlsdr_get_tuner_gains(self.device, gains)
        nearest = min(gains, key=lambda tenths: abs(tenths - gain * 10))
        return self.lib.rtlsdr_set_tuner_gain(self.device, nearest) == 0

    def tune(self, centre_hz):
        if self.lib.rtlsdr_set_center_freq(self.device, centre_hz) != 0:
            raise DongleError(BAD_SETTINGS)

    def stream(self, take):
        """Hands every chunk (bytes) to take() until cancel(). Blocks."""
        def arrived(buffer, length, _context):
            take(ctypes.string_at(buffer, length))
        keep = self.handler(arrived)     # kept alive while the library uses it
        if (self.lib.rtlsdr_reset_buffer(self.device) != 0
                or self.lib.rtlsdr_read_async(self.device, keep, None, 0, READ_BYTES) != 0):
            raise DongleError(STOPPED)

    def cancel(self):
        self.lib.rtlsdr_cancel_async(self.device)

    def close(self):
        if self.device is not None:
            self.lib.rtlsdr_close(self.device)
            self.device = None
