"""Entry point: `python -m wibye`."""

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from .store import NetworkStore
from .ui.main_window import MainWindow
from .ui.theme import apply_theme
from .wifi import NetshWifi


APP_ID = "Falupi22.WiBye"  # Windows groups taskbar buttons (and picks their icon) by this ID


def set_windows_app_id() -> None:
    """Without this, Windows shows Python's icon in the taskbar when Wi-Bye runs from source."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):  # not Windows, or an old Windows: the window icon still works
        pass


def asset(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))  # PyInstaller-aware
    return base / "assets" / name


def offer_legacy_import(window: MainWindow, store: NetworkStore) -> None:
    """Wi-Bye 1.x kept passwords in plaintext networks.json; move them into the credential vault."""
    legacy = next((p for p in (Path.cwd() / "networks.json", asset("../networks.json").resolve()) if p.is_file()), None)
    if not legacy or store.ssids():
        return
    answer = QMessageBox.question(
        window, "Import networks",
        f"Found networks from an older Wi-Bye in\n{legacy}\n\nImport them into Windows Credential Manager?")
    if answer != QMessageBox.Yes:
        return
    count = store.import_legacy(legacy)
    window.refresh_saved()
    delete = QMessageBox.question(
        window, "Delete old file",
        f"Imported {count} network(s).\nThe old file stores passwords in plain text. Delete it now?")
    if delete == QMessageBox.Yes:
        legacy.unlink(missing_ok=True)


def main() -> int:
    if sys.platform != "win32":
        print("Wi-Bye controls Wi-Fi through netsh and runs on Windows only.")
        return 1
    set_windows_app_id()  # before any window exists
    app = QApplication(sys.argv)
    app.setApplicationName("Wi-Bye")
    icon = QIcon(str(asset("app_icon.ico")))
    app.setWindowIcon(icon)  # taskbar, title bar, dialogs and message boxes
    apply_theme(app)
    store = NetworkStore()
    window = MainWindow(store, NetshWifi(), icon)
    window.show()
    offer_legacy_import(window, store)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
