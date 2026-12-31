# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The DMR, Fusion, dPMR, D-STAR and NXDN decoder: DSD-FME, a separate free program. It gets the
signal down a pipe and sends the voice back over the PC's own network, never outside. What
it prints says who is talking.

Knows nothing about the dongle, the sums, the speaker or the screen (brick
rule).
"""

import pathlib
import queue
import re
import socket
import subprocess
import sys
import threading
from dataclasses import dataclass

PROGRAM = 'dsd-fme.exe'
# The folder it comes in goes beside the scanner's program, under any name that starts like this
FOLDER = 'dsd-fme*'
BESIDE = pathlib.Path(sys.executable if hasattr(sys, 'frozen') else __file__).parent
NO_WINDOW = 0x08000000     # CREATE_NO_WINDOW
WAITING = 14          # chunks of signal kept for it, about 0.7 s
# what tells it to listen for just this
ONLY = {'DMR': '-fs', 'FUSION': '-fy', 'dPMR': '-fm', 'D-STAR': '-fd',
        'NXDN 6': '-fi', 'NXDN 12': '-fn'}
HERE = '127.0.0.1'    # this PC only
PACKET = 4096         # bytes: more than it ever sends at once
STOP_WAIT = 3.0       # seconds to wait for it to finish
SILENT = 4            # dPMR labels in a row with no voice, about 0.6 s, before a new start
KEEP = 3.0            # seconds a caller is still shown after they stop
GAP = 1.5             # seconds: after a gap this long, it may be someone else

# in what it prints: a colour code, or a slot with who is called and who is calling
DETAILS = re.compile(r'Color Code=(\d+)|SLOT (\d) +TGT=(\d+) SRC=(\d+)')
CALLSIGN = '([A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z])'
# The modes that send callsigns. For each: what is in all its lines, what is in the first
# line of a turn to talk, where the caller is, and what a good one looks like
CALLSIGNS = {
    # 8 letters, the last one is sometimes for a second radio
    'D-STAR': ('DSTAR ', 'DSTAR HEADER', re.compile(r'DSTAR.* SRC: (.{8})'),
               re.compile(CALLSIGN + '(?: +[A-Z0-9])? *')),
    # 10 letters, sometimes with more after the callsign, such as /P or a name
    'FUSION': ('YSF ', ' HC ', re.compile(r'YSF.* SRC: (.{1,10})'),
               re.compile(CALLSIGN + '(?:[^A-Z0-9].*)?')),
}


def program():
    """Where it is, or None."""
    return next(BESIDE.glob(f'{FOLDER}/**/{PROGRAM}'), None)


def installed():
    return program() is not None


@dataclass(frozen=True)
class Caller:
    number: int       # their DMR ID
    group: int        # the talkgroup, or the ID called if the call is private
    slot: int         # 1 or 2
    colour: int       # colour code, -1 if not known


class Callers:
    """Who is talking on one channel, from what the program prints."""

    def __init__(self):
        self.rest = ''       # a line not finished yet
        self.colour = -1
        self.slots = {}      # slot -> (Caller, when they began, when last seen)

    def hear(self, text, now):
        lines, _, self.rest = (self.rest + text).rpartition('\n')
        for colour, slot, group, number in DETAILS.findall(lines):
            if colour:
                self.colour = int(colour)
                continue
            new = Caller(int(number), int(group), int(slot), self.colour)
            if not new.number:
                continue
            old, began, seen = self.slots.get(new.slot, (None, now, now))
            if old is None or now - seen > KEEP or (old.number, old.group) != (new.number, new.group):
                began = now
            self.slots[new.slot] = new, began, now

    def newest(self, now):
        """The one who began last, or None. So two at once do not flicker."""
        talking = [(began, caller) for caller, began, seen in tuple(self.slots.values())
                   if now - seen <= KEEP]
        return max(talking, key=lambda one: one[0])[1] if talking else None


class Callsigns:
    """Who is talking on one channel, from what the program prints: a line at
    the start of each turn to talk, then one at least every 0.5 s. For one
    mode, a name in CALLSIGNS."""

    def __init__(self, mode):
        self.any_line, self.first_line, self.source, self.shape = CALLSIGNS[mode]
        self.rest = ''             # a line not finished yet
        self.latest = '', 0.0      # the callsign, '' if not known, and the time of the last line

    def hear(self, text, now):
        lines, _, self.rest = (self.rest + text).rpartition('\n')
        for line in lines.split('\n'):
            if self.any_line not in line:
                continue
            callsign, seen = self.latest
            if self.first_line in line or now - seen > GAP:
                callsign = ''      # someone new
            source = self.source.search(line)
            found = source and self.shape.fullmatch(source[1])
            self.latest = found[1] if found else callsign, now

    def newest(self, now):
        """The callsign, or None."""
        callsign, seen = self.latest
        return callsign if callsign and now - seen <= KEEP else None


class Decoder:
    """For one mode, a name in ONLY. Raises OSError if the program is missing
    or has stopped."""

    def __init__(self, mode):
        self.mode = mode
        self.voice = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.voice.bind((HERE, 0))      # 0: any free port
            self.voice.setblocking(False)
            self.start()
        except OSError:
            self.voice.close()
            raise

    def start(self):
        self.silent = 0      # dPMR labels since the last voice
        path = program()
        if path is None:
            raise FileNotFoundError(PROGRAM)
        port = self.voice.getsockname()[1]
        self.program = subprocess.Popen(
            [path, ONLY[self.mode], '-i', '-', '-o', f'udp:{HERE}:{port}'],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            creationflags=NO_WINDOW)
        # Windows' pipes hold very little, so each has a thread that waits for it
        self.signals, self.printed = queue.Queue(WAITING), queue.SimpleQueue()
        self.threads = [threading.Thread(target=self.feed, args=(self.program, self.signals), daemon=True),
                        threading.Thread(target=self.listen, args=(self.program, self.printed), daemon=True)]
        for thread in self.threads:
            thread.start()

    def feed(self, program, signals):
        """Its own thread: the signal down the pipe, until None or the program has gone."""
        while (signal := signals.get()) is not None:
            try:
                program.stdin.write(signal)
                program.stdin.flush()
            except OSError:
                return

    def listen(self, program, printed):
        """Its own thread: what it prints, until the program has gone."""
        while text := program.stderr.read1():
            printed.put(text)

    def send(self, signal):
        """The signal: 16-bit, one channel, 48000 a second. If the
        program is stuck it is lost, so the sound never waits for it."""
        if self.program.poll() is not None:
            raise BrokenPipeError
        try:
            self.signals.put_nowait(signal)
        except queue.Full:
            pass

    def read(self):
        """The voice so far: 16-bit, 8000 a second. DMR has two channels, one
        for each slot. When one person talks it is on both. The others have one. b'' if none."""
        packets = []
        while True:
            try:
                packets.append(self.voice.recv(PACKET))
                if any(packets[-1]):    # muted, it sends silence
                    self.silent = 0
            except BlockingIOError:
                return b''.join(packets)

    def read_text(self):
        """What it has printed since the last time. '' if nothing."""
        parts = []
        while not self.printed.empty():
            parts.append(self.printed.get())
        text = b''.join(parts).decode(errors='replace')
        if self.mode == 'dPMR':
            self.check_silence(text)
        return text

    def check_silence(self, text):
        """One label misread as scrambled mutes the program until the signal
        ends, so then it is started again. Really scrambled stays silent."""
        self.silent = 0 if 'Scrambler' in text else self.silent + text.count(' TG=')
        if self.silent >= SILENT:
            self.stop()
            self.start()

    def close(self):
        self.stop()
        self.voice.close()

    def stop(self):
        self.program.terminate()
        self.program.wait(STOP_WAIT)
        try:
            self.signals.put_nowait(None)
        except queue.Full:
            pass        # feed() ends by itself: the pipe is broken
        for thread in self.threads:
            thread.join(STOP_WAIT)
        self.program.stderr.close()
        try:
            self.program.stdin.close()
        except OSError:
            pass        # the last of the signal had nowhere to go
