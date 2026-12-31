# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The radio's screen: draws the look and reports what the user does.

Everything it shows is handed to show(). Everything the user does goes out
through the calls given to it.
Needs Tk, numpy and Pillow.

Knows nothing about the dongle, the sums or the speaker (brick rule).
"""

import time
import tkinter
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

import knob
import version

WIDE, HIGH = 1400, 800
CASE = 20, 20, 1360, 760, 28   # left, top, width, height and how round the corners are
INK = '#241400'                # the display's writing, and that of a button in use
GLOW = '#ffb54a', '#f49a20'    # the display, top and foot, and a button in use
FAINT = '#cf8a28'              # meter blocks not lit
ORANGE = '#ff9c2b'
WHITE = '#e4e9ec'
GREY = '#707b82'               # the scroll bar
GREEN, RED, DARK = '#45d66b', '#e5533d', '#39434a'    # the lights
FONT = 'DejaVu Sans'           # plain zeros, and figures all the same width

METER_BLOCKS = 30
METER_STEP = 2                 # dB for each block
STRIP_LEFT, STRIP_RIGHT = 112, 868
STRIP_TOP, STRIP_FOOT = 362, 415
TALLEST = 45                   # dB, one pixel each
CLEAR = 6                      # dB: a bar this tall is a signal worth clicking
NEARBY = 2                     # bars each side of a click that count as a hit,
CLICK_ROOM = 10                # if they are no further from it than this
LABEL_EVERY = 500000           # Hz between the numbers under the strip
SMALL_KNOBS = 385              # the middle of volume and squelch, down the case
KNOB_TOP = 10                  # volume and squelch go from 0 to this
LONG_PRESS = 1000              # ms, for SKIP
FLASH = 150                    # ms SKIP and SAVE stay lit after they are let go
BLINK = 0.5                    # seconds for one flash of VOLUME's pointer while muted, on and off
LONGEST_NAME = 20              # letters in a channel name
LETTER = 10.5                  # how wide a letter under the strip is
# The middle of each line of the scan blocks, or of MEMORY. All above the strip: a click
# that closes the list must not count as one on the strip too.
BLOCK_ROWS = range(158, 341, 26)
BLOCK_COLUMNS = (110, 430, 570, 700)
PANEL_BAR = 806, 146, 812, 352     # left, top, right, foot of their scroll bar
LIST_ROWS = range(641, 730, 22)    # the middle of each line of Last Heard
LIST_COLUMNS = (90, 190, 500, 760)
LIST_BOX = 70, 600, 840, 144   # left, top, width, height: level with the number pad
LIST_BAR = 896, 631, 902, 736  # left, top, right, foot of its scroll bar
SHORTEST_BAR = 12              # the least the moving part of either shrinks to

OWN = 'MEMORY'                 # its button, and the title of its list
BANDS = ('FM RADIO', 'AIR BAND', '4 m HAM', '2 m HAM', 'CB', 'PMR', '70 cm HAM', OWN)
BLOCKS = 'SCAN BLOCKS'         # its button, and the title of its list
ABOUT = 'ABOUT'                # the title of the licence notice
NOTICE = (f'SDR Scanner {version.VERSION} by M8MLA', 'Copyright (c) 2026 M8MLA', '',
          'Free to use, change and share under the', 'GNU General Public License, version 3 or later.',
          'It comes with ABSOLUTELY NO WARRANTY.', '',
          'The full licence is in the file LICENSE, kept with', 'the program, and at www.gnu.org/licenses')
ACTIONS = ('SCAN', BLOCKS, 'HOLD', 'SKIP', 'SAVE')
# Their buttons, and what the display says
MODES = ('FM', 'AM', 'DMR', 'D-STAR', 'FUSION', 'dPMR', 'NXDN 6', 'NXDN 12')
FAST = 'FAST'                  # its button, which says SLOW when it is on
# The two lines of buttons, right across the case: bands over actions, then
# FM over AM, then CB, PMR and the digital modes.
TOP = ('FM RADIO', 'AIR BAND', '4 m HAM', '2 m HAM', '70 cm HAM', OWN,
       'FM', 'CB', 'PMR', 'DMR', 'D-STAR')
LOW = (*ACTIONS, FAST, 'AM', 'FUSION', 'dPMR', 'NXDN 6', 'NXDN 12')
TOP_LINE, LOW_LINE = 472, 536
BUTTON, BUTTON_GAP = 108, 7.2  # how wide: eleven fill the case from 70 to 1330
BACK = '←'                     # Backspace
# The number pad: each key's column and line, and how many of them it covers
PAD = {**{figure: (place % 4, place // 4, 1, 1) for place, figure in enumerate('123456789.')},
       '0': (2, 2, 2, 1), BACK: (4, 0, 1, 1), 'ENTER': (4, 1, 1, 2)}
# The same on the keyboard, by Tk's names for the keys. On Windows its number pad has the same names
KEYS = {'period': '.', 'Return': 'ENTER', 'BackSpace': BACK,
        **{figure: figure for figure in '0123456789'}}
NOTCH = 120                    # one click of a mouse wheel, in Windows' own measure
LONGEST = 10                   # figures that fit the display, with the point
BIG, LESS_BIG = 104, 92        # the frequency's size, and with that many figures
FIGURE = 72                    # how wide one of the big ones is
TYPING_WAIT = 5.0              # seconds after the last press before typing is dropped


@dataclass
class Heard:
    """One line of Last Heard."""
    clock: str
    band: str                  # '' if none
    hertz: int
    length: str
    live: bool                 # it is there now
    began: float               # seconds: no two lines have the same


@dataclass(frozen=True)
class Channel:
    """One saved or numbered channel."""
    hertz: int
    name: str
    mode: str = ''      # the one it was saved with, '' if none
    wide: bool = False


@dataclass
class Reading:
    """What the screen shows."""
    hertz: int
    volume: int
    squelch: int
    muted: bool = False
    wide: bool = False         # wide, not narrow
    mode: str = 'FM'           # or another of MODES
    radio: bool = False        # broadcast FM radio: it has only one width
    running: bool = False      # the dongle is sending
    busy: bool = False         # the squelch is open
    strength: float = 0.0      # dB above the noise
    strip: tuple = ()          # dB above the noise, one for each bar
    strip_start: int = 0       # Hz, the first bar
    strip_step: float = 1      # Hz between bars
    fault: str = ''
    band: str = ''             # the band button to light, '' if none
    name: str = ''             # of the channel or band, '' if none
    saved: tuple = ()          # the saved Channels, lowest first
    channels: tuple = ()       # the strip has one bar for each of these Channels,
                               # or is the live strip if there are none
    caller: str = ''           # who is talking on DMR, FUSION or D-STAR, '' if not known
    notice: str = ''           # a short message for the user
    slow: bool = False         # a slow scan, not a fast one
    scanning: bool = False     # a scan is on
    held: bool = False         # it is held on this channel
    searching: bool = False    # it has not stopped on a channel
    passing: int = 0           # Hz, shown in place of hertz while searching, 0 if none
    ignored: int = 0           # channels left alone until the scanner is closed
    blocks: tuple = ()         # scan blocks: (name, lowest Hz, highest Hz, mode, wide or not)
    in_block: bool = False     # one of them is being scanned
    last_heard: tuple = ()     # Heard lines, the newest first


def bar_gap(bars):
    """How far apart the bars of the live strip are."""
    return (STRIP_RIGHT - STRIP_LEFT) / max(1, bars - 1)


def picked(strip, bar):
    """The bar meant by a click: the tallest one nearby if it is a signal,
    or else the one clicked."""
    room = min(NEARBY, int(CLICK_ROOM / bar_gap(len(strip))))
    near = range(max(0, bar - room), min(len(strip), bar + room + 1))
    best = max(near, key=lambda this: strip[this])
    return best if strip[best] >= CLEAR else bar


def shaded(wide, high, top, foot, corner, outline=None, line=0):
    """A box with round corners, its colour changing from top to foot."""
    fine = knob.FINE
    size = (wide * fine, high * fine)
    top, foot = (np.array(Image.new('RGB', (1, 1), colour).getpixel((0, 0)), dtype=float)
                 for colour in (top, foot))
    down = np.linspace(0, 1, size[1])[:, None, None]
    fill = np.broadcast_to(top + (foot - top) * down, (size[1], size[0], 3)).astype(np.uint8)
    mask = Image.new('L', size)
    box = (0, 0, size[0] - 1, size[1] - 1)
    ImageDraw.Draw(mask).rounded_rectangle(box, corner * fine, fill=255)
    picture = Image.new('RGBA', size)
    picture.paste(Image.fromarray(fill), (0, 0), mask)
    if outline:
        ImageDraw.Draw(picture).rounded_rectangle(box, corner * fine, outline=outline,
                                                  width=line * fine)
    return picture.resize((wide, high), Image.LANCZOS)


class Screen:
    """turn_tune, turn_fine, turn_volume and turn_squelch get 1 or -1. go_to gets Hz.
    press_mute gets nothing. press_band gets the band's name, and enter gets
    the figures typed. press_mode gets one of MODES. press_width, press_scan,
    press_hold and press_slow get nothing. press_skip gets the Hz shown when it was pressed, and True for a
    long press. press_save gets the Hz and the name typed, and press_delete
    the Hz. press_block and delete_block get a scan block. add_block gets the
    name, from and to as typed, and answers False if they cannot be used."""

    def __init__(self, window, turn_tune, turn_fine, turn_volume, turn_squelch, go_to,
                 press_mute, press_band, enter, press_width, press_mode, press_scan, press_hold, press_skip,
                 press_slow, press_save, press_delete, press_block, add_block,
                 delete_block):
        window.title('SDR Scanner')
        window.resizable(False, False)
        self.window = window
        self.held_at = 0, 0      # where on the window the mouse has hold of it
        self.go_to, self.press_band, self.enter = go_to, press_band, enter
        self.typed = ''          # on the number pad, not entered yet
        self.typed_at = 0.0
        self.press_skip, self.press_save, self.press_delete = press_skip, press_save, press_delete
        self.press_block, self.add_block, self.delete_block = press_block, add_block, delete_block
        self.listing = None      # the lines of the open list, None while none is open
        self.title = None        # which it is: BLOCKS, OWN, ABOUT or a new block
        self.first = 0           # how many lines of the open list are above the ones shown
        self.new_mode = None     # on the page for a new block: the mode it will have
        self.boxes = []          # name, from and to, while a new block is typed
        self.down = None         # (timer, act, Hz) while SKIP or SAVE is down, until it is a long press
        self.pushed = None       # SKIP or SAVE while it is lit
        self.flash = None        # the timer that ends the light
        self.naming = None       # (Hz, the box, its items) while a name is typed
        self.labelled = None     # what the numbers under the strip were drawn for
        self.list_top = None     # when the top line of Last Heard began, None = the newest line
        self.reading = None
        self.pictures = []       # kept: Tk does not keep them for us
        self.canvas = tkinter.Canvas(window, width=WIDE, height=HIGH, bg='#0e1011',
                                     highlightthickness=0)
        self.canvas.pack()
        self.draw_case()
        self.draw_display(press_width)
        self.draw_buttons({'SCAN': press_scan, BLOCKS: self.blocks_pressed,
                           'HOLD': press_hold, 'SKIP': self.skip_down,
                           'SAVE': self.save_down},
                          press_mode, press_slow)
        self.tune = knob.Knob(self.canvas, 1140, 232, 135, turn_tune, dimple=(0.735, 0.085))
        self.turn_fine, self.fine_angle = turn_fine, 0
        self.fine = knob.Knob(self.canvas, 1140, 232, 82, self.fine_turned, dimple=(0.52, 0.2))
        self.volume = self.small_knob(1009, 'VOLUME', turn_volume, press_mute)
        self.squelch = self.small_knob(1271, 'SQUELCH', turn_squelch)
        self.text(1140, 398, 'T U N E', 17, WHITE)
        self.canvas.bind('<Button-1>', self.clicked)
        self.canvas.bind('<ButtonRelease-1>', self.let_go)
        self.wheeled = 0         # how far the wheel has gone since the last whole click
        for wheel in ('<MouseWheel>', '<TouchpadScroll>'):
            self.canvas.bind(wheel, self.wheel)
        for key, button in KEYS.items():
            window.bind(f'<Key-{key}>', lambda event, button=button: self.key_pressed(event, button))

    # Drawing, once

    def text(self, x, y, words, size, colour=INK, anchor='center', weight='bold'):
        return self.canvas.create_text(x, y, text=words, fill=colour, anchor=anchor,
                                       font=(FONT, -size, weight))

    def box(self, x, y, picture):
        shown = knob.picture_for_tk(picture)
        self.pictures.append(shown)
        return self.canvas.create_image(x, y, image=shown, anchor='nw')

    def draw_case(self):
        left, top, wide, high, corner = CASE
        case = self.box(left, top, shaded(wide, high, '#30373b', '#1b1f22', corner, '#5a656b', 2))
        self.canvas.tag_bind(case, '<Button-1>', self.grab)
        self.canvas.tag_bind(case, '<B1-Motion>', self.drag)
        # In place of the ones on the desktop's frame
        self.button(1272, 44, 26, 24, '–', 15, self.window.iconify)
        self.button(1304, 44, 26, 24, 'X', 13, self.window.quit)
        for x in (48, 1352):
            for y in (48, 752):
                self.canvas.create_oval(x - 9, y - 9, x + 9, y + 9, fill='#7d888d',
                                        outline='#0e1011', width=2)
                self.canvas.create_line(x - 6, y - 6, x + 6, y + 6, fill='#1b1f22', width=3)
        for item in (self.text(80, 56, 'SDR SCANNER', 21, ORANGE, anchor='w'),
                     self.text(262, 58, 'by M8MLA', 13, WHITE, anchor='w')):
            self.canvas.tag_bind(item, '<Button-1>', lambda _event: self.name_pressed())
        self.text(1062, 56, 'BUSY', 13, WHITE, anchor='e')
        self.text(1190, 56, 'DONGLE', 13, WHITE, anchor='e')
        self.busy, self.running = (
            self.canvas.create_oval(x - 8, 47, x + 8, 63, fill=DARK, outline='')
            for x in (1080, 1208))
        left, top, wide, high = LIST_BOX
        self.box(left, top, shaded(wide, high, '#0b0f12', '#0b0f12', 12, '#4b555b', 2))
        self.list_bar = self.canvas.create_rectangle(*LIST_BAR, fill=GREY, outline='',
                                                     state='hidden')
        self.text(90, 617, 'LAST HEARD', 13, ORANGE, anchor='w')
        self.list = [[self.text(x, y, '', 15, anchor='w', weight='normal') for x in LIST_COLUMNS]
                     for y in LIST_ROWS]

    def grab(self, event):
        self.held_at = event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y()

    def drag(self, event):
        across, down = self.held_at
        self.window.geometry(f'+{event.x_root - across}+{event.y_root - down}')

    def draw_display(self, press_width):
        self.box(70, 85, shaded(840, 372, '#0a0c0d', '#0a0c0d', 14))
        self.box(84, 99, shaded(812, 344, *GLOW, 8))
        self.ignored = self.text(104, 126, '', 15, anchor='w')
        self.clock = self.text(876, 127, '', 21, anchor='e')
        self.message = self.text(104, 176, '', 22, anchor='w')
        self.band = self.text(104, 174, '', 38, anchor='w')
        self.caller = self.text(104, 175, '', 26, anchor='w')
        self.state = self.text(876, 176, '', 21, anchor='e')
        self.frequency = self.text(100, 246, '', BIG, anchor='w')
        unit = self.text(725, 272, 'MHz', 28, anchor='w')
        self.width = self.text(803, 248, '', 16, anchor='w')
        self.mode = self.text(803, 276, '', 16, anchor='w')
        self.beside = [(item, *self.canvas.coords(item)) for item in (unit, self.width, self.mode)]
        for item in (self.width, self.mode):
            self.canvas.tag_bind(item, '<Button-1>', lambda _event: press_width())
        self.text(104, 318, 'S', 18, anchor='w')
        self.meter = [self.canvas.create_rectangle(x, 308, x + 11, 326, fill=FAINT, outline='')
                      for x in range(126, 126 + 15 * METER_BLOCKS, 15)]
        for x, words in ((130, '1'), (192, '3'), (254, '5'), (316, '7'), (378, '9'),
                         (449, '+20'), (511, '+40')):
            self.text(x, 341, words, 14)
        self.strength = self.text(660, 318, '', 17, anchor='e')
        self.levels = self.text(876, 341, '', 17, anchor='e')
        self.canvas.create_line(100, 356, 880, 356, fill=INK, width=2)
        self.bars = []
        self.labels = []
        self.marker = self.canvas.create_rectangle(0, 0, 0, 0, outline=INK, width=2)

    def draw_buttons(self, actions, press_mode, press_slow):
        """actions: what to call for each action button."""
        pitch = BUTTON + BUTTON_GAP
        presses = {**actions, FAST: press_slow,
                   **{name: lambda name=name: self.band_pressed(name) for name in BANDS},
                   **{name: lambda name=name: press_mode(name) for name in MODES}}
        buttons = {}
        for y, names in ((TOP_LINE, TOP), (LOW_LINE, LOW)):
            for place, name in enumerate(names):
                words = 'SCAN\nBLOCKS' if name == BLOCKS else name
                buttons[name] = self.button(round(70 + pitch * place), y, BUTTON, 54, words, 14,
                                            presses[name])
        self.band_buttons, self.action_buttons, self.mode_buttons = (
            {name: buttons[name] for name in names} for names in (BANDS, ACTIONS, MODES))
        self.slow_button = buttons[FAST]
        for name, (column, line, wide, high) in PAD.items():
            self.button(950 + 78 * column, 600 + 52 * line, 78 * wide - 10, 52 * high - 12, name,
                        14 if name == 'ENTER' else 18, lambda name=name: self.pad_pressed(name))

    def button(self, x, y, wide, high, name, size, pressed):
        """(its lit picture, its word), for light()."""
        shape = self.box(x, y, shaded(wide, high, '#4a545a', '#2c3337', 8, '#0e1011', 2))
        glow = self.box(x, y, shaded(wide, high, *GLOW, 8, '#0e1011', 2))
        self.canvas.itemconfigure(glow, state='hidden')
        word = self.text(x + wide / 2, y + high / 2, name, size, WHITE)
        self.canvas.itemconfigure(word, justify='center')
        for item in (shape, glow, word):
            self.canvas.tag_bind(item, '<Button-1>', lambda _event: pressed())
        return glow, word

    def light(self, button, lit):
        """A button, lit up or not."""
        glow, word = button
        self.canvas.itemconfigure(glow, state='normal' if lit else 'hidden')
        self.canvas.itemconfigure(word, fill=INK if lit else WHITE)

    def small_knob(self, x, name, turned, pressed=None):
        for tick in range(KNOB_TOP + 1):
            across, up = np.sin(np.radians(level_angle(tick))), np.cos(np.radians(level_angle(tick)))
            self.canvas.create_line(x + 51 * across, SMALL_KNOBS - 51 * up, x + 59 * across,
                                    SMALL_KNOBS - 59 * up, fill='#97a2a8', width=2)
        self.text(x, SMALL_KNOBS + 70, name, 15, WHITE)
        return knob.Knob(self.canvas, x, SMALL_KNOBS, 42, turned, pressed=pressed)

    def fine_turned(self, clicks):
        """The inner ring of TUNE turns by itself: a click is too small to see on the outer."""
        self.fine_angle = (self.fine_angle + 15 * clicks) % 360
        self.fine.show(self.fine_angle)
        self.turn_fine(clicks)

    # Showing, many times a second

    def show(self, new):
        old, self.reading = self.reading, new
        change = self.canvas.itemconfigure
        change(self.clock, text=time.strftime('%H:%M'))
        change(self.ignored, text=f'{new.ignored} IGNORED' if new.ignored else '')
        change(self.busy, fill=GREEN if new.busy else DARK)
        change(self.running, fill=GREEN if new.running else RED)
        message = new.fault or new.notice
        change(self.message, text='' if self.naming else message)
        change(self.band, text='' if self.naming or message or new.caller else new.name)
        change(self.caller, text='' if self.naming or message else new.caller)
        change(self.state, text='MUTED' if new.muted else 'SCANNING' if new.searching else
               'RECEIVING' if new.busy else '')
        if (old and old.hertz != new.hertz) or time.monotonic() - self.typed_at > TYPING_WAIT:
            self.typed = ''
        hertz = new.passing or new.hertz
        figures = self.typed or f'{hertz / 1e6:.5f}'
        size = BIG if len(figures) < LONGEST else LESS_BIG
        change(self.frequency, text=figures, font=(FONT, -size, 'bold'))
        # Up close to a shorter number, but out of the way of typing
        closer = FIGURE if hertz < 100e6 and not self.typed else 0
        for item, x, y in self.beside:
            self.canvas.coords(item, x - closer, y)
        change(self.strength, text=f'{max(0, new.strength):.0f} dB')
        change(self.mode, text=new.mode)
        narrow = {'AM': 'NR 8.33', 'dPMR': 'NR 6.25', 'NXDN 6': 'NR 6.25'}.get(new.mode, 'NR 12.5')
        change(self.width, text='WI 200' if new.radio else 'WI 25' if new.wide else narrow)
        change(self.levels, text=f'SQ {new.squelch} VOL {new.volume}')
        for name, lit in (('SCAN', new.scanning), (BLOCKS, new.in_block or self.blocks_open()),
                          ('HOLD', new.held)):
            self.light(self.action_buttons[name], lit)
        for name, button in self.mode_buttons.items():
            self.light(button, name == new.mode)
        self.light(self.slow_button, new.slow)
        change(self.slow_button[1], text='SLOW' if new.slow else FAST)
        for name in BANDS:
            self.light(self.band_buttons[name], name == new.band)
        lit = round(new.strength / METER_STEP)
        for place, block in enumerate(self.meter):
            change(block, fill=INK if place < lit else FAINT)
        self.volume.show(level_angle(new.volume))
        self.volume.light(not new.muted or time.monotonic() % BLINK < BLINK / 2)
        self.squelch.show(level_angle(new.squelch))
        if old is None or old.hertz != new.hertz:
            self.tune.show(new.hertz / new.strip_step * 15 % 360)
        self.show_list(new.last_heard)
        self.show_strip(new)
        if self.listing is not None:
            if self.title == OWN:
                if not new.saved:               # the last one was deleted
                    self.close_list()
                elif self.listing != new.saved:
                    self.open_own(self.first)
            elif self.blocks_open() and self.listing != new.blocks and not self.boxes:
                self.open_blocks(self.first)
            if self.boxes:
                change(self.new_mode, text=f'It will use {listening(new.mode, new.wide)}')
            change(self.warning, text=message)
            self.canvas.tag_raise('list')     # above the strip's new bars and numbers

    def list_place(self, lines):
        """How many newer lines are above the ones shown. New signals only
        move the lines on show if the newest is at the top."""
        if self.list_top is None:
            return 0
        place = next((place for place, line in enumerate(lines) if line.began <= self.list_top),
                     len(lines))
        return max(0, min(place, len(lines) - len(LIST_ROWS)))

    def wheel(self, event):
        """The mouse wheel, or two fingers on a touchpad, which moves in parts of a click."""
        up = event.delta & 0xffff            # a touchpad puts its sideways move above this
        self.wheeled += up if up < 0x8000 else up - 0x10000
        clicks = int(self.wheeled / NOTCH)
        self.wheeled -= clicks * NOTCH
        step = 1 if clicks > 0 else -1
        under = self.canvas.find_withtag('current')
        for _ in range(abs(clicks)):
            for one in (self.tune, self.fine, self.volume, self.squelch):
                if under == (one.disc,):
                    one.turned(step)
                    break
            else:
                self.list_wheel(event, -step)

    def list_wheel(self, event, step):
        """The wheel over Last Heard, or an open list: 1 is down, to older or higher lines."""
        if self.title in (OWN, BLOCKS) and 84 <= event.x <= 896 and 99 <= event.y <= 443:
            opened = self.open_own if self.title == OWN else self.open_blocks
            opened(self.first + step)
            return
        left, top, wide, high = LIST_BOX
        if not self.reading or not (left <= event.x <= left + wide and top <= event.y <= top + high):
            return
        lines = self.reading.last_heard
        place = max(0, min(self.list_place(lines) + step, len(lines) - len(LIST_ROWS)))
        self.list_top = lines[place].began if place else None
        self.show_list(lines)

    def show_list(self, lines):
        first, rows = self.list_place(lines), len(LIST_ROWS)
        self.canvas.itemconfigure(self.list_bar, state='normal' if len(lines) > rows else 'hidden')
        if len(lines) > rows:
            self.canvas.coords(self.list_bar, *scroll_bar(LIST_BAR, first, rows, len(lines)))
        lines = lines[first:first + rows]
        for place, row in enumerate(self.list):
            words, colour = ('',) * len(row), WHITE
            if place < len(lines):
                line = lines[place]
                words = (line.clock, line.band, f'{line.hertz / 1e6:.5f}',
                         'now' if line.live else line.length)
                colour = GREEN if line.live else WHITE
            for item, word in zip(row, words):
                self.canvas.itemconfigure(item, text=word, fill=colour)

    def show_strip(self, new):
        canvas = self.canvas
        if len(self.bars) != len(new.strip):
            canvas.delete(*self.bars)
            self.bars = [canvas.create_rectangle(0, 0, 0, 0, fill=INK, outline='')
                         for _bar in new.strip]
        for place, (bar, strength) in enumerate(zip(self.bars, new.strip)):
            x = self.bar_x(place)
            tall = 3 + min(max(strength, 0), TALLEST)
            half = min(8, self.slot() / 4) if new.channels else max(1.5, min(5, bar_gap(len(new.strip)) / 4))
            canvas.coords(bar, x - half, STRIP_FOOT - tall, x + half, STRIP_FOOT)
        drawn_for = new.channels if new.channels else (new.strip_start, len(new.strip))
        if drawn_for != self.labelled:
            self.labelled = drawn_for
            self.show_labels()
        shown = new.passing or new.hertz
        if new.channels:
            place = next((place for place, channel in enumerate(new.channels)
                          if channel.hertz == shown), -1)
        else:
            place = (shown - new.strip_start) / new.strip_step
        inside = 0 <= place < len(new.strip)
        canvas.itemconfigure(self.marker, state='normal' if inside else 'hidden')
        if inside:
            x = self.bar_x(place)
            half = min(12, self.slot() / 2) if new.channels else 7
            canvas.coords(self.marker, x - half, STRIP_TOP, x + half, STRIP_FOOT + 2)

    def show_labels(self):
        """Frequencies, or the names of the channels, cut to fit."""
        self.canvas.delete(*self.labels)
        if self.reading.channels:
            fits = int(self.slot() / LETTER) - 1
            self.labels = [self.text(self.bar_x(place), 428, channel.name[:fits], 14)
                           for place, channel in enumerate(self.reading.channels) if fits >= 3]
            return
        start, step = self.reading.strip_start, self.reading.strip_step
        end = round(start + step * (len(self.reading.strip) - 1))
        first = -(-start // LABEL_EVERY) * LABEL_EVERY
        self.labels = [self.text(self.bar_x((hertz - start) / step), 428, f'{hertz / 1e6:.1f}', 14)
                       for hertz in range(first, end + 1, LABEL_EVERY)]

    def slot(self):
        """How wide the room for each channel is."""
        return (STRIP_RIGHT - STRIP_LEFT) / len(self.reading.channels)

    def bar_x(self, place):
        if self.reading.channels:
            return STRIP_LEFT + self.slot() * (place + 0.5)
        return STRIP_LEFT + bar_gap(len(self.reading.strip)) * place

    def band_pressed(self, name):
        self.typed = ''
        was_open = self.title == OWN
        self.close_list()
        if name == OWN and was_open:
            return
        self.press_band(name)
        if name == OWN and self.reading and self.reading.saved:
            self.close_name()
            self.open_own()

    def pad_pressed(self, key):
        """A figure is added to the ones typed. BACK takes the last one off. ENTER
        sends them. Not while a list hides the display."""
        if self.listing is not None:
            return
        if key == 'ENTER':
            typed, self.typed = self.typed, ''
            if typed:
                self.enter(typed)
        elif key == BACK:
            self.typed = self.typed[:-1]
        elif len(self.typed) < LONGEST and not (key == '.' and '.' in self.typed):
            self.typed += key
        self.typed_at = time.monotonic()

    def key_pressed(self, event, button):
        """The keyboard's numbers, and Backspace. Not for a key that went to a box
        where a name or a block is typed, even one that closed it."""
        if event.widget is self.window:
            self.pad_pressed(button)

    def skip_down(self):
        self.push('SKIP', self.press_skip, LONG_PRESS)

    def save_down(self):
        self.push('SAVE', self.save, LONG_PRESS)

    def push(self, name, act, wait):
        """The button is lit until it is let go. act gets the Hz and True for a long press. The channel is noted
        now: the scan may move on before the press is over."""
        if self.reading:
            self.unlight()
            self.pushed = name
            self.light(self.action_buttons[name], True)
            self.down = self.canvas.after(wait, self.held_long), act, self.reading.hertz

    def unlight(self):
        """The light of SKIP or SAVE ends."""
        if self.flash:
            self.canvas.after_cancel(self.flash)
            self.flash = None
        if self.pushed:
            self.light(self.action_buttons[self.pushed], False)
            self.pushed = None

    def held_long(self):
        (_timer, act, hertz), self.down = self.down, None
        act(hertz, True)

    def let_go(self, _event):
        """The mouse button is let go, anywhere."""
        if self.pushed and not self.flash:
            self.flash = self.canvas.after(FLASH, self.unlight)
        if self.down:
            (timer, act, hertz), self.down = self.down, None
            self.canvas.after_cancel(timer)
            act(hertz, False)

    def save(self, hertz, _long):
        """A long press is the same as a short one. SAVE again, with the name
        box open, is the same as Enter."""
        self.close_list()
        if self.naming:
            self.name_typed()
        else:
            self.ask_name(hertz)

    def typing_box(self):
        box = tkinter.Entry(self.canvas, font=(FONT, -24, 'bold'), width=LONGEST_NAME + 1,
                            bg='#ffd08a', fg=INK, insertbackground=INK, relief='flat',
                            validate='key')
        box.configure(validatecommand=(box.register(lambda new: len(new) <= LONGEST_NAME), '%P'))
        return box

    def ask_name(self, hertz):
        """A box on the display, with the old name in it if there is one."""
        box = self.typing_box()
        box.insert(0, next((channel.name for channel in self.reading.saved
                            if channel.hertz == hertz), ''))
        box.selection_range(0, 'end')
        box.bind('<Return>', self.name_typed)
        box.bind('<KP_Enter>', self.name_typed)
        box.bind('<Escape>', self.close_name)
        items = (self.text(104, 152, f'Name for {hertz / 1e6:.5f}, then press Enter', 15,
                           anchor='w'),
                 self.canvas.create_window(104, 181, window=box, anchor='w'))
        self.naming = hertz, box, items
        box.focus_set()

    def name_typed(self, _event=None):
        hertz, box, _items = self.naming
        name = box.get()
        self.close_name()
        self.press_save(hertz, name)

    def close_name(self, _event=None):
        if self.naming:
            _hertz, box, items = self.naming
            self.naming = None
            self.canvas.delete(*items)
            box.destroy()

    def blocks_open(self):
        return self.title not in (None, OWN, ABOUT)

    def blocks_pressed(self):
        if self.blocks_open():
            self.close_list()
        elif self.reading:
            self.close_name()
            self.open_blocks()

    def name_pressed(self):
        """The licence notice, or away with it."""
        was_open = self.title == ABOUT
        self.close_list()
        if not was_open:
            self.close_name()
            self.open_panel(ABOUT, ())
            for place, words in enumerate(NOTICE):
                self.panel_text(110, 164 + 28 * place, words, 19)

    def close_list(self, _event=None):
        self.listing = self.title = None
        self.canvas.delete('list')
        for box in self.boxes:
            box.destroy()
        self.boxes = []

    def open_panel(self, title, listing):
        """Hides the display, for a list, a new block or the notice."""
        self.close_list()
        self.title, self.listing = title, listing
        self.canvas.create_rectangle(84, 99, 896, 443, fill='#0b0f12', outline=ORANGE, width=2,
                                     tags='list')
        self.panel_text(110, 124, title, 16, ORANGE)
        self.warning = self.panel_text(110, 422, '', 17, ORANGE)
        self.panel_box(794, 124, 884, self.close_list, ORANGE)
        self.panel_text(808, 124, 'CLOSE', 16, pressed=self.close_list)

    def panel_text(self, x, y, words, size, colour=WHITE, pressed=None):
        item = self.text(x, y, words, size, colour, anchor='w')
        self.canvas.itemconfigure(item, tags='list')
        if pressed:
            self.canvas.tag_bind(item, '<Button-1>', lambda _event: pressed())
        return item

    def panel_box(self, left, y, right, pressed, edge=''):
        back = self.canvas.create_rectangle(left, y - 12, right, y + 12, fill='#2c3337', outline=edge,
                                            tags='list')
        self.canvas.tag_bind(back, '<Button-1>', lambda _event: pressed())

    def open_own(self, first=0, sure=None):
        """The saved channels, from this line down. sure: the Hz of the one
        whose X was clicked. A second click deletes it."""
        self.open_scrolling(OWN, self.reading.saved, first)
        self.panel_text(BLOCK_COLUMNS[3], 124, 'Mode', 16, ORANGE)
        for y, channel in zip(BLOCK_ROWS, self.listing[self.first:]):
            self.own_line(y, channel, channel.hertz == sure)

    def open_scrolling(self, title, lines, first):
        """A list with a scroll bar if it does not all fit, from this line down."""
        rows = len(BLOCK_ROWS)
        self.first = max(0, min(first, len(lines) - rows))
        self.open_panel(title, lines)
        if len(lines) > rows:
            self.canvas.create_rectangle(*scroll_bar(PANEL_BAR, self.first, rows, len(lines)),
                                         fill=ORANGE, outline='', tags='list')
            self.panel_text(240, 385, 'Turn the mouse wheel for more', 17)

    def own_line(self, y, channel, sure):
        def chosen():
            self.close_list()
            self.go_to(channel.hertz)
        self.panel_box(98, y, 796, chosen)
        for x, words in ((BLOCK_COLUMNS[0], channel.name), (BLOCK_COLUMNS[2], f'{channel.hertz / 1e6:.5f}'),
                         (BLOCK_COLUMNS[3], listening(channel.mode, channel.wide))):
            self.panel_text(x, y, words, 17, pressed=chosen)
        self.delete_mark(y, sure, lambda: self.open_own(self.first, channel.hertz),
                         lambda: self.press_delete(channel.hertz))

    def delete_mark(self, y, sure, ask, delete):
        """The X at the end of a line, or SURE? once it was clicked."""
        if sure:
            item = self.panel_text(824, y, 'SURE?', 17, RED, delete)
            # The second half of a double click on the X must not delete
            self.canvas.tag_bind(item, '<Double-Button-1>', lambda _event: None)
        else:
            self.panel_text(850, y, 'X', 19, RED, ask)

    def open_blocks(self, first=0, sure=None):
        """The scan blocks, from this line down. sure: the one whose X was clicked."""
        self.open_scrolling(BLOCKS, self.reading.blocks, first)
        for x, words in zip(BLOCK_COLUMNS[1:], ('From', 'To', 'Mode')):
            self.panel_text(x, 124, words, 16, ORANGE)
        for y, block in zip(BLOCK_ROWS, self.listing[self.first:]):
            self.block_line(y, block, block == sure)
        self.panel_text(110, 385, '+ NEW', 19, GREEN, self.new_block)

    def block_line(self, y, block, sure):
        def chosen():
            self.close_list()
            self.press_block(block)
        name, low, high, mode, wide = block
        self.panel_box(98, y, 796, chosen)
        for x, words in zip(BLOCK_COLUMNS, (name[:LONGEST_NAME + 4], f'{low / 1e6:.5f}',
                                            f'{high / 1e6:.5f}', listening(mode, wide))):
            self.panel_text(x, y, words, 17, pressed=chosen)
        self.delete_mark(y, sure, lambda: self.open_blocks(self.first, block),
                         lambda: self.delete_block(block))

    def new_block(self):
        self.open_panel('NEW SCAN BLOCK', self.reading.blocks)
        for y, words in ((180, 'Name'), (230, 'From MHz'), (280, 'To MHz')):
            self.panel_text(110, y, words, 19)
            box = self.typing_box()
            self.canvas.create_window(260, y, window=box, anchor='w', tags='list')
            for key in ('<Return>', '<KP_Enter>'):
                box.bind(key, self.block_typed)
            box.bind('<Escape>', self.close_list)
            self.boxes.append(box)
        self.panel_text(110, 340, 'Press Enter after each one', 17)
        self.new_mode = self.panel_text(110, 375, '', 17)      # show() fills it in
        self.boxes[0].focus_set()

    def block_typed(self, event):
        """Enter: on to the next box. After the last one it is sent."""
        place = self.boxes.index(event.widget) + 1
        if place < len(self.boxes):
            self.boxes[place].focus_set()
        elif self.add_block(*(box.get() for box in self.boxes)):
            self.close_list()

    def clicked(self, event):
        """A click on the strip tunes to that bar, and one on a line of Last
        Heard goes back to it."""
        if self.reading and 70 <= event.x <= 910:
            lines = self.reading.last_heard
            for y, line in zip(LIST_ROWS, lines[self.list_place(lines):]):
                if abs(event.y - y) < 12:
                    self.go_to(line.hertz)
                    return
        strip = self.reading.strip if self.reading else ()
        if self.listing is not None or not strip or not STRIP_TOP <= event.y <= STRIP_FOOT + 20:
            return
        if self.reading.channels:
            place = int((event.x - STRIP_LEFT) // self.slot())
            if 0 <= place < len(self.reading.channels):
                self.go_to(self.reading.channels[place].hertz)
            return
        bar = round((event.x - STRIP_LEFT) / (STRIP_RIGHT - STRIP_LEFT) * (len(strip) - 1))
        if 0 <= bar < len(strip):
            self.go_to(round(self.reading.strip_start
                             + self.reading.strip_step * picked(strip, bar)))


def scroll_bar(room, first, rows, lines):
    """Where the moving part is: rows of the lines are shown, with first above them."""
    left, top, right, foot = room
    tall = max(SHORTEST_BAR, (foot - top) * rows / lines)
    top += (foot - top - tall) * first / (lines - rows)
    return left, top, right, top + tall


def listening(mode, wide):
    """The mode of a block or saved channel, and WI if it is wide. '' if it has none."""
    return f'{mode} WI' if mode and wide else mode


def level_angle(level):
    """Where a small knob points, for 0 to KNOB_TOP."""
    return -135 + 270 * level / KNOB_TOP
