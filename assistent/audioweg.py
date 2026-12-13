"""Audioausgabe wählen, wenn PipeWire das Audiosystem ist (pipewire_einrichten.sh).

PipeWire mischt alles (Assistent + Musik vom Handy) und schickt es an die Standard-Ausgabe.
Hier wird diese Ausgabe gewählt: die USB-Soundkarte oder eine Bluetooth-Box. Die Wahl wird in
daten/ausgabe.json gemerkt; ist die Box aus, nimmt PipeWire von selbst die nächste Ausgabe, und
ein Wachhund verbindet die Box wieder, sobald sie erreichbar ist.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Callable

from .bt import MAC, _ausfuehren

log = logging.getLogger(__name__)

UUID_AUDIO_SINK = "0000110b"    # Gerät kann Ton empfangen → Box/Kopfhörer
UUID_AUDIO_SOURCE = "0000110a"  # Gerät kann Ton senden → Handy


def _woerter(text: str) -> set[str]:
    t = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return {w for w in re.split(r"[^a-z0-9]+", t) if len(w) > 1}


class Audioweg:
    def __init__(self, cfg: dict, ausfuehren: Callable | None = None, schlafen: Callable = time.sleep):
        self.cfg = cfg
        self._run = ausfuehren or _ausfuehren
        self._schlafen = schlafen
        self.datei = Path(cfg.get("daten_ordner", ".")) / "ausgabe.json"
        self._bt_cache = (0.0, False)

    # ------------------------------------------------------------ PipeWire lesen

    def _dump(self) -> list[dict]:
        rc, aus = self._run(["pw-dump"], 10)
        if rc != 0:
            return []
        try:
            daten = json.loads(aus)
        except ValueError:
            return []
        return daten if isinstance(daten, list) else []

    def _standard_name(self, dump: list[dict]) -> str:
        for o in dump:
            if o.get("type") == "PipeWire:Interface:Metadata" and (o.get("props") or {}).get("metadata.name") == "default":
                for m in o.get("metadata") or []:
                    if m.get("key") == "default.audio.sink":
                        wert = m.get("value")
                        if isinstance(wert, str):
                            try:
                                wert = json.loads(wert)
                            except ValueError:
                                return wert
                        return (wert or {}).get("name", "")
        return ""

    def ausgaben_pipewire(self) -> list[dict]:
        """Alle Audio-Ausgaben, die PipeWire gerade kennt (verbundene Boxen eingeschlossen)."""
        dump = self._dump()
        standard = self._standard_name(dump)
        liste = []
        for o in dump:
            if o.get("type") != "PipeWire:Interface:Node":
                continue
            p = (o.get("info") or {}).get("props") or {}
            if p.get("media.class") != "Audio/Sink":
                continue
            bt = p.get("device.api") == "bluez5" or str(p.get("node.name", "")).startswith("bluez_output")
            liste.append({
                "id": o.get("id"), "name": p.get("node.name", ""),
                "titel": p.get("node.description") or p.get("node.nick") or p.get("node.name", ""),
                "typ": "bluetooth" if bt else "lokal",
                "mac": p.get("api.bluez5.address") if bt else None,
                "aktiv": p.get("node.name") == standard,
            })
        return liste

    # ------------------------------------------------------------ Bluetooth-Geräte

    def _bt(self, *argumente: str, timeout: float = 15) -> tuple[int, str]:
        return self._run(["bluetoothctl", *argumente], timeout)

    def bt_geraete(self) -> list[dict]:
        """Gekoppelte Bluetooth-Geräte mit Rolle: 'box' (kann Ton empfangen) oder 'handy' (sendet Ton)."""
        rc, aus = self._bt("devices", "Paired")
        if rc != 0 or "Device" not in aus:
            rc, aus = self._bt("devices")
        liste = []
        for z in aus.splitlines():
            teile = z.strip().split(" ", 2)
            if len(teile) < 2 or teile[0] != "Device" or not MAC.match(teile[1]):
                continue
            _, info = self._bt("info", teile[1])
            if not re.search(r"^\s*Paired:\s*yes", info, re.MULTILINE):
                continue
            u = info.lower()
            rolle = "box" if UUID_AUDIO_SINK in u else "handy" if UUID_AUDIO_SOURCE in u else "anderes"
            liste.append({"mac": teile[1], "name": teile[2] if len(teile) > 2 else teile[1], "rolle": rolle,
                          "verbunden": re.search(r"^\s*Connected:\s*yes", info, re.MULTILINE) is not None})
        return liste

    def boxen_suchen(self, sekunden: int = 12) -> list[dict]:
        """Nach Boxen im Kopplungsmodus suchen (die Box muss blinken/koppelbereit sein)."""
        self._bt("power", "on")
        self._bt("--timeout", str(sekunden), "scan", "on", timeout=sekunden + 5)
        _, aus = self._bt("devices")
        gefunden = []
        for z in aus.splitlines():
            teile = z.strip().split(" ", 2)
            if len(teile) < 2 or teile[0] != "Device" or not MAC.match(teile[1]):
                continue
            _, info = self._bt("info", teile[1])
            if re.search(r"^\s*Paired:\s*yes", info, re.MULTILINE):
                continue
            u = info.lower()
            if UUID_AUDIO_SINK in u or re.search(r"Icon:\s*audio-(card|headset|headphones|speaker)", info):
                gefunden.append({"mac": teile[1], "name": teile[2] if len(teile) > 2 else teile[1]})
        return gefunden

    def box_koppeln(self, mac: str) -> dict:
        if not MAC.match(mac or ""):
            return {"fehler": f"Ungültige Adresse: {mac}"}
        rc, aus = self._bt("--timeout", "20", "pair", mac, timeout=25)
        if rc != 0 and "AlreadyExists" not in aus and "Already" not in aus:
            return {"fehler": "Koppeln fehlgeschlagen – ist die Box im Kopplungsmodus? " + " ".join(aus.split())[-160:]}
        self._bt("trust", mac)
        return self.waehlen(mac=mac)

    # ------------------------------------------------------------ Auswählen

    def gewaehlt(self) -> dict:
        try:
            return json.loads(self.datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _merken(self, wahl: dict):
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        self.datei.write_text(json.dumps(wahl, ensure_ascii=False), encoding="utf-8")

    def waehlen(self, mac: str | None = None, name: str | None = None) -> dict:
        """Ausgabe festlegen: eine Bluetooth-Box (mac) oder eine lokale Ausgabe (PipeWire-Name)."""
        if mac:
            if not MAC.match(mac):
                return {"fehler": f"Ungültige Adresse: {mac}"}
            knoten = self._box_verbinden(mac)
            if knoten is None:
                return {"fehler": self._diagnose(mac)}
            self._merken({"typ": "bluetooth", "mac": mac, "titel": knoten["titel"]})
        else:
            knoten = next((a for a in self.ausgaben_pipewire() if a["name"] == name), None)
            if knoten is None:
                return {"fehler": f"Ausgabe '{name}' gibt es nicht."}
            self._merken({"typ": "lokal", "name": knoten["name"], "titel": knoten["titel"]})
        rc, aus = self._run(["wpctl", "set-default", str(knoten["id"])], 10)
        if rc != 0:
            return {"fehler": f"Umschalten fehlgeschlagen: {aus.strip()[:200]}"}
        self._bt_cache = (0.0, False)
        log.info("Audioausgabe: %s", knoten["titel"])
        return {"ausgabe": knoten["titel"], "typ": knoten["typ"]}

    def _box_verbinden(self, mac: str) -> dict | None:
        def knoten():
            return next((a for a in self.ausgaben_pipewire() if (a.get("mac") or "").upper() == mac.upper()), None)
        k = knoten()
        if k:
            return k
        self._letzter_connect = self._bt("connect", mac, timeout=25)
        for _ in range(20):
            k = knoten()
            if k:
                return k
            self._schlafen(1)
        return None

    def _diagnose(self, mac: str) -> str:
        """Warum gibt es keine Ausgabe für die Box? Möglichst konkret sagen, woran es hängt."""
        _, info = self._bt("info", mac)
        def ja(feld):
            return re.search(rf"^\s*{feld}:\s*yes", info, re.MULTILINE) is not None
        rc, aus = getattr(self, "_letzter_connect", (1, ""))
        aus = " ".join(aus.split())[-160:]
        if not ja("Paired"):
            return "Die Box ist nicht gekoppelt. Box in den Kopplungsmodus bringen und 'Neue Box suchen' nochmal versuchen."
        if not ja("Connected"):
            return ("Die Box ist gekoppelt, lässt sich aber nicht verbinden. Ist sie gerade mit einem Handy verbunden? "
                    "Die meisten Boxen können nur eine Verbindung. Handy trennen und nochmal versuchen. "
                    f"(bluetoothctl: {aus or 'keine Antwort'})")
        if UUID_AUDIO_SINK not in info.lower():
            return "Die Box ist verbunden, meldet aber keinen Musik-Empfang (A2DP). Ist das wirklich ein Lautsprecher?"
        log.warning("Box %s verbunden, aber keine PipeWire-Ausgabe – WirePlumber-Bluetooth prüfen: "
                    "journalctl --user -u wireplumber", mac)
        return ("Die Box ist verbunden, aber PipeWire legt keine Ausgabe dafür an. Auf dem Pi prüfen: "
                "journalctl --user -u wireplumber -n 30")

    def uebersicht(self) -> dict:
        """Für Webinterface und Sprachbefehl: alles, wohin der Ton gehen kann."""
        pw = self.ausgaben_pipewire()
        wahl = self.gewaehlt()
        liste = [dict(a, verbunden=True) for a in pw]
        bekannte = {(a.get("mac") or "").upper() for a in pw}
        for g in self.bt_geraete():
            if g["rolle"] == "box" and g["mac"].upper() not in bekannte:
                liste.append({"id": None, "name": None, "titel": g["name"], "typ": "bluetooth", "mac": g["mac"],
                              "aktiv": False, "verbunden": False})
        for a in liste:
            a["gewaehlt"] = bool(wahl) and ((wahl.get("typ") == "bluetooth" and (a.get("mac") or "").upper()
                                             == wahl.get("mac", "").upper()) or
                                            (wahl.get("typ") == "lokal" and a.get("name") == wahl.get("name")))
        return {"ausgaben": liste, "gewaehlt": wahl}

    def nach_namen(self, wunsch: str) -> dict | None:
        """"Küchenbox", "die JBL", "über USB" → passende Ausgabe (None, wenn nichts passt)."""
        fuell = {"box", "lautsprecher", "ueber", "die", "den", "der", "dem", "auf", "spiel", "spiele", "musik", "ton"}
        ziel = _woerter(wunsch) - fuell
        beste, punkte = None, 0
        for a in self.uebersicht()["ausgaben"]:
            w = _woerter(a["titel"])
            w |= {"usb", "lokal", "hier", "eingebaut", "intern"} if a["typ"] == "lokal" else {"bluetooth"}
            treffer = 2 * len(ziel & w) + sum(1 for z in ziel for x in w if len(z) > 3 and z != x and (z in x or x in z))
            if treffer > punkte:
                beste, punkte = a, treffer
        return beste

    def ist_bluetooth(self) -> bool:
        """Geht der Ton gerade an eine BT-Box? (für den Halbduplex-Nachlauf; 5 s zwischengespeichert)"""
        zeit, wert = self._bt_cache
        if time.monotonic() - zeit < 5:
            return wert
        wert = any(a["aktiv"] and a["typ"] == "bluetooth" for a in self.ausgaben_pipewire())
        self._bt_cache = (time.monotonic(), wert)
        return wert

    # ------------------------------------------------------------ Wachhund

    def wachhund_schritt(self):
        """Gewählte Box verbinden, sobald sie da ist (PipeWire schaltet dann selbst auf sie zurück)."""
        wahl = self.gewaehlt()
        if wahl.get("typ") != "bluetooth":
            return
        mac = wahl.get("mac", "")
        pw = self.ausgaben_pipewire()
        knoten = next((a for a in pw if (a.get("mac") or "").upper() == mac.upper()), None)
        if knoten is None:
            self._bt("connect", mac, timeout=15)
        elif not knoten["aktiv"]:
            self._run(["wpctl", "set-default", str(knoten["id"])], 10)

    def wachhund(self, abstand: float = 30.0):
        while True:
            try:
                self.wachhund_schritt()
            except Exception:  # noqa: BLE001
                log.warning("Audioweg-Wachhund", exc_info=True)
            time.sleep(abstand)


def starten_falls_pipewire(cfg: dict) -> Audioweg | None:
    if cfg.get("audio", {}).get("system") != "pipewire":
        return None
    weg = Audioweg(cfg)
    threading.Thread(target=weg.wachhund, daemon=True, name="audioweg").start()
    return weg
