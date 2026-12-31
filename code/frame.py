# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Takes the desktop's frame off a window, and cuts the window to a shape with
round corners. For X11, or a desktop that runs X11 programs. Elsewhere the
window keeps its frame."""

import ctypes
import math

NO_FRAME = (2, 0, 0, 0, 0)     # Motif's hints: only the decorations are set, to none
LONGS, REPLACE = 32, 0         # XChangeProperty: the size of each number, and the mode
SHAPE_SEEN, SHAPE_SET = 0, 0   # XShapeCombineRectangles: the part that shows, and "exactly this"


class Rectangle(ctypes.Structure):
    _fields_ = [('x', ctypes.c_short), ('y', ctypes.c_short),
                ('wide', ctypes.c_ushort), ('high', ctypes.c_ushort)]


def rounded(x, y, wide, high, corner):
    """Rectangles (x, y, wide, high) that make one with round corners: one for
    each row at the top and the foot, and one for the middle."""
    parts = [(x, y + corner, wide, high - 2 * corner)]
    for row in range(corner):
        up = corner - row - 0.5
        cut = round(corner - math.sqrt(corner ** 2 - up ** 2))
        for level in (y + row, y + high - 1 - row):
            parts.append((x + cut, level, wide - 2 * cut, 1))
    return parts


def take_off(window, *shape):
    """shape: as for rounded(). The window must be on the screen. True if it
    could be asked for: the desktop has the last word."""
    if window.tk.call('tk', 'windowingsystem') != 'x11':
        return False
    try:
        x11, more = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXext.so.6')
    except OSError:
        return False
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.restype = ctypes.c_ulong
    display = x11.XOpenDisplay(window.winfo_screen().encode())
    if not display:
        return False
    display = ctypes.c_void_p(display)
    try:
        outer = ctypes.c_ulong(outer_window(x11, display, window.winfo_id()))
        hints = ctypes.c_ulong(x11.XInternAtom(display, b'_MOTIF_WM_HINTS', False))
        x11.XChangeProperty(display, outer, hints, hints, LONGS, REPLACE,
                            (ctypes.c_long * len(NO_FRAME))(*NO_FRAME), len(NO_FRAME))
        parts = [Rectangle(*part) for part in rounded(*shape)]
        more.XShapeCombineRectangles(display, outer, SHAPE_SEEN, 0, 0,
                                     (Rectangle * len(parts))(*parts), len(parts), SHAPE_SET, 0)
    finally:
        x11.XCloseDisplay(display)
    return True


def outer_window(x11, display, inner):
    """Tk puts its window inside another, and that is the one the desktop sees."""
    root, parent, children = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
    count = ctypes.c_uint()
    x11.XQueryTree(display, ctypes.c_ulong(inner), ctypes.byref(root), ctypes.byref(parent),
                   ctypes.byref(children), ctypes.byref(count))
    if children:
        x11.XFree(children)
    return inner if parent.value == root.value else parent.value
