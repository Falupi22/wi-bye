"""Main window: saved networks (priority order), nearby networks, and the auto-connect switch."""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QBrush, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..scanner import IDLE_MESSAGE, MIN_SIGNAL_PERCENT, PasswordCheck, Scanner, State, Status, check_password
from ..store import Network, NetworkStore
from ..wifi import VisibleNetwork
from .network_dialog import NetworkDialog
from .theme import STATE_COLORS, STATE_TINTS, is_dark

WIDE_LAYOUT_MIN_WIDTH = 760
STATE_LABELS = {State.IDLE: "Off", State.ONLINE: "Online", State.SEARCHING: "Offline", State.CONNECTING: "Connecting"}
# Friendly headline + emoji for the status card.
STATE_FACES = {State.IDLE: "😴", State.ONLINE: "🎉", State.SEARCHING: "🔎", State.CONNECTING: "🔌"}


def _headline(status: Status) -> str:
    if status.state is State.ONLINE:
        return f"You're online on {status.ssid}" if status.ssid else "You're online"
    if status.state is State.CONNECTING:
        return f"Connecting to {status.ssid}…" if status.ssid else "Connecting…"
    if status.state is State.SEARCHING:
        return "Looking for a network you know"
    return "Auto-connect is taking a nap"


def signal_words(percent: int) -> str:
    """Signal strength in plain words, e.g. "Excellent · 86%"."""
    if percent < MIN_SIGNAL_PERCENT:
        return "Out of range"
    word = "Excellent" if percent >= 75 else "Good" if percent >= 50 else "Fair" if percent >= 25 else "Weak"
    return f"{word} · {percent}%"


REPO_URL = "https://github.com/Falupi22/Wi-Bye"


class _PasswordChecker(QObject):
    """Tests a changed password off the UI thread (connecting takes several seconds)."""

    finished = Signal(object, str)  # PasswordCheck, message

    def __init__(self, wifi, wait=time.sleep):
        super().__init__()
        self._wifi = wifi
        self.wait = wait

    def check(self, network: Network) -> None:
        def work():
            try:
                self.finished.emit(*check_password(self._wifi, network, self.wait))
            except Exception as error:
                self.finished.emit(PasswordCheck.FAILED, f"Couldn't test the password: {error}")

        threading.Thread(target=work, daemon=True).start()


class _NearbyLoader(QObject):
    """Runs the (slow) nearby-network scan off the UI thread."""

    loaded = Signal(list)

    def __init__(self, wifi):
        super().__init__()
        self._wifi = wifi

    def load(self) -> None:
        def work():
            try:
                self.loaded.emit(self._wifi.visible_networks())
            except Exception:
                self.loaded.emit([])

        threading.Thread(target=work, daemon=True).start()


CARD_HEADER_HEIGHT = 40


def _card(title: str, *widgets: QWidget, header_extra: QWidget | None = None) -> QFrame:
    card = QFrame(objectName="card")
    layout = QVBoxLayout(card)
    # Every card header is the same height, with the title centred in it, so titles line up
    # across cards whether or not the header also holds a button.
    header_box = QWidget(objectName="cardHeader")
    header_box.setFixedHeight(CARD_HEADER_HEIGHT)
    header = QHBoxLayout(header_box)
    header.setContentsMargins(0, 0, 0, 0)
    label = QLabel(title, objectName="sectionTitle")
    header.addWidget(label, 0, Qt.AlignVCenter)
    header.addStretch()
    if header_extra:
        header.addWidget(header_extra, 0, Qt.AlignVCenter)
    layout.addWidget(header_box)
    for widget in widgets:
        layout.addWidget(widget)
    return card


