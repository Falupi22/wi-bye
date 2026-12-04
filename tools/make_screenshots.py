"""Renders Wi-Bye's README screenshot and the 1200x800 cover images from the real UI, with sample data.

Nothing touches real Wi-Fi: the window gets a fake Wi-Fi backend, an in-memory keyring and a temp store.
The sample is a realistic evening at home:
  Home 1           connected, excellent signal
  Home 2           saved, fair signal
  Cafe Guest       saved, open, out of range right now
  Neighbor's WiFi  not saved, very weak

Run:  .venv\\Scripts\\python tools\\make_screenshots.py [output-dir]
Writes screenshot.png (README), cover.png and screen-password.png (1200x800, for portfolio/blog).
"""

import sys
import tempfile
from pathlib import Path

import keyring
from keyring.backend import KeyringBackend
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wibye.scanner import State, Status  # noqa: E402
from wibye.store import Network, NetworkStore  # noqa: E402
from wibye.ui import main_window, theme  # noqa: E402
from wibye.ui.network_dialog import NetworkDialog  # noqa: E402
from wibye.wifi import VisibleNetwork  # noqa: E402

BACKGROUND = "#0f172a"  # the dark theme's window colour
COVER = (1200, 800)
NEARBY = [
    VisibleNetwork("Home 1", "WPA2-Personal", 88),
    VisibleNetwork("Home 2", "WPA2-Personal", 41),
    VisibleNetwork("Neighbor's WiFi", "WPA2-Personal", 9),
    VisibleNetwork("Cafe Guest", "Open", 0),  # remembered by Windows, not in range
]
SAVED = [Network("Home 1", "sample-pass-1"), Network("Home 2", "sample-pass-2"), Network("Cafe Guest", "")]


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.secrets = {}

    def get_password(self, service, username):
        return self.secrets.get((service, username))

    def set_password(self, service, username, password):
        self.secrets[(service, username)] = password

    def delete_password(self, service, username):
        self.secrets.pop((service, username), None)


class SampleWifi:
    def visible_networks(self):
        return NEARBY

    def current_ssid(self):
        return "Home 1"

    def connect(self, *args):
        pass

    def reconnect(self, ssid):
        pass

    def is_online(self):
        return True


def on_background(pixmap: QPixmap, size=COVER) -> QPixmap:
    """Centres a grab on a dark canvas of the cover size (scaled down if it does not fit)."""
    canvas = QPixmap(*size)
    canvas.fill(QColor(BACKGROUND))
    if pixmap.width() > size[0] - 80 or pixmap.height() > size[1] - 80:
        pixmap = pixmap.scaled(size[0] - 80, size[1] - 80, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter = QPainter(canvas)
    painter.drawPixmap((size[0] - pixmap.width()) // 2, (size[1] - pixmap.height()) // 2, pixmap)
    painter.end()
    return canvas


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    keyring.set_keyring(MemoryKeyring())
    theme.is_dark = main_window.is_dark = lambda: True  # screenshots always use the dark theme

    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply_theme(app)
    icon = QIcon(str(ROOT / "assets" / "app_icon.ico"))

    store = NetworkStore(Path(tempfile.mkdtemp()))
    for network in SAVED:
        store.save(network)

    window = main_window.MainWindow(store, SampleWifi(), icon)
    window.resize(940, 640)
    window._show_nearby(NEARBY)  # skip the background scan: show the sample right away
    window._on_status(Status(State.ONLINE, "Home 1", "All good. Wi-Bye is keeping an eye on your connection."))
    window.toggle_button.blockSignals(True)
    window.toggle_button.setChecked(True)
    window.toggle_button.setText("Pause auto-connect")
    window.toggle_button.blockSignals(False)
    window.refresh_saved(select="Home 2")
    window.show()
    for _ in range(5):
        app.processEvents()
    if app.focusWidget():  # no keyboard-focus ring in the picture
        app.focusWidget().clearFocus()
    app.processEvents()

    shot = window.grab()
    shot.save(str(out_dir / "screenshot.png"))
    on_background(shot).save(str(out_dir / "cover.png"))

    dialog = NetworkDialog(window, store.all()[1])  # "Change password" for Home 2
    dialog.password.setText("sample-pass-2")
    dialog.show()
    for _ in range(5):
        app.processEvents()
    on_background(dialog.grab()).save(str(out_dir / "screen-password.png"))
    dialog.close()
    window.scanner.stop()
    print(f"wrote screenshot.png, cover.png and screen-password.png to {out_dir}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "assets")
