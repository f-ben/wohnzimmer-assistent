"""Audioausgabe über PipeWire wählen – mit nachgebautem pw-dump, wpctl und bluetoothctl."""
from __future__ import annotations

import json

import pytest

from assistent.audioweg import Audioweg
from assistent.config import STANDARD, _mischen

JABRA = "alsa_output.usb-GN_Netcom_A_S_Jabra_EVOLVE_65-00.analog-stereo"
HDMI = "alsa_output.platform-fef00700.hdmi.hdmi-stereo"
KUECHE = "AA:BB:CC:00:00:01"
JBL = "AA:BB:CC:00:00:02"
HANDY = "AA:BB:CC:00:00:09"


class FakeWelt:
    def __init__(self):
        self.aufrufe = []
        self.standard = JABRA
        self.verbunden = {HANDY}
        self.gepairt = {KUECHE: "Küchenbox", JBL: "JBL Flip 5", HANDY: "Bens iPhone"}
        self.in_der_naehe = {"AA:BB:CC:00:00:05": ("Neue Box", True), "AA:BB:CC:00:00:06": ("Fernseher", False)}
        self.ids = {JABRA: 50, HDMI: 51}

    def _knoten(self):
        knoten = [(JABRA, "Jabra EVOLVE 65 Analog Stereo", None), (HDMI, "Built-in Audio Digital Stereo (HDMI)", None)]
        for mac in sorted(self.verbunden):
            if mac == HANDY:
                continue
            name = "bluez_output." + mac.replace(":", "_") + ".1"
            self.ids.setdefault(name, 60 + len(self.ids))
            knoten.append((name, self.gepairt.get(mac, "Box"), mac))
        objs = [{"id": 31, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
                 "metadata": [{"subject": 0, "key": "default.audio.sink", "type": "Spa:String:JSON",
                               "value": {"name": self.standard}}]},
                {"id": 40, "type": "PipeWire:Interface:Node", "info": {"props": {
                    "media.class": "Audio/Source", "node.name": "alsa_input.usb-TASCAM"}}}]
        for name, titel, mac in knoten:
            props = {"media.class": "Audio/Sink", "node.name": name, "node.description": titel}
            if mac:
                props.update({"device.api": "bluez5", "api.bluez5.address": mac})
            objs.append({"id": self.ids[name], "type": "PipeWire:Interface:Node", "info": {"props": props}})
        return objs

    def __call__(self, befehl, timeout=10):
        self.aufrufe.append(befehl)
        if befehl == ["pw-dump"]:
            return 0, json.dumps(self._knoten())
        if befehl[:2] == ["wpctl", "set-default"]:
            ziel = int(befehl[2])
            self.standard = next(n for n, i in self.ids.items() if i == ziel)
            return 0, ""
        if befehl[0] == "bluetoothctl":
            a = [x for x in befehl[1:] if x not in ("--timeout",) and not x.isdigit()]
            if a[:1] == ["devices"]:
                alle = dict(self.gepairt)
                if "Paired" not in a:
                    alle.update({m: n for m, (n, _) in self.in_der_naehe.items()})
                return 0, "".join(f"Device {m} {n}\n" for m, n in alle.items())
            if a[0] == "info":
                m = a[1]
                if m in self.gepairt:
                    uuid = "0000110a-0000" if m == HANDY else "0000110b-0000"
                    return 0, (f"Device {m}\n\tPaired: yes\n\tConnected: {'yes' if m in self.verbunden else 'no'}\n"
                               f"\tUUID: Audio ({uuid}-1000-8000-00805f9b34fb)\n")
                name, box = self.in_der_naehe[m]
                return 0, f"Device {m}\n\tPaired: no\n\tIcon: {'audio-card' if box else 'video-display'}\n"
            if a[0] == "connect":
                if a[1] in self.gepairt and a[1] != JBL:      # die JBL ist aus
                    self.verbunden.add(a[1])
                    return 0, "Connection successful"
                return 1, "Failed to connect"
            if a[0] == "pair":
                self.gepairt[a[1]] = self.in_der_naehe.pop(a[1])[0]
                return 0, "Pairing successful"
            return 0, ""
        return 1, "?"