class MainWindow(QMainWindow):
    def __init__(self, store: NetworkStore, wifi, icon: QIcon | None = None):
        super().__init__()
        self.store = store
        self.wifi = wifi
        self.scanner = Scanner(wifi, store.all)
        self.scanner.status_changed.connect(self._on_status)
        self._last_online_ssid: str | None = None
        self._signals: dict[str, int] = {}  # SSID -> percent from the latest nearby scan

        self.setWindowTitle("Wi-Bye")
        self.setMinimumSize(380, 520)
        self.resize(820, 560)
        if icon:
            self.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon or QIcon(), self)
        if icon and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.setToolTip("Wi-Bye")
            self.tray.show()

        self._build_ui()
        self._build_shortcuts()
        self.refresh_saved()
        self._on_status(Status(State.IDLE, None, IDLE_MESSAGE))

        self._password_checker = _PasswordChecker(wifi)
        self._password_checker.finished.connect(self._on_password_checked)

        self._nearby_loader = _NearbyLoader(wifi)
        self._nearby_loader.loaded.connect(self._show_nearby)
        self.refresh_nearby()

    # ---------------------------------------------------------------- layout
    def _build_ui(self) -> None:
        logo = QLabel()
        if not self.windowIcon().isNull():
            logo.setPixmap(self.windowIcon().pixmap(40, 40))
        title = QLabel("Wi-Bye", objectName="title")
        subtitle = QLabel("Stay online, hands-free.", objectName="hint")
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        about = QPushButton("About")
        about.setToolTip("About Wi-Bye (F1)")
        about.clicked.connect(self.show_about)
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(logo)
        header.addLayout(titles)
        header.addStretch()
        header.addWidget(about)

        # Status card: a face, a friendly headline, the details, and the big switch.
        self.status_face = QLabel(objectName="heroFace")
        self.status_face.setAlignment(Qt.AlignCenter)
        self.status_face.setAccessibleName("Status icon")
        self.status_headline = QLabel(objectName="heroTitle")
        self.status_headline.setWordWrap(True)
        self.status_chip = QLabel(objectName="statusChip")
        self.status_chip.setAccessibleName("Connection status")
        self.status_text = QLabel(objectName="hint")
        self.status_text.setWordWrap(True)
        self.status_text.setAccessibleName("Status details")

        self.toggle_button = QPushButton("Keep me online", objectName="primary")
        self.toggle_button.setCheckable(True)
        self.toggle_button.setToolTip("Keep me online using my saved networks (Ctrl+Space)")
        self.toggle_button.toggled.connect(self._on_toggle)

        # Saved networks
        self.saved_list = QListWidget()
        self.saved_list.setAccessibleName("Saved networks, in priority order")
        self.saved_list.itemSelectionChanged.connect(self._update_buttons)
        self.saved_list.itemDoubleClicked.connect(lambda _: self.edit_selected())
        self.saved_empty = QLabel("👋  No saved networks yet.\nAdd one, or double-click a network under “Nearby”.", objectName="hint")
        self.saved_empty.setAlignment(Qt.AlignCenter)

        self.add_button = QPushButton("＋ Add…")
        self.edit_button = QPushButton("Change password…")
        self.remove_button = QPushButton("Remove")
        self.up_button = QPushButton("↑")
        self.down_button = QPushButton("↓")
        self.up_button.setAccessibleName("Move up (higher priority)")
        self.down_button.setAccessibleName("Move down (lower priority)")
        self.up_button.setToolTip("Higher priority (Alt+Up)")
        self.down_button.setToolTip("Lower priority (Alt+Down)")
        self.add_button.clicked.connect(lambda: self.add_network())
        self.edit_button.clicked.connect(self.edit_selected)
        self.remove_button.clicked.connect(self.remove_selected)
        self.up_button.clicked.connect(lambda: self.move_selected(-1))
        self.down_button.clicked.connect(lambda: self.move_selected(1))
        actions = QHBoxLayout()
        for button in (self.add_button, self.edit_button, self.remove_button):
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(self.up_button)
        actions.addWidget(self.down_button)
        actions_box = QWidget()
        actions_box.setLayout(actions)
        priority_hint = QLabel("Wi-Bye tries these from top to bottom, skipping any that aren't around.", objectName="hint")
        priority_hint.setWordWrap(True)
        saved_card = _card("Saved networks", priority_hint, self.saved_list, self.saved_empty, actions_box)

        # Nearby networks
        self.nearby_list = QListWidget()
        self.nearby_list.setAccessibleName("Nearby networks")
        self.nearby_list.itemActivated.connect(self._save_nearby)
        self.nearby_list.itemDoubleClicked.connect(self._save_nearby)
        refresh = QPushButton("⟳ Refresh")
        refresh.setToolTip("Scan for nearby networks (F5)")
        refresh.clicked.connect(self.refresh_nearby)
        nearby_hint = QLabel("Double-click a network to save it. Greyed-out ones are out of range.", objectName="hint")
        nearby_hint.setWordWrap(True)
        nearby_card = _card("Nearby", nearby_hint, self.nearby_list, header_extra=refresh)

        self.content = QBoxLayout(QBoxLayout.TopToBottom)
        self.content.addWidget(saved_card, 3)
        self.content.addWidget(nearby_card, 2)

        self.hero = QFrame(objectName="hero")
        hero_text = QVBoxLayout()
        hero_text.setSpacing(2)
        hero_text.addWidget(self.status_headline)
        hero_text.addWidget(self.status_text)
        hero_top = QHBoxLayout()
        hero_top.setSpacing(14)
        hero_top.addWidget(self.status_face)
        hero_top.addLayout(hero_text, 1)
        hero_top.addWidget(self.status_chip, 0, Qt.AlignTop)
        hero_layout = QVBoxLayout(self.hero)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(12)
        hero_layout.addLayout(hero_top)
        hero_layout.addWidget(self.toggle_button)

        root = QVBoxLayout()
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)
        root.addLayout(header)
        root.addWidget(self.hero)
        root.addLayout(self.content, 1)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

    def _build_shortcuts(self) -> None:
        bindings = [
            (QKeySequence.New, lambda: self.add_network()),
            (QKeySequence(Qt.Key_Delete), self.remove_selected),
            (QKeySequence(Qt.Key_Return), self.edit_selected),
            (QKeySequence(Qt.ALT | Qt.Key_Up), lambda: self.move_selected(-1)),
            (QKeySequence(Qt.ALT | Qt.Key_Down), lambda: self.move_selected(1)),
            (QKeySequence(Qt.CTRL | Qt.Key_Space), self.toggle_button.toggle),
            (QKeySequence.Refresh, self.refresh_nearby),
            (QKeySequence.HelpContents, self.show_about),
        ]
        for sequence, handler in bindings:
            action = QAction(self)
            action.setShortcut(sequence)
            action.triggered.connect(handler)
            self.addAction(action)

    def resizeEvent(self, event) -> None:  # responsive: side-by-side when there is room
        wide = event.size().width() >= WIDE_LAYOUT_MIN_WIDTH
        self.content.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        super().resizeEvent(event)

    # ------------------------------------------------------------ saved list
    def selected_ssid(self) -> str | None:
        item = self.saved_list.currentItem()
        return item.data(Qt.UserRole) if item and item.isSelected() else None

    def refresh_saved(self, select: str | None = None) -> None:
        self.saved_list.clear()
        for position, ssid in enumerate(self.store.ssids(), start=1):
            item = QListWidgetItem(f"{position}.  {ssid}{self._reach(ssid)}")
            item.setData(Qt.UserRole, ssid)
            self.saved_list.addItem(item)
            if ssid == select:
                self.saved_list.setCurrentItem(item)
        has_items = self.saved_list.count() > 0
        self.saved_list.setVisible(has_items)
        self.saved_empty.setVisible(not has_items)
        self._update_buttons()

    def _reach(self, ssid: str) -> str:
        if not self._signals:
            return ""
        percent = self._signals.get(ssid, 0)
        return f"     {signal_words(percent)}" if percent >= MIN_SIGNAL_PERCENT else "     not around right now"

    def _update_buttons(self) -> None:
        selected = self.selected_ssid() is not None
        for button in (self.edit_button, self.remove_button, self.up_button, self.down_button):
            button.setEnabled(selected)

    def ask_network(self, network: Network | None = None, ssid_hint: str = "") -> Network | None:
        nearby = [self.nearby_list.item(i).data(Qt.UserRole) for i in range(self.nearby_list.count())]
        dialog = NetworkDialog(self, network, nearby)
        if ssid_hint:
            dialog.ssid.setCurrentText(ssid_hint)
            dialog.password.setFocus()
        return dialog.value() if dialog.exec() else None

    def _save(self, network: Network | None, replacing: str | None = None) -> bool:
        if not network:
            return False
        try:
            self.store.save(network, replacing=replacing)
        except Exception as error:  # validation or credential-vault failure
            QMessageBox.warning(self, "Couldn't save network", str(error))
            return False
        self.refresh_saved(select=network.ssid)
        self.statusBar().showMessage(f"Saved “{network.ssid}”.", 4000)
        return True

    def add_network(self, ssid_hint: str = "") -> None:
        self._save(self.ask_network(ssid_hint=ssid_hint))

    def edit_selected(self) -> None:
        ssid = self.selected_ssid()
        if not ssid:
            return
        current = next((n for n in self.store.all() if n.ssid == ssid), Network(ssid))
        changed = self.ask_network(current)
        if not changed or changed.password == current.password:
            return
        changed = Network(ssid, changed.password)  # the name never changes here
        if self._save(changed, replacing=ssid):
            self.statusBar().showMessage(f"Checking the new password for “{ssid}”…")
            self.edit_button.setEnabled(False)
            self._password_checker.check(changed)

    def _on_password_checked(self, result: PasswordCheck, message: str) -> None:
        self.statusBar().showMessage(message, 8000)
        self._update_buttons()
        if result is PasswordCheck.FAILED:
            QMessageBox.warning(self, "Password didn't work", message)
        else:
            QMessageBox.information(self, "Password saved", message)

    def remove_selected(self) -> None:
        ssid = self.selected_ssid()
        if not ssid:
            return
        answer = QMessageBox.question(self, "Remove network", f"Remove “{ssid}” and its saved password?")
        if answer == QMessageBox.Yes:
            self.store.remove(ssid)
            self.refresh_saved()
            self.statusBar().showMessage(f"Removed “{ssid}”.", 4000)

    def move_selected(self, offset: int) -> None:
        ssid = self.selected_ssid()
        if ssid:
            self.store.move(ssid, offset)
            self.refresh_saved(select=ssid)

    # ----------------------------------------------------------- nearby list
    def refresh_nearby(self) -> None:
        self.nearby_list.clear()
        self.nearby_list.addItem("📡  Looking around…")
        self._nearby_loader.load()

    def _show_nearby(self, networks: list[VisibleNetwork]) -> None:
        self.nearby_list.clear()
        strongest: dict[str, VisibleNetwork] = {}
        for network in networks:
            if network.signal >= getattr(strongest.get(network.ssid), "signal", -1):
                strongest[network.ssid] = network
        self._signals = {ssid: n.signal for ssid, n in strongest.items()}
        self.refresh_saved(select=self.selected_ssid())
        if not strongest:
            self.nearby_list.addItem("🙈  No networks found. Is Wi-Fi turned on?")
            return
        muted = QBrush(self.palette().placeholderText().color())
        # Reachable networks first (strongest on top); 0% leftovers last, greyed out.
        for network in sorted(strongest.values(), key=lambda n: (n.signal < MIN_SIGNAL_PERCENT, -n.signal, n.ssid.lower())):
            saved = "  ✓ saved" if network.ssid in self.store else ""
            lock = "🔓 " if network.authentication == "Open" else "🔒 "
            item = QListWidgetItem(f"{lock}{network.ssid}     {signal_words(network.signal)}{saved}")
            item.setData(Qt.UserRole, network.ssid)
            item.setToolTip(f"{network.authentication}, signal {network.signal}%")
            if network.signal < MIN_SIGNAL_PERCENT:
                item.setForeground(muted)
                item.setToolTip("Out of range: Windows still remembers it, but it can't be reached from here.")
            self.nearby_list.addItem(item)

    def _save_nearby(self, item: QListWidgetItem) -> None:
        ssid = item.data(Qt.UserRole)
        if ssid and ssid not in self.store:
            self.add_network(ssid_hint=ssid)

    # ----------------------------------------------------------------- about
    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About Wi-Bye",
            f"<h3>Wi-Bye {__version__}</h3>"
            "<p>Keeps you online in places with many unstable networks: save the networks around you, "
            "order them by priority, and Wi-Bye connects to the best one in range whenever you drop offline.</p>"
            "<p>Passwords are kept in Windows Credential Manager, never in plain text.</p>"
            "<p><b>Keyboard:</b> Ctrl+N add · Enter change password · Del remove · Alt+↑/↓ priority · "
            "Ctrl+Space start/stop · F5 rescan · F1 about</p>"
            f'<p><a href="{REPO_URL}">Source code on GitHub</a> · Apache 2.0 license</p>',
        )

    # ------------------------------------------------------------- scanning
    def _on_toggle(self, on: bool) -> None:
        if on and not self.store.ssids():
            QMessageBox.information(self, "No saved networks", "Add at least one network first, and Wi-Bye will take it from there.")
            self.toggle_button.setChecked(False)
            return
        self.toggle_button.setText("Pause auto-connect" if on else "Keep me online")
        if on:
            self.scanner.start()
        else:
            self.scanner.stop()

    def _on_status(self, status: Status) -> None:
        self.status_chip.setText(STATE_LABELS[status.state])
        self.status_chip.setStyleSheet(f"background: {STATE_COLORS[status.state.value]};")
        self.status_face.setText(STATE_FACES[status.state])
        self.status_headline.setText(_headline(status))
        self.status_text.setText(status.message)
        tint = STATE_TINTS["dark" if is_dark() else "light"][status.state.value]
        self.hero.setStyleSheet(f"QFrame#hero {{ background: {tint}; border: 1px solid {STATE_COLORS[status.state.value]}55; }}")
        if status.state is State.ONLINE and status.ssid != self._last_online_ssid:
            self.tray.showMessage("Wi-Bye", status.message, QSystemTrayIcon.Information, 3000)
        self._last_online_ssid = status.ssid if status.state is State.ONLINE else None

    def closeEvent(self, event) -> None:
        if self.scanner.running:
            self.scanner.stop()
        self.tray.hide()
        super().closeEvent(event)
