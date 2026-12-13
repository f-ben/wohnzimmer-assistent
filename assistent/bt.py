"""Bluetooth-Empfänger: Das Gerät als Bluetooth-Lautsprecher fürs Handy.

Die Wiedergabe selbst macht bluealsa-aplay (eigener Dienst, siehe bt_empfaenger.sh). Hier steckt nur
die Steuerung: Kopplungsfenster öffnen, Geräte anzeigen/trennen/entfernen und die Musik am Handy per
AVRCP pausieren, solange der Assistent zuhört oder spricht.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

MAC = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


def _ausfuehren(befehl: list[str], timeout: float = 10.0) -> tuple[int, str]:
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


class Bluetooth:
    def __init__(self, cfg: dict | None = None, ausfuehren: Callable | None = None):
        c = (cfg or {}).get("bluetooth", {})
        self.kopplung_s = int(c.get("kopplung_s", 120))
        self.name = c.get("name", "Wohnzimmer-Assistent")
        self._run = ausfuehren or _ausfuehren
        self._fenster_bis = 0.0
        self._lock = threading.Lock()
        self._pausiert: list[str] = []

    # ------------------------------------------------------------ Grundlagen

    def _ctl(self, *argumente: str, timeout: float = 10.0) -> tuple[int, str]:
        return self._run(["bluetoothctl", *argumente], timeout)

    def verfuegbar(self) -> bool:
        if self._run is _ausfuehren and not shutil.which("bluetoothctl"):
            return False
        rc, aus = self._ctl("show")
        return rc == 0 and "Controller" in aus

    @property
    def kopplung_aktiv(self) -> bool:
        return time.monotonic() < self._fenster_bis

    def restzeit_s(self) -> int:
        return max(0, int(self._fenster_bis - time.monotonic()))

    # ------------------------------------------------------------ Kopplung

    def kopplung_starten(self, sekunden: int | None = None) -> dict:
        """Gerät für eine Weile sichtbar und koppelbar machen. Danach automatisch wieder zu."""
        if not self.verfuegbar():
            return {"fehler": "Bluetooth ist auf diesem Gerät nicht verfügbar."}
        dauer = int(sekunden or self.kopplung_s)
        for befehl in (["power", "on"], ["system-alias", self.name], ["pairable", "on"],
                       ["discoverable-timeout", str(dauer)], ["discoverable", "on"]):
            rc, aus = self._ctl(*befehl)
            if rc != 0 and befehl[0] in ("power", "discoverable", "pairable"):
                return {"fehler": f"bluetoothctl {' '.join(befehl)}: {aus.strip()[:200]}"}
        with self._lock:
            neu = not self.kopplung_aktiv
            self._fenster_bis = time.monotonic() + dauer
        if neu:
            threading.Thread(target=self._fenster_beobachten, daemon=True, name="bt-kopplung").start()
        log.info("Bluetooth-Kopplung offen für %d s als '%s'", dauer, self.name)
        return {"sichtbar_als": self.name, "sekunden": dauer}

    def _fenster_beobachten(self):
        # Neu gekoppelte Geräte sofort vertrauen, damit sie sich später ohne Fenster wieder verbinden
        while self.kopplung_aktiv:
            self._neue_vertrauen()
            time.sleep(3)
        self._neue_vertrauen()
        self.kopplung_beenden()

    def _neue_vertrauen(self):
        for g in self.geraete():
            if g["gekoppelt"] and not g["vertraut"]:
                self._ctl("trust", g["mac"])
                log.info("Bluetooth: %s (%s) gekoppelt und vertraut", g["name"], g["mac"])

    def kopplung_beenden(self) -> dict:
        with self._lock:
            self._fenster_bis = 0.0
        self._ctl("discoverable", "off")
        self._ctl("pairable", "off")
        return {"kopplung": "beendet"}

    # ------------------------------------------------------------ Geräte

    def geraete(self) -> list[dict]:
        rc, aus = self._ctl("devices")
        if rc != 0:
            return []
        liste = []
        for zeile in aus.splitlines():
            teile = zeile.strip().split(" ", 2)
            if len(teile) < 2 or teile[0] != "Device" or not MAC.match(teile[1]):
                continue
            mac, name = teile[1], (teile[2] if len(teile) > 2 else teile[1])
            _, info = self._ctl("info", mac)
            def ja(feld: str) -> bool:
                return re.search(rf"^\s*{feld}:\s*yes", info, re.MULTILINE) is not None
            liste.append({"mac": mac, "name": name, "gekoppelt": ja("Paired"), "vertraut": ja("Trusted"),
                          "verbunden": ja("Connected")})
        return liste

    def trennen(self, mac: str | None = None) -> dict:
        ziele = [mac] if mac else [g["mac"] for g in self.geraete() if g["verbunden"]]
        getrennt = []
        for m in ziele:
            if not MAC.match(m or ""):
                return {"fehler": f"Ungültige Adresse: {m}"}
            rc, _ = self._ctl("disconnect", m)
            if rc == 0:
                getrennt.append(m)
        return {"getrennt": getrennt}

    def entfernen(self, mac: str) -> dict:
        if not MAC.match(mac or ""):
            return {"fehler": f"Ungültige Adresse: {mac}"}
        rc, aus = self._ctl("remove", mac)
        return {"entfernt": mac} if rc == 0 else {"fehler": aus.strip()[:200]}

    # ------------------------------------------------------------ Musik am Handy steuern (AVRCP)

    def _player(self) -> list[str]:
        rc, aus = self._run(["busctl", "--system", "--list", "tree", "org.bluez"], 5)
        if rc != 0:
            return []
        return [z.strip() for z in aus.splitlines() if re.search(r"/dev_[0-9A-F_]+/player\d+$", z.strip())]

    def _status(self, pfad: str) -> str:
        rc, aus = self._run(["busctl", "--system", "get-property", "org.bluez", pfad,
                             "org.bluez.MediaPlayer1", "Status"], 5)
        m = re.search(r'"(\w+)"', aus) if rc == 0 else None
        return m.group(1) if m else ""

    def _befehl(self, pfad: str, methode: str) -> bool:
        rc, aus = self._run(["busctl", "--system", "call", "org.bluez", pfad, "org.bluez.MediaPlayer1", methode], 5)
        if rc != 0:
            log.warning("AVRCP %s auf %s fehlgeschlagen: %s", methode, pfad, aus.strip()[:200])
        return rc == 0

    def musik_pausieren(self) -> list[str]:
        """Läuft Musik vom Handy, pausieren und merken – musik_fortsetzen() startet sie wieder."""
        pausiert = []
        for p in self._player():
            if self._status(p) == "playing" and self._befehl(p, "Pause"):
                pausiert.append(p)
        if pausiert:
            log.info("Musik vom Handy pausiert")
        with self._lock:
            self._pausiert += [p for p in pausiert if p not in self._pausiert]
        return pausiert

    def musik_fortsetzen(self) -> list[str]:
        with self._lock:
            liste, self._pausiert = self._pausiert, []
        weiter = [p for p in liste if self._befehl(p, "Play")]
        if weiter:
            log.info("Musik vom Handy läuft weiter")
        return weiter
