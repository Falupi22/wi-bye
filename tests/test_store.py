import json

import pytest

from wibye.store import KEYRING_SERVICE, Network, NetworkStore, validate


def test_passwords_never_touch_disk(store, tmp_path, vault):
    store.save(Network("Home", "supersecret"))
    on_disk = (tmp_path / "networks.json").read_text()
    assert "supersecret" not in on_disk
    assert vault.secrets[(KEYRING_SERVICE, "Home")] == "supersecret"


def test_round_trip_and_reload(store, tmp_path):
    store.save(Network("A", "password1"))
    store.save(Network("Open cafe"))
    reloaded = NetworkStore(tmp_path)
    assert reloaded.all() == [Network("A", "password1"), Network("Open cafe", "")]


def test_duplicate_is_rejected(store):
    store.save(Network("A", "password1"))
    with pytest.raises(ValueError, match="already saved"):
        store.save(Network("A", "password2"))


def test_rename_moves_secret_and_keeps_position(store, vault):
    store.save(Network("A", "password1"))
    store.save(Network("B", "password2"))
    store.save(Network("A2", "password3"), replacing="A")
    assert store.ssids() == ["A2", "B"]
    assert (KEYRING_SERVICE, "A") not in vault.secrets


def test_remove_deletes_secret(store, vault):
    store.save(Network("A", "password1"))
    store.remove("A")
    assert store.ssids() == [] and vault.secrets == {}


def test_move_changes_priority_and_clamps(store):
    for name in "ABC":
        store.save(Network(name, "password1"))
    store.move("C", -1)
    assert store.ssids() == ["A", "C", "B"]
    store.move("A", -5)
    assert store.ssids() == ["A", "C", "B"]


@pytest.mark.parametrize("ssid,password,ok", [
    ("Home", "12345678", True),
    ("Home", "", True),
    ("", "12345678", False),
    ("   ", "12345678", False),
    ("x" * 33, "12345678", False),
    ("Home", "short", False),
    ("Home", "p" * 64, False),
    ("bad\nname", "12345678", False),
])
def test_validate(ssid, password, ok):
    assert (validate(ssid, password) is None) is ok


def test_import_legacy_skips_invalid_and_duplicates(store, tmp_path):
    legacy = tmp_path / "old.json"
    legacy.write_text(json.dumps([
        {"ssid": "Cafe", "password": "hostal2023"},
        {"ssid": "Cafe", "password": "hostal2023"},
        {"ssid": "", "password": "whatever1"},
    ]))
    assert store.import_legacy(legacy) == 1
    assert store.all() == [Network("Cafe", "hostal2023")]


def test_corrupt_file_starts_empty(tmp_path, vault):
    (tmp_path / "networks.json").write_text("{not json")
    assert NetworkStore(tmp_path).ssids() == []