@pytest.fixture
def weg(tmp_path):
    cfg = _mischen(STANDARD, {"audio": {"system": "pipewire"}})
    cfg["daten_ordner"] = tmp_path
    welt = FakeWelt()
    return Audioweg(cfg, welt, schlafen=lambda s: None), welt


def test_ausgaben_und_standard(weg):
    w, welt = weg
    a = {x["name"]: x for x in w.ausgaben_pipewire()}
    assert set(a) == {JABRA, HDMI} and a[JABRA]["aktiv"] and a[JABRA]["typ"] == "lokal"


def test_uebersicht_kennt_gekoppelte_boxen_aber_nicht_das_handy(weg):
    w, _ = weg
    titel = {a["titel"]: a for a in w.uebersicht()["ausgaben"]}
    assert "Küchenbox" in titel and "JBL Flip 5" in titel and "Bens iPhone" not in titel
    assert not titel["Küchenbox"]["verbunden"]
    rollen = {g["name"]: g["rolle"] for g in w.bt_geraete()}
    assert rollen == {"Küchenbox": "box", "JBL Flip 5": "box", "Bens iPhone": "handy"}


def test_box_waehlen_verbindet_und_merkt(weg):
    w, welt = weg
    e = w.waehlen(mac=KUECHE)
    assert e == {"ausgabe": "Küchenbox", "typ": "bluetooth"}
    assert welt.standard.startswith("bluez_output.AA_BB_CC_00_00_01") and w.ist_bluetooth()
    assert w.gewaehlt() == {"typ": "bluetooth", "mac": KUECHE, "titel": "Küchenbox"}
    gew = [a for a in w.uebersicht()["ausgaben"] if a["gewaehlt"]]
    assert [a["titel"] for a in gew] == ["Küchenbox"]
    # zurück auf USB
    assert w.waehlen(name=JABRA)["typ"] == "lokal" and welt.standard == JABRA


def test_box_aus_gibt_fehler_und_aendert_nichts(weg):
    w, welt = weg
    assert "nicht verbinden" in w.waehlen(mac=JBL)["fehler"]
    assert welt.standard == JABRA and w.gewaehlt() == {}


def test_nach_namen(weg):
    w, _ = weg
    assert w.nach_namen("Küchenbox")["titel"] == "Küchenbox"
    assert w.nach_namen("spiel über die küche")["titel"] == "Küchenbox"
    assert w.nach_namen("die JBL")["titel"] == "JBL Flip 5"
    assert w.nach_namen("wieder über USB")["name"] == JABRA
    assert w.nach_namen("Wohnzimmerbox irgendwas") is None


def test_suchen_und_koppeln(weg):
    w, welt = weg
    gefunden = w.boxen_suchen(1)
    assert gefunden == [{"mac": "AA:BB:CC:00:00:05", "name": "Neue Box"}]   # Fernseher und Gekoppelte nicht
    e = w.box_koppeln("AA:BB:CC:00:00:05")
    assert e["ausgabe"] == "Neue Box" and ["bluetoothctl", "trust", "AA:BB:CC:00:00:05"] in welt.aufrufe
    assert "Ungültige" in w.box_koppeln("x; reboot")["fehler"]


def test_wachhund_verbindet_gewaehlte_box_wieder(weg):
    w, welt = weg
    w.waehlen(mac=KUECHE)
    welt.verbunden.discard(KUECHE)          # Box war aus …
    welt.standard = JABRA                    # … PipeWire ist auf USB zurückgefallen
    w.wachhund_schritt()                     # Box wieder an → verbinden
    w.wachhund_schritt()                     # und wieder als Ausgabe setzen
    assert welt.standard.startswith("bluez_output.AA_BB_CC_00_00_01")


