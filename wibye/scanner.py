"""Background auto-connect loop."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Protocol

from PySide6.QtCore import QObject, Signal

from .store import Network
from .wifi import VisibleNetwork

CHECK_INTERVAL_SECONDS = 10
CONNECT_SETTLE_SECONDS = 5
PASSWORD_TEST_SECONDS = 15
# Windows keeps listing networks it saw a while ago, at 0% signal. Those are not really reachable
# (e.g. the café network while you're at home), so Wi-Bye never tries to join them.
MIN_SIGNAL_PERCENT = 1
IDLE_MESSAGE = "Turn it on and Wi-Bye will hop to the best saved network whenever you drop offline."


def in_range(networks: list[VisibleNetwork]) -> dict[str, VisibleNetwork]:
    """Networks that can actually be joined, by SSID (the strongest entry wins if an SSID repeats)."""
    reachable: dict[str, VisibleNetwork] = {}
    for network in networks:
        if network.signal >= MIN_SIGNAL_PERCENT and network.signal > getattr(reachable.get(network.ssid), "signal", -1):
            reachable[network.ssid] = network
    return reachable


class State(str, Enum):
    IDLE = "idle"
    ONLINE = "online"
    SEARCHING = "searching"
    CONNECTING = "connecting"


@dataclass(frozen=True)
class Status:
    state: State
    ssid: str | None = None
    message: str = ""


class WifiBackend(Protocol):
    def visible_networks(self) -> list[VisibleNetwork]: ...
    def current_ssid(self) -> str | None: ...
    def connect(self, ssid: str, password: str, authentication: str) -> None: ...
    def is_online(self) -> bool: ...
    def reconnect(self, ssid: str) -> None: ...


class AutoConnector:
    """One `tick()` = check connectivity, and if offline try saved networks in priority order."""

    def __init__(
        self,
        wifi: WifiBackend,
        saved_networks: Callable[[], list[Network]],
        report: Callable[[Status], None],
        wait: Callable[[float], bool],  # returns True when asked to stop
    ):
        self._wifi = wifi
        self._saved_networks = saved_networks
        self._report = report
        self._wait = wait

    def tick(self) -> Status:
        if self._wifi.is_online():
            status = Status(State.ONLINE, self._wifi.current_ssid(), "All good. Wi-Bye is keeping an eye on your connection.")
            self._report(status)
            return status

        visible = in_range(self._wifi.visible_networks())
        candidates = [n for n in self._saved_networks() if n.ssid in visible]
        if not candidates:
            status = Status(State.SEARCHING, None, "Offline, and none of your saved networks are in range. Wi-Bye keeps checking.")
            self._report(status)
            return status

        for network in candidates:
            self._report(Status(State.CONNECTING, network.ssid, f"Trying {network.ssid}…"))
            self._wifi.connect(network.ssid, network.password, visible[network.ssid].authentication)
            if self._wait(CONNECT_SETTLE_SECONDS):
                break
            if self._wifi.is_online():
                status = Status(State.ONLINE, network.ssid, f"Connected to {network.ssid}.")
                self._report(status)
                return status

        status = Status(State.SEARCHING, None, "Couldn't get online yet. Trying again in a few seconds.")
        self._report(status)
        return status


class PasswordCheck(str, Enum):
    CONNECTED = "connected"
    FAILED = "failed"
    OUT_OF_RANGE = "out_of_range"


def check_password(wifi: WifiBackend, network: Network, wait: Callable[[float], object] = time.sleep,
                  timeout: int = PASSWORD_TEST_SECONDS) -> tuple[PasswordCheck, str]:
    """Connect with a (new) password and report whether it worked.

    If it fails, the computer goes back to the network it was on, so a typo never leaves the user offline.
    """
    visible = in_range(wifi.visible_networks())
    if network.ssid not in visible:
        return PasswordCheck.OUT_OF_RANGE, f"Password saved. “{network.ssid}” isn't in range, so it couldn't be tested."

    previous = wifi.current_ssid()
    wifi.connect(network.ssid, network.password, visible[network.ssid].authentication)
    for _ in range(timeout):
        wait(1)
        if wifi.current_ssid() == network.ssid:
            return PasswordCheck.CONNECTED, f"Connected to “{network.ssid}” with the new password."

    if previous and previous != network.ssid:
        wifi.reconnect(previous)
    back = f" You're back on “{previous}”." if previous and previous != network.ssid else ""
    return PasswordCheck.FAILED, f"Couldn't connect to “{network.ssid}”. Check the password and try again.{back}"


class Scanner(QObject):
    """Runs AutoConnector on a worker thread and reports through a Qt signal (thread-safe)."""

    status_changed = Signal(object)  # Status

    def __init__(self, wifi: WifiBackend, saved_networks: Callable[[], list[Network]]):
        super().__init__()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._connector = AutoConnector(wifi, saved_networks, self.status_changed.emit, self._stop.wait)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="wibye-scanner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=CONNECT_SETTLE_SECONDS + 2)
        self._thread = None
        self.status_changed.emit(Status(State.IDLE, None, IDLE_MESSAGE))

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._connector.tick()
            except Exception as error:  # keep the loop alive; surface the problem to the user
                self.status_changed.emit(Status(State.SEARCHING, None, f"Wi-Fi error: {error}"))
            self._stop.wait(CHECK_INTERVAL_SECONDS)
