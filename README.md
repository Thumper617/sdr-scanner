# SDR Scanner

A radio scanner for Linux with a screen that looks and works like a real radio. It uses a low-cost RTL-SDR USB dongle. It only receives. It cannot transmit.

![SDR Scanner](SCANNER_PICTURE.png)

By M8MLA. Free, with no adverts and nothing to buy.

## What it can hear

| Band | MHz | Sound |
| --- | --- | --- |
| FM radio | 87.5 to 108 | FM |
| Air band | 118 to 137 | AM |
| 4 m ham | 70.0 to 70.5 | FM |
| 2 m ham | 144 to 146 | FM |
| 70 cm ham | 430 to 440 | FM |
| CB | 27.60125 to 27.99125 | FM |
| PMR | 16 channels near 446 | FM |
| dPMR | 32 channels near 446 | dPMR |

You can also type any frequency from 26.5 to 1766 MHz.

DMR, Fusion, D-STAR, dPMR and NXDN voices need DSD-FME, a separate free program that you install yourself. Everything else works without it.

## What you need

- A PC with Ubuntu, Linux Mint, MX Linux or another Linux that uses apt. **Windows version coming soon**
- An RTL-SDR dongle. Only the NESDR SMArt v5 has been tested
- An aerial, and speakers or headphones

## Installing it

**First, bring your system up to date.** Do all its updates, then restart the PC. If the system is not up to date, the install may fail.

1. Click the green **Code** button on this page, then **Download ZIP**, and unzip it.
2. Open the folder and double-click **Install SDR Scanner**.
3. If it asks to install anything, click **Yes**. You need the internet and the admin password.
4. Wait for **DONE**, then click **CLOSE**.
5. Unplug the dongle and plug it back in.
6. Open **SDR Scanner** from the menu.

If the double-click does nothing, open a terminal in that folder and type:

```
python3 install_pc.py
```

## How to use it

- [SCANNER_GUIDE.png](SCANNER_GUIDE.png) shows what every button and knob does, on one page.
- [HOW_IT_WORKS.txt](HOW_IT_WORKS.txt) explains it all in more detail.
- [TESTERS.txt](TESTERS.txt) says what to try, and how to report a fault.

## What is proved so far

Heard working on real signals: FM on the ham bands, AM on the air band, FM radio, and CB.

Not heard live yet: PMR, dPMR and the other digital voices. PMR and the digital voices work with recordings of real signals.

## Licence

Copyright (c) 2026 M8MLA. Free under the GNU General Public License, version 3 or later. It comes with no warranty. See [LICENSE](LICENSE).

Rules on what you may listen to differ between countries. Please check yours.
