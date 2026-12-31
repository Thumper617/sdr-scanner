#!/usr/bin/env python3
# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""Puts the SDR Scanner on this PC (Linux), in a window, with no terminal.
Double-click "Install SDR Scanner". Safe to run again: that updates it.

    1. Checks for what the scanner needs. Asks before installing any of it.
    2. Copies the program to ~/.local/share/sdr-scanner.
    3. Adds SDR Scanner to the menu.

The saved channels and settings are somewhere else and are not touched.
The window is copied from Leo's installer.
"""

import ctypes.util
import importlib
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEP_NAMES = ['Check what is needed', 'Copy the scanner', 'Add it to the menu']
ICON = 'icon.png'
LICENCE = 'LICENSE'

GREEN = '#35e06f'
RED = '#ff3030'
ORANGE = '#ff9800'
WHITE = '#f7fbff'
BLACK = '#000000'


class Stopped(Exception):
    """The install cannot go on. The text says why."""


# --- places (read from HOME each time, so the tests can use a pretend home) ---

def program_dir():
    return Path.home() / '.local' / 'share' / 'sdr-scanner'


def menu_file():
    return Path.home() / '.local' / 'share' / 'applications' / 'sdr-scanner.desktop'


# --- the plain jobs (no window) ---

def run(command, timeout):
    """True if it ran and worked."""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def install_packages(packages):
    """With the system password window. True if it worked."""
    return run(['pkexec', 'apt-get', 'install', '-y', *packages], timeout=1800)


def module_ok(name):
    importlib.invalidate_caches()
    try:
        importlib.import_module(name)
    except ImportError:
        return False
    return True


def missing_packages():
    """Tk is checked before the window opens, not here."""
    there = {'python3-numpy': module_ok('numpy'),
             'python3-pil': module_ok('PIL.ImageDraw'),
             'rtl-sdr': ctypes.util.find_library('rtlsdr') is not None,   # brings the library
             'alsa-utils': shutil.which('aplay') is not None}
    return [package for package, ok in there.items() if not ok]


def program_files(here):
    """The program without its tests, the menu picture and the licence."""
    files = [path for path in sorted((here / 'code').glob('*.py'))
             if not path.name.startswith('test_')]
    if here / 'code' / 'scanner.py' not in files or not all(
            (here / name).is_file() for name in (ICON, LICENCE)):
        raise Stopped('Cannot find the scanner files. Run this from the scanner folder.')
    return [*files, here / ICON, here / LICENCE]


def copy_program(here):
    files = program_files(here)
    try:
        program_dir().mkdir(parents=True, exist_ok=True)
        for path in files:
            shutil.copyfile(path, program_dir() / path.name)
    except OSError as error:
        raise Stopped(f'Cannot copy the scanner: {error}') from None


def write_menu():
    entry = ('[Desktop Entry]\nType=Application\nName=SDR Scanner\n'
             'Comment=Radio scanner for the RTL-SDR dongle\n'
             f'Exec=python3 "{program_dir() / "scanner.py"}"\n'
             f'Icon={program_dir() / ICON}\n'
             'Terminal=false\nCategories=AudioVideo;HamRadio;\n')
    try:
        menu_file().parent.mkdir(parents=True, exist_ok=True)
        menu_file().write_text(entry)
    except OSError as error:
        raise Stopped(f'Cannot save the menu entry: {error}') from None


# --- the 3 steps, in order. ui is the window (or a pretend one in the tests) ---

def check_needs(ui):
    missing = missing_packages()
    if not missing:
        return
    names = ' '.join(missing)
    if not ui.yes_no(f'The scanner needs {names}. Install it now?\n'
                     'The system asks for the admin password.'):
        raise Stopped(f'Install these first: sudo apt-get install {names}')
    ui.note(f'Installing {names}...')
    if not install_packages(missing):
        raise Stopped('The install did not work. Is the internet on?')
    missing = missing_packages()
    if missing:
        raise Stopped(f'Still missing: {" ".join(missing)}')


def run_steps(ui, here=HERE):
    """True if all went well. A stop is shown with its reason."""
    for number, job in enumerate((lambda: check_needs(ui), lambda: copy_program(here),
                                  write_menu), 1):
        ui.step(number, 'run')
        try:
            job()
        except Stopped as reason:
            ui.step(number, 'stop')
            ui.finish(False, f'STOPPED: {reason}')
            return False
        ui.step(number, 'ok')
    ui.finish(True, 'DONE. Open SDR Scanner from the menu.')
    return True


# --- the window ---

class Window:
    """The steps run on their own thread so the window never freezes. Their
    questions come here through a queue; the answer goes back through
    another."""

    def __init__(self, tk):
        self.tk = tk
        self.root = tk.Tk()
        self.root.title('SDR Scanner installer')
        self.root.configure(bg=BLACK)
        self.root.minsize(560, 0)
        self.jobs = queue.Queue()
        self.answers = queue.Queue()
        tk.Label(self.root, text='SDR Scanner installer', bg=BLACK, fg=ORANGE,
                 font=('Arial', 20, 'bold')).pack(pady=(14, 8))
        steps = tk.Frame(self.root, bg=BLACK)
        steps.pack(padx=20, fill='x')
        self.marks = []
        for number, name in enumerate(STEP_NAMES, 1):
            tk.Label(steps, text=f'{number}. {name}', bg=BLACK, fg=WHITE, anchor='w',
                     font=('Arial', 13)).grid(row=number, column=0, sticky='w', pady=2)
            mark = tk.Label(steps, text='', bg=BLACK, width=6, font=('Arial', 13, 'bold'))
            mark.grid(row=number, column=1, sticky='e')
            self.marks.append(mark)
        steps.columnconfigure(0, weight=1)
        self.message = tk.Label(self.root, text='', bg=BLACK, fg=WHITE, wraplength=520,
                                justify='left', font=('Arial', 13, 'bold'))
        self.message.pack(padx=20, pady=(12, 4), fill='x')
        self.question = tk.Frame(self.root, bg=BLACK)
        self.question.pack(padx=20, pady=(0, 14), fill='x')
        self.root.after(100, self.do_jobs)

    def start(self, here):
        threading.Thread(target=run_steps, args=(self, here), daemon=True).start()
        self.root.mainloop()

    # Called from the steps thread.
    def step(self, number, state):
        text, colour = {'run': ('...', ORANGE), 'ok': ('OK', GREEN), 'stop': ('STOP', RED)}[state]
        self.jobs.put(lambda: self.marks[number - 1].configure(text=text, fg=colour))

    def note(self, text):
        self.jobs.put(lambda: self.show(text, WHITE))

    def yes_no(self, text):
        self.jobs.put(lambda: self.ask(text))
        return self.answers.get()

    def finish(self, passed, text):
        self.jobs.put(lambda: self.end(passed, text))

    # On the window's thread.
    def do_jobs(self):
        while not self.jobs.empty():
            self.jobs.get()()
        self.root.after(100, self.do_jobs)

    def show(self, text, colour):
        self.message.configure(text=text, fg=colour)
        for child in self.question.winfo_children():
            child.destroy()

    def button(self, text, job):
        self.tk.Button(self.question, text=text, command=job, bg=ORANGE, fg=BLACK,
                       activebackground=GREEN, font=('Arial', 13, 'bold'), width=8,
                       relief='raised', bd=3).pack(side='left', padx=(0, 10))

    def ask(self, text):
        self.show(text, WHITE)
        self.button('YES', lambda: self.answer(True))
        self.button('NO', lambda: self.answer(False))

    def answer(self, value):
        self.show('', WHITE)
        self.answers.put(value)

    def end(self, passed, text):
        self.show(text, GREEN if passed else RED)
        self.button('CLOSE', self.root.destroy)


def main():
    if not module_ok('tkinter') and not (install_packages(['python3-tk'])
                                         and module_ok('tkinter')):
        message = 'The installer needs python3-tk. Install it, then try again.'
        print(message, file=sys.stderr)
        run(['notify-send', 'SDR Scanner installer', message], timeout=10)
        return 1
    import tkinter
    Window(tkinter).start(HERE)
    return 0


if __name__ == '__main__':
    sys.exit(main())
