"""Saved networks: SSIDs (in priority order) on disk, passwords in the OS credential vault."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import keyring

KEYRING_SERVICE = "WiBye"
MAX_SSID_BYTES = 32  # 802.11 limit
MIN_WPA_PASSWORD, MAX_WPA_PASSWORD = 8, 63


@dataclass(frozen=True)
class Network:
    ssid: str
    password: str = ""

    @property
    def is_open(self) -> bool:
        return not self.password


def default_data_dir() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "WiBye"


def validate(ssid: str, password: str) -> str | None:
    """Return a human-readable error, or None when the input is valid."""
    if not ssid.strip():
        return "Network name can't be empty."
    if len(ssid.encode("utf-8")) > MAX_SSID_BYTES:
        return f"Network name must be at most {MAX_SSID_BYTES} bytes."
    if any(ch in ssid for ch in "\r\n\0"):
        return "Network name contains invalid characters."
    if password and not MIN_WPA_PASSWORD <= len(password) <= MAX_WPA_PASSWORD:
        return f"Password must be {MIN_WPA_PASSWORD}-{MAX_WPA_PASSWORD} characters (or empty for an open network)."
    return None


class NetworkStore:
    def __init__(self, data_dir: Path | None = None):
        self._file = (data_dir or default_data_dir()) / "networks.json"
        self._ssids: list[str] = self._read()

    # -- persistence -------------------------------------------------------
    def _read(self) -> list[str]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []
        return [s for s in data.get("ssids", []) if isinstance(s, str)]

    def _write(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ssids": self._ssids}, indent=2), encoding="utf-8")
        tmp.replace(self._file)  # atomic, never leaves a half-written file

    # -- queries -----------------------------------------------------------
    def all(self) -> list[Network]:
        return [Network(ssid, keyring.get_password(KEYRING_SERVICE, ssid) or "") for ssid in self._ssids]

    def ssids(self) -> list[str]:
        return list(self._ssids)

    def __contains__(self, ssid: str) -> bool:
        return ssid in self._ssids

    # -- mutations ---------------------------------------------------------
    def save(self, network: Network, replacing: str | None = None) -> None:
        """Add a network, or update one (optionally renaming it from `replacing`)."""
        error = validate(network.ssid, network.password)
        if error:
            raise ValueError(error)
        if network.ssid != replacing and network.ssid in self._ssids:
            raise ValueError(f"“{network.ssid}” is already saved.")

        if replacing is not None and replacing in self._ssids:
            index = self._ssids.index(replacing)
            self._ssids[index] = network.ssid
            if replacing != network.ssid:
                self._delete_secret(replacing)
        else:
            self._ssids.append(network.ssid)

        if network.password:
            keyring.set_password(KEYRING_SERVICE, network.ssid, network.password)
        else:
            self._delete_secret(network.ssid)
        self._write()

    def remove(self, ssid: str) -> None:
        if ssid in self._ssids:
            self._ssids.remove(ssid)
            self._delete_secret(ssid)
            self._write()

    def move(self, ssid: str, offset: int) -> None:
        """Change priority: negative offset moves the network up the list."""
        index = self._ssids.index(ssid)
        target = max(0, min(len(self._ssids) - 1, index + offset))
        self._ssids.insert(target, self._ssids.pop(index))
        self._write()

    def import_legacy(self, legacy_file: Path) -> int:
        """Import the plaintext networks.json of Wi-Bye 1.x. Returns how many were added."""
        try:
            entries = json.loads(legacy_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        added = 0
        for entry in entries if isinstance(entries, list) else []:
            ssid, password = str(entry.get("ssid", "")), str(entry.get("password", ""))
            if ssid in self._ssids or validate(ssid, password):
                continue
            self.save(Network(ssid, password))
            added += 1
        return added

    @staticmethod
    def _delete_secret(ssid: str) -> None:
        try:
            keyring.delete_password(KEYRING_SERVICE, ssid)
        except keyring.errors.PasswordDeleteError:
            pass
