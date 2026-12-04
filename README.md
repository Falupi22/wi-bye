
# Wi-Bye
The app that looks and connects to wireless connection networks while you're carefree, almost.


# Motive
Sometimes you find yourself in a place that has many networks, but none of them is actually stable, so you keep connecting to others until it is stable enough for you, or you locate yourself in a place with the best physical access to the Wifi signals. 

Well, no more!

# Usage
Save the networks around you (or double-click one under **Nearby**), order them by priority, and press **Start auto-connect**.
While you're offline, Wi-Bye tries your saved networks that are in range, top to bottom, until you're back online.

Keyboard: `Ctrl+N` add · `Enter` edit · `Del` remove · `Alt+↑/↓` priority · `Ctrl+Space` start/stop · `F5` rescan.

Passwords are stored in Windows Credential Manager, never in plain text. Networks from Wi-Bye 1.x (`networks.json`) are offered for import on first launch.

# Requirements
Windows 10/11, Python 3.11+

# Installation
1. Clone the repo.
2. `python -m venv .venv` and `.venv\Scripts\activate`
3. `pip install -e .[dev]`
4. `python -m wibye`

Run the tests with `pytest`. Build a standalone exe with
`python -m PyInstaller main.spec --noconfirm` (needs the dev extras: `pip install -e .[dev]`).
The result, `dist\WiBye.exe`, has no console window and shows Wi-Bye's icon on the file and in the taskbar.

## Screenshots


![App Screenshot](./assets/screenshot.png)


## Logo

![Logo](./assets/app_icon.png)

