"""Bluetooth-Empfänger mit nachgebautem bluetoothctl/busctl."""
from __future__ import annotations

import time

from assistent.bt import Bluetooth


class FakeBluez:
    def __init__(self):
        self.aufrufe: list[list[str]] = []
        self.geraete = {"AA:BB:CC:DD:EE:01": {"name": "Bens iPhone", "Paired": "yes", "Trusted": "no", "Connected": "yes"}}
        self.player = {"/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01/player0": "playing"}

    def __call__(self, befehl, timeout=10):
        self.aufrufe.append(befehl)
        if befehl[0] == "bluetoothctl":
            a = befehl[1:]
            if a == ["show"]:
                return 0, "Controller 00:11:22:33:44:55 claude [default]\n\tPowered: yes"
            if a == ["devices"]:
                return 0, "".join(f"Device {m} {g['name']}\n" for m, g in self.geraete.items()) + "Unsinn\n"
            if a[0] == "info":
                g = self.geraete[a[1]]
                return 0, f"Device {a[1]}\n\tName: {g['name']}\n" + "".join(f"\t{k}: {g[k]}\n" for k in ("Paired", "Trusted", "Connected"))
            if a[0] == "trust":
                self.geraete[a[1]]["Trusted"] = "yes"
            if a[0] == "disconnect":
                self.geraete[a[1]]["Connected"] = "no"
            if a[0] == "remove":
                self.geraete.pop(a[1])
            return 0, ""
        if befehl[:4] == ["busctl", "--system", "--list", "tree"]:
            return 0, "/\n/org\n/org/bluez\n/org/bluez/hci0\n" + "".join(p + "\n" for p in self.player)
        if befehl[:3] == ["busctl", "--system", "get-property"]:
            return 0, f's "{self.player[befehl[4]]}"'
        if befehl[:3] == ["busctl", "--system", "call"]:
            self.player[befehl[4]] = {"Pause": "paused", "Play": "playing"}[befehl[6]]
            return 0, ""
        return 1, "unbekannt"


def test_geraete_und_trennen_entfernen():
    f = FakeBluez()
    bt = Bluetooth({}, f)
    assert bt.verfuegbar()
    g = bt.geraete()
    assert g == [{"mac": "AA:BB:CC:DD:EE:01", "name": "Bens iPhone", "gekoppelt": True, "vertraut": False, "verbunden": True}]
    assert bt.trennen() == {"getrennt": ["AA:BB:CC:DD:EE:01"]}
    assert "fehler" in bt.entfernen("kaputt; rm -rf /")
    assert bt.entfernen("AA:BB:CC:DD:EE:01") == {"entfernt": "AA:BB:CC:DD:EE:01"}


def test_kopplungsfenster_vertraut_neue_und_schliesst():
    f = FakeBluez()
    bt = Bluetooth({"bluetooth": {"name": "Wohnzimmer"}}, f)
    e = bt.kopplung_starten(1)
    assert e == {"sichtbar_als": "Wohnzimmer", "sekunden": 1}
    assert ["bluetoothctl", "system-alias", "Wohnzimmer"] in f.aufrufe
    assert ["bluetoothctl", "discoverable", "on"] in f.aufrufe and bt.kopplung_aktiv
    ende = time.monotonic() + 6
    while time.monotonic() < ende and ["bluetoothctl", "pairable", "off"] not in f.aufrufe:
        time.sleep(0.05)
    assert ["bluetoothctl", "pairable", "off"] in f.aufrufe and ["bluetoothctl", "discoverable", "off"] in f.aufrufe
    assert f.geraete["AA:BB:CC:DD:EE:01"]["Trusted"] == "yes"
    assert not bt.kopplung_aktiv


def test_musik_pausieren_und_fortsetzen():
    f = FakeBluez()
    bt = Bluetooth({}, f)
    p = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01/player0"
    assert bt.musik_pausieren() == [p] and f.player[p] == "paused"
    assert bt.musik_pausieren() == []                 # läuft nichts mehr → nichts zu tun
    assert bt.musik_fortsetzen() == [p] and f.player[p] == "playing"
    assert bt.musik_fortsetzen() == []                 # nur fortsetzen, was wir selbst pausiert haben


def test_ohne_adapter():
    bt = Bluetooth({}, lambda befehl, timeout=10: (1, "No default controller available"))
    assert not bt.verfuegbar()
    assert "nicht verfügbar" in bt.kopplung_starten()["fehler"]
    assert bt.geraete() == [] and bt.musik_pausieren() == []


def test_werkzeuge_bluetooth(tmp_path):
    import json

    from assistent.config import STANDARD, _mischen
    from assistent.werkzeuge import Werkzeuge

    cfg = _mischen(STANDARD, {})
    cfg["daten_ordner"] = tmp_path
    assert "bluetooth_koppeln" not in [d["name"] for d in Werkzeuge(cfg, ansage=print).definitionen()]
    cfg["bluetooth"]["empfaenger"] = True
    w = Werkzeuge(cfg, ansage=print)
    assert {"bluetooth_koppeln", "bluetooth_geraete", "bluetooth_trennen"} <= {d["name"] for d in w.definitionen()}
    w._bt = Bluetooth(cfg, FakeBluez())
    e = json.loads(w.ausfuehren("bluetooth_koppeln", {}))
    assert e["sichtbar_als"] == "Wohnzimmer-Assistent" and "Handy" in e["hinweis"] and w.aktion_ausgefuehrt
    w._bt.kopplung_beenden()
    assert json.loads(w.ausfuehren("bluetooth_geraete", {}))["geraete"] == [{"name": "Bens iPhone", "verbunden": True}]
