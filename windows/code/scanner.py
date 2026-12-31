# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The scanner's coordinator: joins the dongle, the sums, the squelch, the
speaker, the scanning rules, the Last Heard list, the heard list file, the voice
test, the saved channels and scan blocks, the DMR, Fusion, dPMR, D-STAR and NXDN decoder, and the radio screen.

Starts on the last frequency used, or on the one given. Tuned from the
screen after that. When the window is closed it says how well the dongle and
the PC kept up. A second number fixes the dongle's gain, in dB. Without it the
gain is automatic.

    python3 scanner.py
    python3 scanner.py 145.500
    python3 scanner.py 145.500 30
"""

import queue
import signal
import sys
import threading
import time
import tkinter

import numpy as np

import bands
import dmr
import dongle
import frame
import heard_file
import last_heard
import rds
import scan_rules
import screen
import signals
import sound_maths
import speaker
import store
import voice

OFFSET = 200000       # Hz: the dongle is put this far from the signal (away from its centre spike)
TOO_CLOSE = 20000     # Hz: nearer the dongle's own frequency than this, or than one channel,
                      # the spike is heard
TOO_FAR = 900000      # Hz: further than this is too near the edge of the view
SETTLE = 2            # chunks ignored after the dongle moves: they may be from before
REACH = 1000000       # Hz: shown and scanned each side of the dongle's own frequency
REFRESH = 60          # ms between screen updates
FIRST_HERTZ = 145500000    # the first time it is used
FIRST_VOLUME = 7      # 0 to 10, also only the first time
FIRST_SQUELCH = 3     # 0 to 10
SLOW_LISTEN = 0.5     # seconds longer at each look, on SLOW
MOVE_TIME = 0.2       # seconds, about: the dongle moves and the first look comes
LOWEST = 26500000     # Hz: the dongle is deaf below 25.85 MHz and will not tune above 1768.1
HIGHEST = 1766000000  # (measured). A little room is left at each end
QUEUE_CHUNKS = 75     # chunks waiting for the sums, at most (about 4 s)
QUIET_LIMIT = 3.0     # seconds with nothing from the dongle = it has stopped
STOP_WAIT = 3.0       # seconds to wait for a thread to finish
LOOK_AGAIN = 1.0      # seconds between tries to get the dongle going again

LINES_KEPT = 50       # in Last Heard
NOTICE_TIME = 5.0     # seconds a message stays on the display

NO_SOUND = 'The sound has stopped'
# faults that may clear: it is plugged in, another program lets go of it, or the PC wakes up
MAY_CLEAR = dongle.NO_DONGLE, dongle.BUSY, dongle.BAD_SETTINGS, dongle.STOPPED, NO_SOUND
FINE_STEP = 100      # Hz for each click of the inner ring
OUT_OF_REACH = 'Use 26.5 to 1766 MHz'
DPMR = 'dPMR'         # its button is a mode and a band in one
CB = 'CB'             # its button always goes to FM
NO_BAND = 'Press a band button first'
OWN = screen.OWN
NONE_SAVED = 'No saved channels yet'
NOT_KEPT = 'Could not write the settings file'
DAMAGED = 'Settings file damaged, starting new'
LIST_NOT_KEPT = 'Could not write the heard list'
LIST_DAMAGED = 'Heard list damaged, starting new'
TOO_SMALL = 'From and To are too close'
NO_DECODER = '{} needs the DSD-FME folder'
DECODER_STOPPED = 'The decoder has stopped'
# modes that need the decoder
DIGITAL = {'DMR': sound_maths.DMR, 'FUSION': sound_maths.FUSION, DPMR: sound_maths.DPMR,
           'D-STAR': sound_maths.DSTAR, 'NXDN 6': sound_maths.NXDN_6, 'NXDN 12': sound_maths.NXDN_12}
ALWAYS_OPEN = 'Turn SQUELCH up to scan'
MOVED_ON = 'Moved on: {}'
HOW_TO = ('Give one frequency in MHz, from 26.5 to 1766. Example: 145.500\n'
          'Or give none, for the last one used.\n'
          'A fixed gain in dB, from 0 to 50, can follow it. Example: 145.500 30')


def typed_hertz(text):
    """MHz as typed -> Hz. ValueError if it is not a frequency we can use."""
    hertz = float(text) * 1e6
    if not LOWEST <= hertz <= HIGHEST:
        raise ValueError(text)
    return round(hertz)


def typed_gain(text):
    """dB as typed. ValueError if it is not a gain we can use."""
    gain = float(text)
    if not 0 <= gain <= 50:
        raise ValueError(text)
    return gain


def band_name(hertz):
    """'' if it is in no band."""
    band = bands.band_at(hertz)
    return band.name if band else ''


def channel_name(hertz):
    """Such as PMR 5 or dPMR 5. Just the band if the channel has no number."""
    band = bands.band_at(hertz)
    if band and hertz in band.channels:
        return f'{band.name} {band.channels.index(hertz) + 1}'
    return band_name(hertz)


def caller_line(caller):
    """Who is talking, for the display: a DMR Caller or a callsign. '' for None."""
    if caller is None:
        return ''
    if isinstance(caller, str):
        return caller
    colour = f'  CC {caller.colour}' if caller.colour >= 0 else ''
    return f'ID {caller.number}  TG {caller.group}  SLOT {caller.slot}{colour}'


def best_centre(hertz, centre=None, going_up=True):
    """Where to put the dongle to hear hertz. It moves from centre only when
    it must, and then leaves the most room in the direction we are going.
    Numbered channels are all kept in view, clear of the middle."""
    band = bands.band_at(hertz)
    if band and band.channels:
        return band.low - OFFSET
    too_close = max(TOO_CLOSE, bands.step_at(hertz))
    if centre is not None and too_close <= abs(hertz - centre) <= TOO_FAR:
        return centre
    return hertz - OFFSET if going_up else hertz + OFFSET


class Counts:
    """How well the dongle and the PC kept up."""

    def __init__(self):
        self.first = self.latest = None   # when chunks arrived
        self.samples = 0       # since the first chunk
        self.dropped = 0       # chunks the sums had no time for
        self.sums_time = 0.0   # seconds spent on the sums
        self.sums_samples = 0

    def arrived(self, chunk, now):
        if self.first is None:
            self.first = now
        else:
            self.samples += len(chunk) // 2
        self.latest = now

    def report(self):
        if not self.samples or not self.sums_samples:
            return 'Too short to measure.'
        seconds = self.latest - self.first
        speed = self.samples / seconds / dongle.RATE
        busy = self.sums_time / (self.sums_samples / dongle.RATE)
        return (f'Ran for {seconds:.0f} seconds.\n'
                f'Dongle speed: {speed:.2%} of what we asked for.\n'
                f'Chunks dropped by the PC: {self.dropped}.\n'
                f'The sums used {busy:.0%} of the time there is.')


class Scanner:
    """One thread reads the dongle, another does the sums and plays the
    sound. The screen's thread calls the rest."""

    def __init__(self, memory):
        """memory: a store.Store."""
        self.memory = memory
        self.own = False     # MEMORY is on: the strip and SCAN are the saved channels
        self.in_block = False    # the latest scan is of a scan block
        self.bars_seen = {}  # channel with its own bar -> its strength, from the latest look at it
        self.dongle = None
        self.chunks = queue.Queue(maxsize=QUEUE_CHUNKS)
        self.stopping = threading.Event()
        self.fault = ''      # why it stopped by itself, '' if it did not
        self.gain = None     # fixed, in dB, or None for automatic
        self.looked_at = 0.0    # when it last tried to get the dongle going again
        self.counts = Counts()
        self.threads = []
        self.hertz = self.remembered('hertz', LOWEST, HIGHEST, FIRST_HERTZ)
        self.tuned = None    # (hertz, the dongle's own frequency), None while it moves.
                             # hertz is None while searching: no sound
        self.scan = scan_rules.Scan(REACH)
        self.voice_at = 0.0      # when a voice was last heard
        self.no_voice = False    # what is heard now is not one
        self.last_heard = last_heard.LastHeard(LINES_KEPT, scan_rules.WAIT)
        self.noted = 0.0, 0.0    # when the last signal in the heard list file began and ended
        self.settling = 0    # chunks still to ignore
        self.volume = self.remembered('volume', 0, screen.KNOB_TOP, FIRST_VOLUME)
        self.squelch = self.remembered('squelch', 0, screen.KNOB_TOP, FIRST_SQUELCH)
        self.slow = False    # a slow scan
        self.moved_at = 0.0  # when the search last moved the dongle
        self.muted = False
        self.wide = False    # not narrow
        self.picked = 'FM'      # one of screen.MODES: stays until another is pressed
        self.air_mode = 'AM'    # the same for AM bands, but AM again at each visit
        self.chosen = None      # the user's own mode and width, while a saved channel has put its own on
        self.callers = dmr.Callers()     # on this channel
        self.station = 0, ''     # hertz, and the name the FM radio station there sends
        self.notice = ''     # a short message for the display
        self.notice_at = 0.0
        self.heard = None    # the latest (View, dongle's own frequency, strength, open)
        self.seen = None     # for the check that the dongle still sends
        self.since = 0.0
        if memory.damaged:
            self.tell(DAMAGED)

    def remembered(self, name, low, high, otherwise):
        value = self.memory.settings.get(name, otherwise)
        return value if low <= value <= high else otherwise

    def remember(self):
        """For the next time. OSError if it cannot."""
        self.memory.settings = {'hertz': self.hertz, 'volume': self.volume,
                                'squelch': self.squelch}
        self.memory.save()

    def start(self, hertz, gain=None):
        self.hertz = hertz = bands.on_channel(hertz)
        self.gain = gain
        if band_name(hertz) == DPMR:
            self.picked = DPMR
        self.begin()

    def begin(self):
        """Opens the dongle and starts the threads."""
        radio = dongle.Dongle()
        radio.open(self.gain)
        self.dongle = radio
        self.move(self.hertz, best_centre(self.hertz))
        self.since = time.monotonic()
        self.threads = [threading.Thread(target=work, daemon=True)
                        for work in (self.read_dongle, self.play)]
        for thread in self.threads:
            thread.start()

    def move(self, hertz, centre):
        """The dongle itself to a new frequency."""
        self.tuned = None
        self.dongle.tune(centre)
        self.settling = SETTLE
        self.tuned = hertz, centre

    def try_move(self, hertz, centre):
        try:
            self.move(hertz, centre)
        except dongle.DongleError as problem:
            self.stopped(str(problem))

    def tune(self, hertz, fine=False):
        """The user picks a frequency. That ends a scan, and MEMORY if it is
        not a saved channel. fine: it may be between two channels."""
        if self.stopping.is_set() or not LOWEST <= hertz <= HIGHEST:
            return
        if not fine and hertz not in self.memory.channels:
            hertz = bands.on_channel(hertz)
        self.notice = ''
        if self.own and hertz not in self.memory.channels:
            if fine:
                self.chosen = None      # it is still the same signal, so its mode stays
            self.leave_own()
        self.scan.stop()
        self.go(hertz)

    def go(self, hertz):
        """The dongle moves only when it must."""
        going_up = hertz >= self.hertz
        self.show_at(hertz)
        _hertz, centre = self.tuned
        best = best_centre(hertz, centre, going_up)
        if best == centre:
            self.tuned = hertz, centre
        else:
            self.try_move(hertz, best)

    def show_at(self, hertz):
        """The frequency on the display. Aircraft use AM, so an AM band starts on it."""
        if bands.band_at(hertz) is not bands.band_at(self.hertz):
            self.air_mode = 'AM'
        self.hertz = hertz
        if self.own:
            self.choice_back()
            if hertz in self.memory.modes:
                self.chosen = self.picked, self.wide
                self.listen_as(*self.memory.modes[hertz], hertz, hertz)

    def leave_own(self):
        """MEMORY goes off."""
        self.own = False
        self.choice_back()

    def choice_back(self):
        """The mode and width from before a saved channel put its own on."""
        if self.chosen:
            self.picked, self.wide = self.chosen
            self.air_mode = 'AM'
            self.chosen = None

    def mode_at(self, hertz):
        if bands.radio_at(hertz):
            return 'FM'
        return self.air_mode if bands.am_at(hertz) else self.picked

    def sound_width(self, hertz):
        """The kind of sound to make here."""
        if bands.radio_at(hertz):
            return sound_maths.RADIO
        mode = self.mode_at(hertz)
        if mode in DIGITAL:
            return DIGITAL[mode]
        if mode == 'AM':
            return sound_maths.AM_WIDE if self.wide else sound_maths.AM_NARROW
        return sound_maths.WIDE if self.wide else sound_maths.NARROW

    def turn_tune(self, clicks):
        self.tune(bands.next_channel(self.hertz, clicks))

    def turn_fine(self, clicks):
        self.tune(self.hertz + clicks * FINE_STEP, fine=True)

    def press_band(self, name):
        if self.stopping.is_set():
            return
        if name == OWN:
            self.press_own()
            return
        self.leave_own()
        band = next(band for band in bands.BANDS if band.name == name)
        if band.channels:
            self.wide = False
            if name == CB or self.picked == DPMR:      # PMR is not dPMR
                self.picked = 'FM'
        self.air_mode = 'AM'
        self.tune(band.start)

    def press_own(self):
        """Stays where it is if that is a saved channel, or else goes to the
        first one."""
        channels = self.memory.channels
        if not channels:
            self.tell(NONE_SAVED)
            return
        self.own = True
        self.tune(self.hertz if self.hertz in channels else min(channels))

    def press_save(self, hertz, name):
        """A new channel, or a new name for a saved one. It keeps the mode in use."""
        new = hertz not in self.memory.channels
        name = name.strip() or f'{hertz / 1e6:.5f}'
        self.memory.channels[hertz] = name
        if new or hertz == self.hertz:      # a scan may have moved on while the name was typed
            self.memory.modes[hertz] = self.mode_kept(hertz)
        self.keep(f'Saved {name}')
        if new and self.own and self.scan.on:
            self.start_scan()

    def press_delete(self, hertz):
        if hertz not in self.memory.channels:
            return
        self.memory.modes.pop(hertz, None)
        self.keep(f'Deleted {self.memory.channels.pop(hertz)}')
        if not self.own:
            return
        if not self.memory.channels:
            self.leave_own()
            if self.scan.on:
                self.press_scan()
        elif self.scan.on:
            self.start_scan()

    def keep(self, notice):
        """The saved channels and blocks are written at once, not when it is closed."""
        try:
            self.memory.save()
        except OSError:
            notice = NOT_KEPT
        self.tell(notice)

    def name_of(self, hertz, station=''):
        """The saved name, or the one the station sends, or the numbered channel
        or band. '' if none."""
        return self.memory.channels.get(hertz) or station or channel_name(hertz)

    def enter(self, text):
        """MHz from the number pad."""
        try:
            self.tune(typed_hertz(text))
        except ValueError:
            self.tell(OUT_OF_REACH)

    def tell(self, notice):
        self.notice, self.notice_at = notice, time.monotonic()

    def press_scan(self):
        if self.stopping.is_set():
            return
        if self.scan.on:
            searching = self.scan.channel is None
            self.scan.stop()
            if searching:
                self.go(self.hertz)
        elif not self.own and bands.band_at(self.hertz) is None:
            self.tell(NO_BAND)
        elif not self.squelch:
            self.tell(ALWAYS_OPEN)
        else:
            self.start_scan()

    def start_scan(self):
        self.in_block = False
        if self.own:
            self.scan.start_list(self.memory.channels, bands.STEP)
        else:
            band = bands.band_at(self.hertz)
            self.scan.start(band.low, band.high, band.step, band.radio)
        self.search()

    def press_block(self, block):
        """Scan it, in its own mode. block: a store.Block."""
        if self.stopping.is_set():
            return
        if not self.squelch:
            self.tell(ALWAYS_OPEN)
            return
        low, high = block.low, block.high
        low, high = bands.on_channel(low), bands.on_channel(high)
        self.leave_own()
        self.in_block = True
        if not low <= self.hertz <= high:
            self.show_at(low)        # so HOLD stays inside the block
        self.listen_as(block.mode, block.wide, low, high)
        self.scan.start(low, high, min(bands.step_at(low), bands.step_at(high)),
                        bands.radio_at(low) and bands.radio_at(high))
        self.search()

    def mode_kept(self, hertz):
        """(mode, wide or not) to save with a channel or a block."""
        mode = self.mode_at(hertz)
        return mode, self.wide and mode not in DIGITAL

    def listen_as(self, mode, wide, low, high):
        """A saved mode and width, for low to high Hz. An older block has none."""
        if mode not in screen.MODES:
            return
        if mode in DIGITAL and not dmr.installed():
            self.tell(NO_DECODER.format(mode))
            return
        self.wide = wide
        if bands.am_at(low):
            self.air_mode = mode
        if not (bands.am_at(low) and bands.am_at(high)):
            self.picked = mode

    def add_block(self, name, start, end):
        """A new scan block, as typed, and scan it. It keeps the mode in use now, but one
        in an AM band added from elsewhere is AM. False if it cannot be used."""
        try:
            low, high = sorted((typed_hertz(start), typed_hertz(end)))
        except ValueError:
            self.tell(OUT_OF_REACH)
            return False
        if high - low < bands.STEP:
            self.tell(TOO_SMALL)
            return False
        name = name.strip() or f'{low / 1e6:.5f} to {high / 1e6:.5f}'
        mode, wide = self.mode_kept(self.hertz)
        if bands.am_at(low) and not bands.am_at(self.hertz):
            mode = 'AM'
        block = store.Block(name, low, high, mode, wide)
        self.memory.blocks.append(block)
        self.keep(f'Saved {name}')
        self.press_block(block)
        return True

    def delete_block(self, block):
        """A scan of it carries on."""
        if block in self.memory.blocks:
            self.memory.blocks.remove(block)
            self.keep(f'Deleted {block.name}')

    def press_hold(self):
        if self.stopping.is_set() or not self.scan.on:
            return
        self.scan.held = not self.scan.held
        if self.scan.held and self.scan.channel is None:
            self.scan.stay(time.monotonic(), self.hertz)
            self.go(self.hertz)

    def press_skip(self, hertz, for_good):
        if self.stopping.is_set() or not self.scan.on:
            return
        self.scan.skip(time.monotonic(), hertz, for_good)
        if for_good:
            self.tell(f'Ignoring {hertz / 1e6:.5f}')
        self.search()

    def search(self):
        """The dongle to where the scan wants to look."""
        centre = self.scan.centre
        if self.tuned[1] == centre:
            self.tuned = None, centre
        else:
            self.moved_at = time.monotonic()
            self.try_move(None, centre)

    def strength(self, view, centre, hertz):
        """Of the channel at hertz, in a view with the dongle on centre."""
        return view.strength(hertz - centre, bands.step_at(hertz))

    def listen(self):
        """Seconds longer at each look."""
        return SLOW_LISTEN if self.slow else 0.0

    def passing(self):
        """While searching, a channel for the display to show. It runs through
        the ones being checked, which are really checked all together. 0 at
        other times."""
        if self.stopping.is_set() or not self.scan.on or self.scan.channel is not None:
            return 0
        channels = self.scan.checking
        if not channels:
            return 0
        looks = (time.monotonic() - self.moved_at) / (MOVE_TIME + self.listen())
        return channels[int(looks % 1 * len(channels))]

    def step_scan(self):
        """One step of the scan, if it is on."""
        if self.stopping.is_set() or not self.scan.on or self.heard is None:
            return
        view, centre, _strength, is_open = self.heard
        now = time.monotonic()
        if self.scan.channel is not None:
            if self.scan.finished(now, is_open):
                self.scan.carry_on(self.scan.channel)
                self.search()
                return
            why = is_open and self.scan.enough(now, self.voice_at, self.no_voice)
            if why:
                self.tell(MOVED_ON.format(why))
                self.scan.rest(now, self.scan.channel)
                self.search()
        elif centre == self.scan.centre:
            if self.scan.look(now, [self.strength(view, centre, channel)
                                    for channel in self.scan.in_view],
                              signals.opening_strength(self.squelch),
                              self.listen()):
                self.go(self.scan.channel)
            else:
                self.search()

    def turn_volume(self, clicks):
        self.volume = min(max(self.volume + clicks, 0), screen.KNOB_TOP)

    def turn_squelch(self, clicks):
        self.squelch = min(max(self.squelch + clicks, 0), screen.KNOB_TOP)

    def press_slow(self):
        self.slow = not self.slow

    def press_mute(self):
        self.muted = not self.muted

    def press_width(self):
        """FM radio and the digital modes have only one."""
        self.chosen = None
        if not bands.radio_at(self.hertz) and self.mode_at(self.hertz) not in DIGITAL:
            self.wide = not self.wide

    def press_mode(self, mode):
        """One of screen.MODES. FM radio is only FM. dPMR has channels of its own."""
        if self.stopping.is_set() or bands.radio_at(self.hertz) and mode != DPMR:
            return
        self.chosen = None      # the user's own from now on
        if mode in DIGITAL and not dmr.installed():
            self.tell(NO_DECODER.format(mode))
        elif mode == DPMR:
            self.picked = DPMR
            if band_name(self.hertz) != DPMR:
                self.tune(bands.DPMR[0])
        elif bands.am_at(self.hertz):
            self.air_mode = mode
        else:
            self.picked = mode

    def check(self):
        """Has the dongle gone quiet? Or if it had stopped or was missing, is it back?"""
        now = time.monotonic()
        if self.fault in MAY_CLEAR:
            if now - self.looked_at > LOOK_AGAIN:
                self.look_again()
                self.looked_at = time.monotonic()
        elif self.counts.latest != self.seen:
            self.seen, self.since = self.counts.latest, now
        elif now - self.since > QUIET_LIMIT:
            self.stopped(dongle.STOPPED)

    def look_again(self):
        """The dongle is missing, busy or has stopped. Let go of it and try once
        more. A scan carries on."""
        if self.dongle is not None:
            self.dongle.cancel()
            if any(thread.is_alive() for thread in self.threads):
                return      # not finished yet, or the library is stuck
            self.dongle.close()
            self.dongle = None
        self.chunks = queue.Queue(maxsize=QUEUE_CHUNKS)     # nothing old is played
        self.counts, self.seen, self.heard = Counts(), None, None
        self.fault = ''
        self.stopping.clear()
        try:
            self.begin()
        except dongle.DongleError as problem:
            self.stopped(str(problem))
        else:
            if self.scan.on and self.scan.channel is None:
                self.search()

    def note_heard(self):
        """Signals that have ended go in the heard list file. One that comes back
        soon is still the same one."""
        for line in reversed(self.last_heard.lines):
            began, ended = self.noted
            if line.live or line.ended <= ended:
                continue
            self.noted = line.began, line.ended
            first, last = (time.strftime('%Y-%m-%d %H:%M', time.localtime(
                time.time() - time.monotonic() + moment)) for moment in self.noted)
            try:
                if not heard_file.note(heard_file.list_file(), line.hertz, channel_name(line.hertz),
                                       self.memory.channels.get(line.hertz) or line.name, line.mode, line.sound,
                                       first, last, again=line.began == began):
                    self.tell(LIST_DAMAGED)
            except OSError:
                self.tell(LIST_NOT_KEPT)

    def saved(self):
        return tuple(screen.Channel(hertz, name, *self.memory.modes.get(hertz, ()))
                     for hertz, name in sorted(self.memory.channels.items()))

    def with_bars(self):
        """The channels that get a bar each. None: the live strip is shown."""
        if self.own:
            return self.saved()
        band = bands.band_at(self.hertz)
        return tuple(screen.Channel(hertz, str(number))
                     for number, hertz in enumerate(band.channels if band else (), 1))

    def channel_strip(self, channels):
        """A strength for each of these. While searching, those out of
        view keep the one from the last look. At other times they show none."""
        if self.scan.channel is not None or not self.scan.on:
            self.bars_seen = {}
        if self.heard is not None and not self.stopping.is_set():
            view, centre, _strength, _is_open = self.heard
            for channel in channels:
                if abs(channel.hertz - centre) <= REACH:
                    self.bars_seen[channel.hertz] = float(self.strength(view, centre, channel.hertz))
        return tuple(self.bars_seen.get(channel.hertz, 0.0) for channel in channels)

    def reading(self):
        """What the screen should show now."""
        step = bands.step_at(self.hertz)
        mode = self.mode_at(self.hertz)
        passing = self.passing()
        new = screen.Reading(self.hertz, self.volume, self.squelch, self.muted,
                             wide=self.wide and mode not in DIGITAL, mode=mode,
                             radio=bands.radio_at(self.hertz), strip_step=float(step),
                             fault=self.fault, slow=self.slow,
                             scanning=self.scan.on, held=self.scan.held,
                             searching=self.scan.on and self.scan.channel is None,
                             ignored=len(self.scan.ignored),
                             in_block=self.scan.on and self.in_block,
                             blocks=tuple(self.memory.blocks),
                             band=OWN if self.own else band_name(self.hertz),
                             passing=passing, name=self.name_of(passing or self.hertz),
                             channels=self.with_bars(), saved=self.saved(),
                             last_heard=tuple(
                                 screen.Heard(line.clock, self.name_of(line.hertz, line.name), line.hertz,
                                              line.length, line.live, line.began)
                                 for line in self.last_heard.lines))
        if mode in ('DMR', *dmr.CALLSIGNS) and not new.searching:
            new.caller = caller_line(self.callers.newest(time.monotonic()))
        hertz, station = self.station
        if hertz == self.hertz and not passing:
            new.name = self.name_of(hertz, station)
        if time.monotonic() - self.notice_at < NOTICE_TIME:
            new.notice = self.notice
        if self.heard is not None and not self.stopping.is_set():
            view, centre, new.strength, new.busy = self.heard
            new.running = True
            new.strip = view.strip(step, REACH // step)
            new.strip_start = centre - REACH
        if new.channels:
            new.strip = self.channel_strip(new.channels)
        return new

    def take(self, chunk):
        """One chunk from the dongle. The stop is asked for here too: the
        library ignores a cancel given before its stream has begun."""
        if self.stopping.is_set():
            self.dongle.cancel()
            return
        self.counts.arrived(chunk, time.monotonic())
        tuned = self.tuned
        if tuned is not None and self.settling:
            self.settling -= 1
            tuned = None
        try:
            self.chunks.put_nowait((chunk, tuned))
        except queue.Full:
            self.counts.dropped += 1

    def read_dongle(self):
        """The dongle's thread."""
        try:
            self.dongle.stream(self.take)
        except dongle.DongleError as problem:
            self.stopped(str(problem))
        else:
            self.stopped(dongle.STOPPED)   # pulled out: the stream just ends

    def play(self):
        """The sound's thread: sums, then the speaker."""
        out = decoder = None
        try:
            out = speaker.Speaker(sound_maths.AUDIO_RATE)
            out.start()
            playing = width = receiver = squelch = station = judge = None
            while not self.stopping.is_set():
                try:
                    chunk, tuned = self.chunks.get(timeout=0.2)
                except queue.Empty:
                    continue
                if tuned is None or tuned[0] is None:    # moving or searching
                    if tuned is not None:
                        self.heard = signals.View(chunk, dongle.RATE), tuned[1], 0.0, False
                    playing = None
                    self.last_heard.quiet()
                    # silence keeps the speaker fed
                    out.send(bytes(len(chunk) // 2 * sound_maths.AUDIO_RATE // dongle.RATE * 2))
                    continue
                began = time.perf_counter()
                wanted = self.sound_width(tuned[0])
                near = bands.step_at(tuned[0]) / 2
                if (playing and tuned != playing and (tuned[1], wanted) == (playing[1], width)
                        and abs(tuned[0] - playing[0]) < near):     # fine tuning
                    playing = tuned
                    hertz, centre = tuned
                    receiver.tune(hertz - centre)
                elif (tuned, wanted) != (playing, width):
                    if tuned != playing:
                        squelch = signals.Squelch()
                    playing, width = tuned, wanted
                    hertz, centre = tuned
                    receiver = sound_maths.Receiver(hertz - centre, width)
                    decoder = self.right_decoder(decoder, width)
                    judge = (None if width.digital or width is sound_maths.RADIO
                             else voice.Judge(sound_maths.AUDIO_RATE))
                    digital = sound_maths.DigitalVoice(width.digital) if width.digital else None
                    station = rds.Station() if width is sound_maths.RADIO else None
                    self.callers = (dmr.Callsigns(decoder.mode)
                                    if decoder and decoder.mode in dmr.CALLSIGNS
                                    else dmr.Callers())
                sound = receiver.process(chunk)
                if station:
                    station.hear(receiver.whole)
                self.station = hertz, station.name if station else ''
                view = signals.View(chunk, dongle.RATE)
                strength = self.strength(view, centre, hertz)
                is_open = squelch.update(strength, signals.opening_strength(self.squelch))
                if is_open and self.squelch:    # at 0 it is always open, signal or not
                    if judge and squelch.weak:
                        judge.weak()
                    elif judge:
                        judge.hear(sound)
                    if not judge or judge.voice_now:     # digital is not judged, so it counts as a voice
                        self.voice_at = time.monotonic()
                    self.no_voice = judge is not None and judge.answer == voice.NO_VOICE
                    self.last_heard.hear(time.monotonic(), time.strftime('%H:%M'), hertz, near,
                                         self.station[1], self.mode_at(hertz), judge.answer if judge else '')
                else:
                    if judge:
                        judge.quiet()
                    self.last_heard.quiet()
                if width.digital:
                    # The squelch is before the decoder: the last words come out late
                    sound = self.decode(decoder, digital, sound if is_open else bytes(len(sound)))
                sound = self.at_volume(sound, is_open or width.digital)
                self.heard = view, centre, strength, is_open
                self.counts.sums_time += time.perf_counter() - began
                self.counts.sums_samples += len(chunk) // 2
                out.send(sound)
        except OSError:
            self.stopped(NO_SOUND)
        finally:
            self.last_heard.quiet()
            if decoder is not None:
                decoder.close()
            if out is not None:
                out.close()

    def right_decoder(self, decoder, width):
        """The decoder to use from now on, None if this needs none or it will
        not start. What is left from the last channel is thrown away."""
        mode = next((mode for mode, kind in DIGITAL.items() if kind == width), None)
        if decoder is not None:
            if decoder.mode == mode:
                decoder.read()
                decoder.read_text()
                return decoder
            decoder.close()
        if mode is None:
            return None
        try:
            return dmr.Decoder(mode)
        except OSError:
            return None

    def decode(self, decoder, voice, signal):
        """The voice in a digital signal, and who it is. Back to FM, or AM in the air
        band, if the decoder has gone."""
        count = len(signal) // 2
        try:
            if decoder is None:
                raise OSError
            decoder.send(signal)
            self.callers.hear(decoder.read_text(), time.monotonic())
            return voice.process(decoder.read(), count)
        except OSError:
            self.picked, self.air_mode = 'FM', 'AM'
            self.tell(DECODER_STOPPED)
            return bytes(len(signal))

    def at_volume(self, sound, is_open):
        if self.muted or not is_open:
            return bytes(len(sound))
        louder = np.frombuffer(sound, dtype=np.int16) * (self.volume / screen.KNOB_TOP)
        return louder.astype(np.int16).tobytes()

    def stopped(self, why):
        """Something ended: a fault, unless we asked for it. The first
        reason is kept."""
        if not self.stopping.is_set():
            self.fault = why
            self.stopping.set()

    def close(self):
        """Stop the sound and let the dongle go."""
        self.stopping.set()
        if self.dongle is None:
            return
        if self.threads:
            self.dongle.cancel()
            for thread in self.threads:
                thread.join(STOP_WAIT)
            if any(thread.is_alive() for thread in self.threads):
                return   # the library is stuck: closing under it could crash
        self.dongle.close()
        self.dongle = None


def run_screen(window, scanner):
    """Until the window is closed, or Ctrl+C."""
    radio = screen.Screen(window, scanner.turn_tune, scanner.turn_fine, scanner.turn_volume,
                          scanner.turn_squelch, scanner.tune, scanner.press_mute, scanner.press_band, scanner.enter,
                          scanner.press_width, scanner.press_mode, scanner.press_scan,
                          scanner.press_hold,
                          scanner.press_skip, scanner.press_slow, scanner.press_save,
                          scanner.press_delete, scanner.press_block, scanner.add_block,
                          scanner.delete_block)

    window.update()     # it must be on the screen first
    frame.take_off(window, *screen.CASE)

    def refresh():
        scanner.check()
        scanner.step_scan()
        scanner.note_heard()
        radio.show(scanner.reading())
        window.after(REFRESH, refresh)
    refresh()
    window.protocol('WM_DELETE_WINDOW', window.quit)
    signal.signal(signal.SIGINT, lambda _number, _frame: window.quit())
    window.mainloop()


def main(words):
    try:
        hertz = gain = None
        more = []
        if words:
            text, *more = words
            hertz = typed_hertz(text)
        if more:
            typed, = more
            gain = typed_gain(typed)
    except ValueError:
        print(HOW_TO)
        return 1
    scanner = Scanner(store.Store(store.settings_file()))
    window = tkinter.Tk()
    try:
        try:
            scanner.start(hertz or scanner.hertz, gain)
        except dongle.DongleError as problem:
            scanner.stopped(str(problem))
        run_screen(window, scanner)
    finally:
        scanner.close()
        scanner.note_heard()
        window.destroy()
    if scanner.threads:
        print(scanner.counts.report())
        try:
            scanner.remember()
        except OSError:
            print(NOT_KEPT)
    if scanner.fault:
        print(scanner.fault)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
