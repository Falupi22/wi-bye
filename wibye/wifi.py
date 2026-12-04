"""Thin, injection-safe wrapper around Windows' `netsh wlan`."""

from __future__ import annotations

import re
import socket
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

PROFILE_NS = "http://www.microsoft.com/networking/WLAN/profile/v1"
ONLINE_PROBES = (("1.1.1.1", 53), ("8.8.8.8", 53))

# netsh "Authentication" value -> (profile authentication, profile encryption)
_AUTH_MAP = {
    "WPA3-Personal": ("WPA3SAE", "AES"),
    "WPA2-Personal": ("WPA2PSK", "AES"),
    "WPA-Personal": ("WPAPSK", "AES"),
    "Open": ("open", "none"),
}

_SSID_LINE = re.compile(r"^SSID \d+\s*:\s?(.*)$")
# netsh translates its labels ("Signal" is "Señal" on Spanish Windows), so fields are recognised by their values.
_PERCENT_VALUE = re.compile(r"^(\d{1,3})\s?%$")
_AUTH_VALUE = re.compile(r"^(WPA|WEP|OWE|Shared|802\.1X)", re.IGNORECASE)
_OPEN_WORDS = {"open", "abierta", "abierto", "ouvrir", "ouvert", "ouverte", "offen", "aperta", "aberta", "otwarte", "открытая", "פתוח"}
_CONNECTED_WORDS = {"connected", "conectado", "connecté", "verbunden", "connesso", "verbonden", "połączono", "подключено", "מחובר"}
_NOT_CONNECTED_WORDS = {
    "disconnected", "desconectado", "déconnecté", "getrennt", "disconnesso", "niet verbonden", "rozłączono", "отключено", "מנותק",
    "authenticating", "autenticando", "associating", "asociando", "discovering", "detectando",
}
_FIELD_LINE = re.compile(r"^\s*([^:]+?)\s*:\s?(.*)$")


@dataclass(frozen=True)
class VisibleNetwork:
    ssid: str
    authentication: str = "WPA2-Personal"
    signal: int = 0  # percent, strongest BSSID


def parse_visible_networks(output: str) -> list[VisibleNetwork]:
    """Parse `netsh wlan show networks mode=bssid` output."""
    found: dict[str, VisibleNetwork] = {}
    current: dict | None = None

    def flush():
        if current and current["ssid"]:
            previous = found.get(current["ssid"])
            if not previous or previous.signal < current["signal"]:
                found[current["ssid"]] = VisibleNetwork(**current)

    for line in output.splitlines():
        ssid_match = _SSID_LINE.match(line)
        if ssid_match:
            flush()
            current = {"ssid": ssid_match.group(1).strip(), "authentication": "WPA2-Personal", "signal": 0}
            continue
        field = _FIELD_LINE.match(line)
        if current is None or not field:
            continue
        value = field.group(2).strip()
        percent = _PERCENT_VALUE.match(value)
        if percent:  # the only percentage field of a network is its signal strength
            current["signal"] = max(current["signal"], min(int(percent.group(1)), 100))
        elif value.lower() in _OPEN_WORDS:
            current["authentication"] = "Open"
        elif _AUTH_VALUE.match(value):
            current["authentication"] = value
    flush()
    return sorted(found.values(), key=lambda n: n.signal, reverse=True)


def parse_current_ssid(output: str) -> str | None:
    """Parse `netsh wlan show interfaces` output for the connected SSID (any Windows display language)."""
    ssid = None
    state = None  # True connected, False known not-connected, None not recognised
    for line in output.splitlines():
        field = _FIELD_LINE.match(line)
        if not field:
            continue
        key, value = field.group(1), field.group(2).strip()
        if key == "SSID":  # never translated; "BSSID" / "AP BSSID" don't match
            ssid = value or None
        elif value.lower() in _CONNECTED_WORDS:
            state = True
        elif value.lower() in _NOT_CONNECTED_WORDS:
            state = False
    # Unknown language: netsh only lists an SSID while an interface is (being) connected.
    return ssid if state is not False else None


def build_profile_xml(ssid: str, password: str, authentication: str) -> bytes:
    """Build a WLAN profile. ElementTree escapes every value, so no XML injection."""
    auth, encryption = _AUTH_MAP.get(authentication, _AUTH_MAP["WPA2-Personal"])
    if not password:
        auth, encryption = _AUTH_MAP["Open"]

    ET.register_namespace("", PROFILE_NS)

    def sub(parent, tag, text=None):
        element = ET.SubElement(parent, f"{{{PROFILE_NS}}}{tag}")
        if text is not None:
            element.text = text
        return element

    root = ET.Element(f"{{{PROFILE_NS}}}WLANProfile")
    sub(root, "name", ssid)
    sub(sub(sub(root, "SSIDConfig"), "SSID"), "name", ssid)
    sub(root, "connectionType", "ESS")
    sub(root, "connectionMode", "manual")
    security = sub(sub(root, "MSM"), "security")
    auth_encryption = sub(security, "authEncryption")
    sub(auth_encryption, "authentication", auth)
    sub(auth_encryption, "encryption", encryption)
    sub(auth_encryption, "useOneX", "false")
    if password:
        shared_key = sub(security, "sharedKey")
        sub(shared_key, "keyType", "passPhrase")
        sub(shared_key, "protected", "false")
        sub(shared_key, "keyMaterial", password)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class NetshWifi:
    """Talks to the Wi-Fi adapter. Every command is an argument list: nothing reaches a shell."""

    def _run(self, *args: str) -> str:
        result = subprocess.run(
            ["netsh", "wlan", *args],
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
        encoding = "oem" if sys.platform == "win32" else "utf-8"
        return result.stdout.decode(encoding, errors="replace")

    def visible_networks(self) -> list[VisibleNetwork]:
        return parse_visible_networks(self._run("show", "networks", "mode=bssid"))

    def current_ssid(self) -> str | None:
        return parse_current_ssid(self._run("show", "interfaces"))

    def connect(self, ssid: str, password: str, authentication: str) -> None:
        # The profile holds the password, so it lives only briefly in a private temp dir.
        with tempfile.TemporaryDirectory(prefix="wibye-") as tmp:
            profile = Path(tmp) / "profile.xml"
            profile.write_bytes(build_profile_xml(ssid, password, authentication))
            self._run("add", "profile", f"filename={profile}", "user=current")
        self._run("connect", f"name={ssid}", f"ssid={ssid}")

    def reconnect(self, ssid: str) -> None:
        """Rejoin a network Windows already has a profile for (used to undo a failed password test)."""
        self._run("connect", f"name={ssid}", f"ssid={ssid}")

    @staticmethod
    def is_online(timeout: float = 3.0) -> bool:
        for host, port in ONLINE_PROBES:
            try:
                with socket.create_connection((host, port), timeout=timeout):
                    return True
            except OSError:
                continue
        return False
