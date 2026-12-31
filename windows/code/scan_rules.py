# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The rules of scanning: where to look, when to stop, when to carry on.

It is told the time and the strengths, and answers with a channel or a place
to look. Frequencies are in Hz. The step between channels may be a fraction,
so channels are rounded to whole Hz last.

Knows nothing about the dongle, sound or the screen (brick rule).
"""

WAIT = 2.0      # seconds it stays after a signal ends, so a reply is heard
STATION = 5.0   # seconds it listens to a radio station, as they never end
NO_VOICE_WAIT = 5.0   # seconds it stays when what it hears is not a voice
UNSURE_WAIT = 15.0    # the same when that is not known, or a voice has stopped but not its signal
LONGEST = 180.0       # seconds it stays even with a voice: some airfield recordings never end
REST = 600.0          # seconds a channel is then left alone, or until its signal ends
APART = 8       # channels between the two times a band is gone over
MIDDLE = 1      # channels each side of the middle of the view that are not trusted


def channels_from(low, high, step):
    """Every channel from low to high."""
    return [round(low + place * step) for place in range((high - low) // step + 1)]


def places(low, high, step, side):
    """Where to put the dongle to see every channel from low to high, side
    channels each way. The band is gone over twice, a little further up
    the second time: the dongle does not see the middle of its view well."""
    seen = 2 * side + 1
    channels = (high - low) // step + 1
    looks = -(-channels // seen)
    return [low + (side + look * seen + lap * APART) * step for lap in (0, 1) for look in range(looks)]


def places_for(channels, step, side):
    """The same for a list of channels, in as few looks as will do. Each is
    clear of the middle, so once over is enough."""
    left = sorted(channels)
    reach = side * step
    found = []
    while left:
        for count in range(len(left), 0, -1):
            group = left[:count]
            clear = [centre for centre in range(group[-1] - reach, group[0] + reach + 1, step)
                     if all(abs(channel - centre) > (MIDDLE + 1) * step for channel in group)]
            if clear:
                break
        found.append(min(clear, key=lambda centre: abs(2 * centre - group[0] - group[-1])))
        left = left[count:]
    return found


def strongest(seen, open_at, step):
    """The strongest of each group of signals side by side. A strong signal
    spills onto the channels next to it. seen: (channel, strength), lowest
    channel first."""
    peaks = []
    before = None            # the last channel with a signal
    for channel, strength in seen:
        if strength < open_at:
            continue
        if before is None or channel - before > step:
            peaks.append((channel, strength))
        elif strength > peaks[-1][1]:
            peaks[-1] = channel, strength
        before = channel
    return peaks


class Scan:

    def __init__(self, reach):
        """reach: how far each side of the dongle's own frequency it sees."""
        self.reach = reach
        self.ignored = set()     # channels left alone until the scanner is closed
        self.on = False
        self.held = False
        self.channel = None      # stopped here, None while searching

    def start(self, low, high, step, endless=False):
        """Every channel from low to high. endless: its signals never end, as
        with radio stations. They are taken in order, a few seconds each."""
        self.step, self.side = step, self.reach // step
        self.begin(channels_from(low, high, step), places(low, high, step, self.side))
        self.listed = False
        self.endless = endless

    def start_list(self, channels, step):
        """Only these."""
        self.step, self.side = step, self.reach // step
        self.begin(sorted(channels), places_for(channels, step, self.side))
        self.listed = True
        self.endless = False

    def begin(self, channels, where):
        self.channels, self.places = channels, where
        self.place = 0
        self.passed = {}         # channels left alone until their signal ends: when last heard
        self.resting = {}        # those of them it left by itself: when to look again
        self.on, self.held = True, False
        self.channel = self.began = None
        self.after = 0           # endless: only channels above this are wanted here

    def stop(self):
        self.on = self.held = False
        self.channel = None

    @property
    def centre(self):
        """Where the dongle should be while searching."""
        return round(self.places[self.place])

    @property
    def in_view(self):
        """The channels to measure from centre, lowest first. For a band that
        is all in view, so a signal just outside it is known for what it is."""
        middle = self.places[self.place]
        if self.listed:
            return [channel for channel in self.channels if abs(channel - middle) <= self.reach]
        return [round(middle + place * self.step) for place in range(-self.side, self.side + 1)]

    @property
    def checking(self):
        """The channels in_view that it could stop on, lowest first."""
        return [channel for channel in self.in_view if channel not in self.ignored
                and self.channels[0] <= channel <= self.channels[-1]]

    def next_place(self):
        self.place = (self.place + 1) % len(self.places)
        self.channel = self.began = None
        self.after = 0

    def carry_on(self, channel):
        """Leave the channel it stopped on. An endless scan looks here again
        first, for a station further up."""
        if self.endless:
            self.after = channel
            self.channel = self.began = None
        else:
            self.next_place()

    def look(self, now, strengths, open_at, listen):
        """strengths: one for each channel in_view. True if it stopped on a signal.
        After listen seconds with nothing, centre moves on."""
        if self.began is None:
            self.began = now
        seen = list(zip(self.in_view, strengths))
        for channel in [channel for channel, until in self.resting.items() if now >= until]:
            del self.resting[channel]
            self.passed.pop(channel, None)
        for place, (channel, strength) in enumerate(seen):
            if channel in self.passed and self.clear(channel):
                if channel in self.resting and not self.listed:     # it may show best on the next channel this time
                    strength = max(strengths[max(place - 1, 0):place + 2])
                if strength >= open_at:
                    self.passed[channel] = now
                elif now - self.passed[channel] >= WAIT:
                    del self.passed[channel]
                    self.resting.pop(channel, None)
        found = [(strength, channel) for channel, strength in strongest(seen, open_at, self.step)
                 if self.clear(channel) and self.wanted(channel)]
        if found:
            self.stay(now, min(channel for _strength, channel in found) if self.endless else max(found)[1])
            return True
        if now - self.began >= listen:
            self.next_place()
        return False

    def clear(self, channel):
        return abs(channel - self.centre) > MIDDLE * self.step

    def wanted(self, channel):
        if self.endless and channel <= self.after + self.step:    # a station spills onto the next channel
            return False
        return (channel in self.channels and channel not in self.ignored
                and channel not in self.passed
                and (self.listed or not any(abs(channel - other) <= self.step + 1 for other in self.resting)))

    def stay(self, now, channel):
        self.channel = channel
        self.heard_at = self.stopped_at = now

    def finished(self, now, busy):
        """Stopped on a channel: is it time to carry on?"""
        if busy:
            self.heard_at = now
        return not self.held and (now - self.heard_at >= WAIT
                                  or self.endless and now - self.stopped_at >= STATION)

    def enough(self, now, voice_at, no_voice):
        """Why it should move on although there is still a signal, '' if it should not.
        voice_at: when a voice was last heard, on any channel. no_voice: this is known not
        to be one. Radio stations have their own rule."""
        if self.held or self.endless:
            return ''
        if now - self.stopped_at >= LONGEST:
            return 'long enough'
        silent = now - max(voice_at, self.stopped_at)
        if silent >= (NO_VOICE_WAIT if no_voice else UNSURE_WAIT):
            return 'no voice' if no_voice else 'not sure'
        return ''

    def rest(self, now, channel):
        """Leave it alone for a while."""
        self.skip(now, channel, False)
        self.resting[channel] = now + REST

    def skip(self, now, channel, for_good):
        """for_good: until the scanner is closed. If not, until its signal
        ends, or on an endless scan until the next time round."""
        if for_good:
            self.ignored.add(channel)
        elif not self.endless:
            self.passed[channel] = now
            self.resting.pop(channel, None)
        self.held = False
        # While an endless scan is searching, the channel shown is only passing by
        self.carry_on(channel if self.channel is not None else self.after)
