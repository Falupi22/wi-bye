import xml.etree.ElementTree as ET
from unittest.mock import patch

from wibye.wifi import PROFILE_NS, NetshWifi, build_profile_xml, parse_current_ssid, parse_visible_networks

NETWORKS_OUTPUT = """
Interface name : Wi-Fi
There are 3 networks currently visible.

SSID 1 : Cafe: Guest
    Network type            : Infrastructure
    Authentication          : WPA2-Personal
    Encryption              : CCMP
    BSSID 1                 : aa:bb:cc:dd:ee:01
         Signal             : 40%
    BSSID 2                 : aa:bb:cc:dd:ee:02
         Signal             : 81%

SSID 2 : Library
    Network type            : Infrastructure
    Authentication          : Open
    Encryption              : None
    BSSID 1                 : aa:bb:cc:dd:ee:03
         Signal             : 95%

SSID 3 :
    Authentication          : WPA2-Personal
"""

INTERFACES_OUTPUT = """
    Name                   : Wi-Fi
    State                  : connected
    SSID                   : Library
    BSSID                  : aa:bb:cc:dd:ee:03
"""


def test_parse_networks_keeps_colons_strongest_signal_and_skips_hidden():
    networks = parse_visible_networks(NETWORKS_OUTPUT)
    assert [(n.ssid, n.authentication, n.signal) for n in networks] == [
        ("Library", "Open", 95),
        ("Cafe: Guest", "WPA2-Personal", 81),
    ]


def test_parse_current_ssid():
    assert parse_current_ssid(INTERFACES_OUTPUT) == "Library"
    assert parse_current_ssid(INTERFACES_OUTPUT.replace("connected", "disconnected")) is None


# Spanish Windows: every label is translated ("Señal", "Autenticación", "Estado : conectado").
NETWORKS_OUTPUT_ES = """
Nombre de interfaz : Wi-Fi
Actualmente hay 2 redes visibles.

SSID 1 : Casa
    Tipo de red             : Infraestructura
    Autenticación           : WPA2-Personal
    Cifrado                 : CCMP
    BSSID 1                 : aa:bb:cc:dd:ee:01
         Señal             : 62%
         Tipo de radio         : 802.11ax
         Carga Bss:
             Estaciones conectadas:          3
             Uso del canal:          16 (6 %)
    BSSID 2                 : aa:bb:cc:dd:ee:02
         Señal             : 30%

SSID 2 : Biblioteca
    Tipo de red             : Infraestructura
    Autenticación           : Abierta
    Cifrado                 : Ninguno
    BSSID 1                 : aa:bb:cc:dd:ee:03
         Señal             : 40%
"""

INTERFACES_OUTPUT_ES = """
    Nombre                   : Wi-Fi
    Estado                  : conectado
    SSID                   : Casa
    AP BSSID               : aa:bb:cc:dd:ee:01
    Señal                           : 60%
"""


def test_parse_networks_in_another_windows_language():
    networks = parse_visible_networks(NETWORKS_OUTPUT_ES)
    assert [(n.ssid, n.authentication, n.signal) for n in networks] == [
        ("Casa", "WPA2-Personal", 62),
        ("Biblioteca", "Open", 40),
    ]


def test_parse_current_ssid_in_another_windows_language():
    assert parse_current_ssid(INTERFACES_OUTPUT_ES) == "Casa"
    assert parse_current_ssid(INTERFACES_OUTPUT_ES.replace("conectado", "desconectado")) is None
    assert parse_current_ssid(INTERFACES_OUTPUT_ES.replace("conectado", "autenticando")) is None


def test_parse_current_ssid_unknown_language_falls_back_to_ssid_presence():
    unknown = INTERFACES_OUTPUT_ES.replace("conectado", "bağlı")
    assert parse_current_ssid(unknown) == "Casa"
    assert parse_current_ssid(unknown.replace("SSID                   : Casa" + chr(10), "")) is None


def _field(xml: bytes, path: str) -> str:
    ns = {"p": PROFILE_NS}
    return ET.fromstring(xml).find(path, ns).text


def test_profile_escapes_hostile_values():
    hostile = '</name><evil/>&"'
    xml = build_profile_xml(hostile, 'pa<ss>&word"', "WPA2-Personal")
    assert _field(xml, "p:name") == hostile
    assert _field(xml, "p:MSM/p:security/p:sharedKey/p:keyMaterial") == 'pa<ss>&word"'
    assert b"<evil" not in xml


def test_profile_auth_mapping():
    assert _field(build_profile_xml("a", "password1", "WPA3-Personal"),
                  "p:MSM/p:security/p:authEncryption/p:authentication") == "WPA3SAE"
    open_xml = build_profile_xml("a", "", "WPA2-Personal")
    assert _field(open_xml, "p:MSM/p:security/p:authEncryption/p:authentication") == "open"
    assert b"sharedKey" not in open_xml


def test_commands_are_argument_lists_and_profile_is_cleaned_up():
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if "profile" in args:
            path = args[4].split("=", 1)[1]
            calls.append(("profile_existed", __import__("os").path.exists(path), path))

        class Result:
            stdout = b""
        return Result()

    with patch("wibye.wifi.subprocess.run", side_effect=fake_run):
        NetshWifi().connect('x" & calc.exe & "', "password1", "WPA2-Personal")

    add_args, add_kwargs = calls[0]
    assert add_args[:4] == ["netsh", "wlan", "add", "profile"]
    assert "shell" not in add_kwargs
    _, existed, path = calls[1]
    assert existed and not __import__("os").path.exists(path)
    connect_args, _ = calls[2]
    assert connect_args == ["netsh", "wlan", "connect", 'name=x" & calc.exe & "', 'ssid=x" & calc.exe & "']
