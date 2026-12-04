from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QMessageBox

from wibye.scanner import State, Status
from wibye.store import Network
from wibye.ui.main_window import MainWindow
from wibye.ui.network_dialog import NetworkDialog
from wibye.wifi import VisibleNetwork


class ConnectingWifi:
    """Joins `good` only with the right password; starts on "Office"."""

    def __init__(self, good="Home", right_password="password2"):
        self.good, self.right_password, self.current, self.reconnected = good, right_password, "Office", None

    def visible_networks(self):
        return [VisibleNetwork("Home", "WPA2-Personal", 70)]

    def current_ssid(self):
        return self.current

    def connect(self, ssid, password, authentication):
        self.current = ssid if password == self.right_password else None

    def reconnect(self, ssid):
        self.reconnected = self.current = ssid

    def is_online(self):
        return self.current is not None


class IdleWifi:
    def visible_networks(self):
        return [VisibleNetwork("Cafe", "WPA2-Personal", 80)]

    def current_ssid(self):
        return None

    def connect(self, *args):
        pass

    def is_online(self):
        return False


def make_window(qtbot, store):
    window = MainWindow(store, IdleWifi())
    qtbot.addWidget(window)
    return window


def test_add_edit_remove_flow(qtbot, store, monkeypatch):
    window = make_window(qtbot, store)
    assert window.saved_empty.isVisibleTo(window)

    monkeypatch.setattr(window, "ask_network", lambda *a, **k: Network("Home", "password1"))
    window.add_network()
    assert store.ssids() == ["Home"]
    assert window.saved_list.count() == 1 and window.selected_ssid() == "Home"
    assert window.remove_button.isEnabled()

    monkeypatch.setattr(window, "ask_network", lambda *a, **k: Network("Home", "password2"))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    window.edit_selected()
    assert store.all() == [Network("Home", "password2")]

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    window.remove_selected()
    assert store.ssids() == [] and not window.remove_button.isEnabled()


def test_invalid_save_shows_warning_instead_of_crashing(qtbot, store, monkeypatch):
    window = make_window(qtbot, store)
    store.save(Network("Home", "password1"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a[2]))
    monkeypatch.setattr(window, "ask_network", lambda *a, **k: Network("Home", "password1"))
    window.add_network()
    assert warnings and "already saved" in warnings[0]


def test_nearby_list_loads_in_background(qtbot, store):
    window = make_window(qtbot, store)
    qtbot.waitUntil(lambda: window.nearby_list.count() == 1 and "Cafe" in window.nearby_list.item(0).text())


def test_cannot_start_without_networks(qtbot, store, monkeypatch):
    window = make_window(qtbot, store)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    window.toggle_button.setChecked(True)
    assert not window.toggle_button.isChecked() and not window.scanner.running


def test_status_updates_chip(qtbot, store):
    window = make_window(qtbot, store)
    window._on_status(Status(State.ONLINE, "Cafe", "Connected to Cafe."))
    assert window.status_chip.text() == "Online"
    assert window.status_text.text() == "Connected to Cafe."


def test_layout_is_responsive(qtbot, store):
    window = make_window(qtbot, store)
    window.resizeEvent(QResizeEvent(QSize(1000, 600), QSize(400, 600)))
    assert window.content.direction() == QBoxLayout.LeftToRight
    window.resizeEvent(QResizeEvent(QSize(420, 600), QSize(1000, 600)))
    assert window.content.direction() == QBoxLayout.TopToBottom


def test_dialog_validates_inline(qtbot):
    dialog = NetworkDialog()
    qtbot.addWidget(dialog)
    dialog.ssid.setCurrentText("Home")
    dialog.password.setText("short")
    dialog.accept()
    assert dialog.result() == 0 and "Password must be" in dialog.error.text()


def _change_password(qtbot, store, monkeypatch, new_password):
    wifi = ConnectingWifi()
    window = MainWindow(store, wifi)
    qtbot.addWidget(window)
    window._password_checker.wait = lambda _: None
    store.save(Network("Home", "password1"))
    window.refresh_saved(select="Home")
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: shown.append(("info", a[2])))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: shown.append(("warning", a[2])))
    monkeypatch.setattr(window, "ask_network", lambda *a, **k: Network("Renamed?", new_password))
    window.edit_selected()
    qtbot.waitUntil(lambda: len(shown) > 0, timeout=5000)
    return window, wifi, shown


def test_changing_password_reconnects_and_reports_success(qtbot, store, monkeypatch):
    window, wifi, shown = _change_password(qtbot, store, monkeypatch, "password2")
    assert store.all() == [Network("Home", "password2")]  # name can't change, even if a caller tries
    assert shown == [("info", "Connected to “Home” with the new password.")]
    assert wifi.current == "Home"


def test_wrong_new_password_reports_failure_and_restores_previous_network(qtbot, store, monkeypatch):
    window, wifi, shown = _change_password(qtbot, store, monkeypatch, "wrong-password")
    assert shown[0][0] == "warning" and "Check the password" in shown[0][1] and "back on “Office”" in shown[0][1]
    assert wifi.reconnected == "Office"


def test_edit_dialog_shows_the_name_read_only(qtbot):
    dialog = NetworkDialog(network=Network("Home", "password1"))
    qtbot.addWidget(dialog)
    assert dialog.ssid is None and dialog.windowTitle() == "Change password"
    dialog.password.setText("password9")
    assert dialog.value() == Network("Home", "password9")


def test_about_dialog(qtbot, store, monkeypatch):
    window = make_window(qtbot, store)
    shown = []
    monkeypatch.setattr(QMessageBox, "about", lambda *a: shown.append(a[2]))
    window.show_about()
    assert "Wi-Bye" in shown[0] and "Credential Manager" in shown[0] and "github.com/Falupi22/Wi-Bye" in shown[0]


class HomeWifi(IdleWifi):
    """At home: Windows still lists the café network, at 0%."""

    def visible_networks(self):
        return [VisibleNetwork("Cafe", "WPA2-Personal", 0), VisibleNetwork("Home", "WPA2-Personal", 82)]


def test_zero_percent_networks_are_shown_last_and_marked_out_of_range(qtbot, store):
    store.save(Network("Cafe", "password1"))
    store.save(Network("Home", "password1"))
    window = MainWindow(store, HomeWifi())
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.nearby_list.count() == 2 and "Home" in window.nearby_list.item(0).text())
    assert "Excellent · 82%" in window.nearby_list.item(0).text()
    assert "Cafe" in window.nearby_list.item(1).text() and "Out of range" in window.nearby_list.item(1).text()
    saved = [window.saved_list.item(i).text() for i in range(window.saved_list.count())]
    assert "not around" in saved[0] and "82%" in saved[1]
