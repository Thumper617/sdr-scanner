# SDR Scanner
# Copyright (c) 2026 M8MLA
# SPDX-License-Identifier: GPL-3.0-or-later
# See the LICENSE file for the full licence text.
"""The heard list: a file with one line for each frequency ever heard. It opens
as a spreadsheet.

The file is read again before each change, so the user can edit it, sort it,
take lines out or add columns. Knows nothing about the dongle, sound or the
screen (brick rule).
"""

import csv
import os
import pathlib

import voice

FREQUENCY, BAND, NAME, MODE, SOUND = 'Frequency MHz', 'Band', 'Name', 'Mode', 'Sound'
FIRST, LAST, TIMES = 'First heard', 'Last heard', 'Times heard'
COLUMNS = [FREQUENCY, BAND, NAME, MODE, SOUND, FIRST, LAST, TIMES]


def list_file():
    """Where the user will find it: in Documents, if there is one."""
    documents = pathlib.Path.home() / 'Documents'
    folder = documents if documents.is_dir() else pathlib.Path.home()
    return folder / 'SDR Scanner heard list.csv'


def read(path):
    """(columns, rows). ValueError if it is not a heard list."""
    try:
        with open(path, encoding='utf-8-sig', newline='') as file:
            reader = csv.DictReader(file)
            rows = list(reader)
    except FileNotFoundError:
        return COLUMNS, []
    except csv.Error as problem:
        raise ValueError(problem) from None
    columns = list(reader.fieldnames or [])
    if not set(COLUMNS) - {SOUND} <= set(columns):
        raise ValueError('columns missing')
    if SOUND not in columns:     # the first lists had none
        columns.insert(columns.index(MODE) + 1, SOUND)
    for row in rows:
        if None in row:
            raise ValueError('a line is too long')
        float(row[FREQUENCY] or '')
        int(row[TIMES] or '')
    return columns, rows


def note(path, hertz, band, name, mode, sound, began, ended, again=False):
    """One signal heard. sound: voice or not, see voice.py. began and ended: the date and time, as text. again: it is
    the last one noted, gone on longer, so it is not counted twice. False if the
    old file could not be understood: it is put aside and a new one begun.
    OSError if it cannot be written."""
    understood = True
    try:
        columns, rows = read(path)
    except ValueError:
        understood = False
        os.replace(path, path.with_suffix('.damaged'))
        columns, rows = COLUMNS, []
    frequency = f'{hertz / 1e6:.5f}'
    row = next((row for row in rows if f'{float(row[FREQUENCY]):.5f}' == frequency), None)
    if row is None:
        row = dict.fromkeys(columns, '') | {FREQUENCY: frequency, FIRST: began, TIMES: 0}
        rows.append(row)
        again = False
    row.update({BAND: band, MODE: mode, LAST: ended, TIMES: int(row[TIMES]) + (not again)})
    row[SOUND] = voice.best(row.get(SOUND) or '', sound)
    # names can come over the air: a spreadsheet would take these for a sum
    row[NAME] = name.lstrip('=+-@ ') or row[NAME]
    new = path.with_suffix('.new')
    with open(new, 'w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(new, path)
    return understood
