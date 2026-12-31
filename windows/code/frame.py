# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Cuts a window to a shape with round corners, for Windows. The desktop's frame is
outside the shape, so it does not show. It is still there: the window can be made small and
is on the taskbar as usual."""

import ctypes
from ctypes import wintypes


def take_off(window, x, y, wide, high, corner):
    """The shape, on what is inside the frame: left, top, width, height and how round the
    corners are. The window must be on the screen. True if it was done."""
    user, graphics = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
    graphics.CreateRoundRectRgn.restype = wintypes.HRGN
    outer = int(window.wm_frame(), 16)
    whole, inside = wintypes.RECT(), wintypes.POINT()
    if (not user.GetWindowRect(outer, ctypes.byref(whole))
            or not user.ClientToScreen(window.winfo_id(), ctypes.byref(inside))):
        return False
    left, top = inside.x - whole.left + x, inside.y - whole.top + y
    # Windows leaves out the last row and column, and wants the whole width of a corner
    shape = graphics.CreateRoundRectRgn(left, top, left + wide + 1, top + high + 1,
                                        2 * corner, 2 * corner)
    return bool(user.SetWindowRgn(outer, shape, True))     # the shape is Windows' own from here
