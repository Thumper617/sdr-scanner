# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""One knob, turned with the mouse wheel. Used for all the knobs, and for
each ring of TUNE.

It only draws itself and reports each click of the wheel, or on the knob. What a
click means, and the angle to show, come from outside. Needs numpy and Pillow.

Knows nothing about the dongle, sound or channels (brick rule).
"""

import io
import math
import tkinter

import numpy as np
from PIL import Image, ImageDraw

FINE = 3           # pictures are drawn this many times too big, then shrunk: smooth edges
SHADOW = 6         # pixels the shadow falls, right and down
DIMPLE = '#0d1114'
POINTER = '#ff9c2b'
POINTER_OFF = '#59636a'
RING = '#ff9c2b'   # round the one the mouse is on


def picture_for_tk(picture):
    """A Pillow picture -> one Tk can show."""
    data = io.BytesIO()
    picture.save(data, 'PNG')
    return tkinter.PhotoImage(data=data.getvalue())


def draw_body(radius):
    """The knob without its mark: a shadow, a notched rim and a domed face."""
    big = radius * FINE
    size = 2 * (radius + SHADOW)
    middle = size * FINE / 2
    picture = Image.new('RGBA', (size * FINE, size * FINE))
    draw = ImageDraw.Draw(picture)

    def disc(r, colour, shift=0):
        draw.ellipse((middle - r + shift, middle - r + shift, middle + r + shift,
                      middle + r + shift), fill=colour)
    disc(big, '#101315', SHADOW * FINE)
    disc(big, '#5b656b')
    face = big * 0.86
    notches = max(60, radius)
    for notch in range(notches):
        angle = 2 * math.pi * notch / notches
        x, y = math.cos(angle), math.sin(angle)
        draw.line((middle + x * face, middle + y * face, middle + x * big, middle + y * big),
                  fill='#15191b', width=round(big * 0.02))
    disc(face, '#0b0d0e')
    face -= 2 * FINE
    row, column = np.mgrid[0:size * FINE, 0:size * FINE]
    away = np.hypot(column - middle + face * 0.3, row - middle + face * 0.4) / (face * 1.5)
    light, dark = np.array((88, 99, 105)), np.array((33, 38, 41))
    dome = light + (dark - light) * np.clip(away, 0, 1)[..., None]
    mask = Image.new('L', picture.size)
    ImageDraw.Draw(mask).ellipse((middle - face, middle - face, middle + face, middle + face),
                                 fill=255)
    picture.paste(Image.fromarray(dome.astype(np.uint8)), (0, 0), mask)
    return picture.resize((size, size), Image.LANCZOS)


class Knob:
    """turned(clicks) is called with 1 for wheel up and -1 for wheel down.
    turned=None: a knob for a later brick, drawn with a grey pointer.
    dimple: a finger hole instead of a pointer: how far out it is and its
    size, as parts of the radius. Such a knob lights up under the mouse.
    pressed() is called when the knob is clicked."""

    def __init__(self, canvas, x, y, radius, turned=None, dimple=None, pressed=None):
        self.canvas, self.x, self.y, self.radius = canvas, x, y, radius
        self.dimple = dimple
        self.picture = picture_for_tk(draw_body(radius))    # kept: Tk does not keep it
        # The mouse feels this disc, not the picture on it: a picture is square,
        # and its corners would hide the ring outside it. Disabled = not felt.
        self.disc = canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                                       fill=DIMPLE, outline='')
        canvas.create_image(x, y, image=self.picture, state='disabled')
        if dimple:
            self.mark = canvas.create_oval(0, 0, 0, 0, fill=DIMPLE, outline='#4b555b', width=2,
                                           state='disabled')
            edge = radius - 2
            glow = canvas.create_oval(x - edge, y - edge, x + edge, y + edge, outline=RING,
                                      width=3, state='hidden')
            canvas.tag_bind(self.disc, '<Enter>',
                            lambda _event: canvas.itemconfigure(glow, state='disabled'))
            canvas.tag_bind(self.disc, '<Leave>',
                            lambda _event: canvas.itemconfigure(glow, state='hidden'))
        else:
            self.mark = canvas.create_line(0, 0, 0, 0, width=5, capstyle='round',
                                           fill=POINTER if turned else POINTER_OFF,
                                           state='disabled')
        self.show(0)
        if turned:
            canvas.tag_bind(self.disc, '<Button-4>', lambda _event: turned(1))
            canvas.tag_bind(self.disc, '<Button-5>', lambda _event: turned(-1))
        if pressed:
            canvas.tag_bind(self.disc, '<Button-1>', lambda _event: pressed())

    def light(self, lit):
        """The pointer orange or dark. Dark, not gone: it still shows where the knob is set."""
        self.canvas.itemconfigure(self.mark, fill=POINTER if lit else DIMPLE)

    def show(self, angle):
        """The mark at this many degrees clockwise from straight up."""
        across, up = math.sin(math.radians(angle)), math.cos(math.radians(angle))

        def point(part):
            return self.x + across * self.radius * part, self.y - up * self.radius * part
        if self.dimple:
            x, y = point(self.dimple[0])
            size = self.radius * self.dimple[1]
            place = (x - size, y - size, x + size, y + size)
        else:
            place = (*point(0.4), *point(0.76))
        self.canvas.coords(self.mark, *place)