def test_werkzeug_ausgabe_waehlen(tmp_path):
    from assistent.werkzeuge import Werkzeuge

    cfg = _mischen(STANDARD, {})
    cfg["daten_ordner"] = tmp_path
    assert "ausgabe_waehlen" not in [d["name"] for d in Werkzeuge(cfg, ansage=print).definitionen()]
    cfg["audio"]["system"] = "pipewire"
    wz = Werkzeuge(cfg, ansage=print)
    assert {"ausgabe_waehlen", "ausgaben_zeigen"} <= {d["name"] for d in wz.definitionen()}
    welt = FakeWelt()
    wz._audioweg = Audioweg(cfg, welt, schlafen=lambda s: None)
    assert json.loads(wz.ausfuehren("ausgabe_waehlen", {"wunsch": "Küchenbox"}))["ausgabe"] == "Küchenbox"
    assert wz.aktion_ausgefuehrt
    e = json.loads(wz.ausfuehren("ausgabe_waehlen", {"wunsch": "Garage"}))
    assert "Keine passende" in e["fehler"] and "Küchenbox" in e["verfuegbar"]
    z = json.loads(wz.ausfuehren("ausgaben_zeigen", {}))["ausgaben"]
    assert {"name": "Küchenbox", "aktiv": True, "erreichbar": True, "art": "Bluetooth-Box"} in z


def test_nachlauf_haengt_an_der_ausgabe():
    from assistent.__main__ import Assistent

    a = Assistent.__new__(Assistent)
    a.cfg = _mischen(STANDARD, {})

    class Weg:
        bt = False

        def ist_bluetooth(self):
            return self.bt

    a.audioweg = Weg()
    assert a._nachlauf() == 0.2
    a.audioweg.bt = True
    assert a._nachlauf() == 0.6


def _wz_mit_welt(tmp_path, welt):
    from assistent.werkzeuge import Werkzeuge

    cfg = _mischen(STANDARD, {"audio": {"system": "pipewire"}})
    cfg["daten_ordner"] = tmp_path
    gesagt = []
    wz = Werkzeuge(cfg, ansage=print, zwischendurch=gesagt.append)
    wz._audioweg = Audioweg(cfg, welt, schlafen=lambda s: None)
    return wz, gesagt


def test_box_per_sprache_koppeln(tmp_path):
    welt = FakeWelt()
    wz, gesagt = _wz_mit_welt(tmp_path, welt)
    assert "box_neu_koppeln" in {d["name"] for d in wz.definitionen()}
    e = json.loads(wz.ausfuehren("box_neu_koppeln", {}))
    assert e["ausgabe"] == "Neue Box" and "AA:BB:CC:00:00:05" in welt.gepairt
    assert welt.standard.startswith("bluez_output.AA_BB_CC_00_00_05")
    assert gesagt[0].startswith("Ich suche") and "Neue Box" in gesagt[1]
    assert wz.aktion_ausgefuehrt


def test_box_per_sprache_mehrere_und_rueckfrage(tmp_path):
    welt = FakeWelt()
    welt.in_der_naehe["AA:BB:CC:00:00:07"] = ("Soundcore Boom 2", True)
    wz, gesagt = _wz_mit_welt(tmp_path, welt)
    e = json.loads(wz.ausfuehren("box_neu_koppeln", {}))
    assert set(e["mehrere"]) == {"Neue Box", "Soundcore Boom 2"}
    scans = sum(1 for b in welt.aufrufe if "scan" in b)
    e = json.loads(wz.ausfuehren("box_neu_koppeln", {"name": "die Soundcore"}))
    assert e["ausgabe"] == "Soundcore Boom 2"
    assert sum(1 for b in welt.aufrufe if "scan" in b) == scans      # nicht nochmal gesucht


def test_box_per_sprache_bekannte_box_und_nichts_gefunden(tmp_path):
    welt = FakeWelt()
    welt.in_der_naehe = {}
    wz, gesagt = _wz_mit_welt(tmp_path, welt)
    assert json.loads(wz.ausfuehren("box_neu_koppeln", {"name": "Küchenbox"}))["ausgabe"] == "Küchenbox"
    assert not gesagt                                                  # bekannt → keine Suche
    e = json.loads(wz.ausfuehren("box_neu_koppeln", {}))
    assert "Keine Box" in e["fehler"]
