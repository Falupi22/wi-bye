from wibye.scanner import AutoConnector, PasswordCheck, State, check_password, in_range
from wibye.store import Network
from wibye.wifi import VisibleNetwork


class FakeWifi:
    def __init__(self, visible, works_with=None, online=False, signals=None):
        self.visible = visible
        self.signals = signals or {}  # SSID -> percent; 70% unless given
        self.works_with = works_with
        self.online = online
        self.attempts = []

    def visible_networks(self):
        return [VisibleNetwork(ssid, signal=self.signals.get(ssid, 70)) for ssid in self.visible]

    def current_ssid(self):
        return self.attempts[-1] if self.attempts else "Already"

    def connect(self, ssid, password, authentication):
        self.attempts.append(ssid)
        self.online = ssid == self.works_with

    def is_online(self):
        return self.online

    def reconnect(self, ssid):
        self.attempts.append(ssid)


def make(wifi, saved, stop=False):
    reports = []
    connector = AutoConnector(wifi, lambda: [Network(s, "password1") for s in saved], reports.append, lambda _: stop)
    return connector, reports


def test_online_does_nothing():
    wifi = FakeWifi(["A"], online=True)
    connector, _ = make(wifi, ["A"])
    assert connector.tick().state is State.ONLINE
    assert wifi.attempts == []


def test_tries_in_priority_order_skipping_out_of_range():
    wifi = FakeWifi(["B", "C"], works_with="C")
    connector, reports = make(wifi, ["A", "B", "C"])
    status = connector.tick()
    assert wifi.attempts == ["B", "C"]
    assert (status.state, status.ssid) == (State.ONLINE, "C")
    assert [r.state for r in reports] == [State.CONNECTING, State.CONNECTING, State.ONLINE]


def test_nothing_in_range():
    connector, _ = make(FakeWifi(["Z"]), ["A"])
    assert connector.tick().state is State.SEARCHING


def test_all_fail():
    wifi = FakeWifi(["A", "B"])
    connector, _ = make(wifi, ["A", "B"])
    assert connector.tick().state is State.SEARCHING
    assert wifi.attempts == ["A", "B"]


def test_stop_request_aborts_remaining_attempts():
    wifi = FakeWifi(["A", "B"])
    connector, _ = make(wifi, ["A", "B"], stop=True)
    connector.tick()
    assert wifi.attempts == ["A"]


def test_reads_saved_networks_fresh_each_tick():
    saved = ["A"]
    wifi = FakeWifi(["A", "B"], works_with="B")
    connector = AutoConnector(wifi, lambda: [Network(s, "password1") for s in saved], lambda _: None, lambda _: False)
    connector.tick()
    saved.append("B")
    assert connector.tick().ssid == "B"


def test_check_password_out_of_range_does_not_touch_wifi():
    wifi = FakeWifi(visible=["Other"])
    result, message = check_password(wifi, Network("Home", "password1"), wait=lambda _: None)
    assert result is PasswordCheck.OUT_OF_RANGE and "isn't in range" in message
    assert wifi.attempts == []


def test_check_password_success_and_failure():
    ok = FakeWifi(visible=["Home"], works_with="Home")
    assert check_password(ok, Network("Home", "password1"), wait=lambda _: None)[0] is PasswordCheck.CONNECTED

    class NeverJoins(FakeWifi):
        def current_ssid(self):
            return "Already" if not self.attempts or self.attempts[-1] == "Already" else None

    bad = NeverJoins(visible=["Home"])
    result, message = check_password(bad, Network("Home", "password1"), wait=lambda _: None, timeout=3)
    assert result is PasswordCheck.FAILED and "back on “Already”" in message
    assert bad.attempts == ["Home", "Already"]  # tried the new password, then went back


def test_networks_at_zero_percent_are_never_tried():
    # At home, Windows still lists the café network at 0%: Wi-Bye must skip it and use the home network.
    wifi = FakeWifi(["Cafe", "Home"], works_with="Home", signals={"Cafe": 0, "Home": 60})
    connector, _ = make(wifi, ["Cafe", "Home"])
    assert connector.tick().state is State.ONLINE
    assert wifi.attempts == ["Home"]


def test_only_zero_percent_networks_means_none_in_range():
    wifi = FakeWifi(["Cafe"], signals={"Cafe": 0})
    connector, _ = make(wifi, ["Cafe"])
    status = connector.tick()
    assert status.state is State.SEARCHING and "in range" in status.message
    assert wifi.attempts == []


def test_password_check_treats_zero_percent_as_out_of_range():
    wifi = FakeWifi(["Cafe"], signals={"Cafe": 0})
    result, _ = check_password(wifi, Network("Cafe", "password1"), wait=lambda _: None, timeout=1)
    assert result is PasswordCheck.OUT_OF_RANGE and wifi.attempts == []


def test_in_range_keeps_the_strongest_entry_per_network():
    networks = [VisibleNetwork("A", signal=20), VisibleNetwork("A", signal=55), VisibleNetwork("B", signal=0)]
    assert {ssid: n.signal for ssid, n in in_range(networks).items()} == {"A": 55}
