"""WLAN über NetworkManager (nmcli): Netze suchen, verbinden mit Rückfall, Notfall-Hotspot."""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

HOTSPOT = "Assistent-Hotspot"
NMCLI = "/usr/bin/nmcli"


def _felder(zeile: str) -> list[str]:
    """nmcli -t trennt mit ':' und maskiert ':' in Werten als '\\:'."""
    return [f.replace("\\:", ":").replace("\\\\", "\\") for f in re.split(r"(?<!\\):", zeile)]


class Netz:
    def __init__(self, cfg_web: dict, run: Callable, schlafen: Callable = time.sleep):
        self.cfg = cfg_web
        self._run = run
        self._schlafen = schlafen
        self.vorgang: dict = {"status": "keiner"}
        self._lock = threading.Lock()
        self._beschaeftigt = False

    def nm(self, *argumente: str, timeout: float = 30.0) -> tuple[int, str]:
        return self._run(["sudo", "-n", NMCLI, *argumente], timeout)

    # ------------------------------------------------------------ Lesen

    def verbunden(self) -> bool:
        rc, aus = self.nm("-t", "-f", "STATE", "general", timeout=10)
        return rc == 0 and aus.strip().startswith("connected")

    def aktive(self) -> list[dict]:
        rc, aus = self.nm("-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active", timeout=10)
        if rc != 0:
            return []
        liste = []
        for z in aus.splitlines():
            f = _felder(z)
            if len(f) >= 3 and f[1] != "loopback":
                liste.append({"name": f[0], "typ": f[1], "geraet": f[2]})
        return liste

    def hotspot_aktiv(self) -> bool:
        return any(a["name"] == HOTSPOT for a in self.aktive())

    def zustand(self) -> dict:
        aktive = self.aktive()
        wlan = next((a for a in aktive if "wireless" in a["typ"] and a["name"] != HOTSPOT), None)
        signal = None
        if wlan:
            for n in self.netze(neu_suchen=False):
                if n["aktiv"]:
                    signal = n["signal"]
        return {"verbunden": self.verbunden(), "aktiv": aktive, "wlan": wlan["name"] if wlan else None,
                "signal": signal, "hotspot": any(a["name"] == HOTSPOT for a in aktive),
                "hotspot_ssid": self.cfg.get("hotspot_ssid"), "vorgang": self.vorgang}

    def netze(self, neu_suchen: bool = True) -> list[dict]:
        rc, aus = self.nm("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                          "--rescan", "yes" if neu_suchen else "no", timeout=30)
        if rc != 0:
            return []
        beste: dict[str, dict] = {}
        for z in aus.splitlines():
            f = _felder(z)
            if len(f) < 4 or not f[1]:
                continue
            n = {"ssid": f[1], "signal": int(f[2]) if f[2].isdigit() else 0, "sicherung": f[3] or "offen",
                 "aktiv": f[0].strip() == "*"}
            alt = beste.get(n["ssid"])
            if not alt or n["aktiv"] or (n["signal"] > alt["signal"] and not alt["aktiv"]):
                beste[n["ssid"]] = n
        return sorted(beste.values(), key=lambda n: (not n["aktiv"], -n["signal"]))

    # ------------------------------------------------------------ Verbinden (mit Rückfall)

    def verbinden_starten(self, ssid: str, passwort: str) -> dict:
        if not ssid or len(ssid) > 32 or "\n" in ssid or "\n" in passwort:
            return {"fehler": "Ungültiger Netzname"}
        if passwort and not 8 <= len(passwort) <= 63:
            return {"fehler": "WLAN-Passwörter haben 8 bis 63 Zeichen"}
        with self._lock:
            if self._beschaeftigt:
                return {"fehler": "Es läuft schon ein Verbindungsversuch"}
            self._beschaeftigt = True
        self.vorgang = {"status": "läuft", "ssid": ssid, "meldung": "Verbinde …"}
        threading.Thread(target=self._verbinden, args=(ssid, passwort), daemon=True).start()
        return self.vorgang

    def _verbinden(self, ssid: str, passwort: str):
        try:
            aktive = self.aktive()
            alt = next((a["name"] for a in aktive if "wireless" in a["typ"] and a["name"] != HOTSPOT), None)
            hotspot_war = any(a["name"] == HOTSPOT for a in aktive)
            _, profile = self.nm("-t", "-f", "NAME", "connection", "show", timeout=10)
            gab_es = ssid in [_felder(z)[0] for z in profile.splitlines()]
            if hotspot_war:
                self.nm("connection", "down", HOTSPOT)
            befehl = ["device", "wifi", "connect", ssid] + (["password", passwort] if passwort else []) + ["ifname", "wlan0"]
            rc, aus = self.nm(*befehl, timeout=60)
            ok = rc == 0
            for _ in range(15):
                if ok and self.verbunden():
                    break
                self._schlafen(2)
            else:
                ok = False
            if ok:
                self.vorgang = {"status": "ok", "ssid": ssid, "meldung": f"Verbunden mit {ssid}"}
                log.info("WLAN: verbunden mit %s", ssid)
                return
            meldung = " ".join(aus.split())[:300] or "keine Verbindung"
            if not gab_es:
                self.nm("connection", "delete", ssid)
            if alt and alt != ssid:
                self.nm("connection", "up", alt, timeout=60)
                meldung += f" – zurück zu {alt}"
            elif hotspot_war:
                self.hotspot_starten()
                meldung += " – Hotspot wieder an"
            self.vorgang = {"status": "fehler", "ssid": ssid, "meldung": meldung}
            log.warning("WLAN: Verbindung zu %s fehlgeschlagen: %s", ssid, meldung)
        finally:
            with self._lock:
                self._beschaeftigt = False

    # ------------------------------------------------------------ Hotspot

    def hotspot_starten(self) -> tuple[int, str]:
        pw = str(self.cfg.get("hotspot_passwort", ""))
        if len(pw) < 8:
            return 1, "hotspot_passwort braucht mindestens 8 Zeichen"
        log.warning("Kein Netz – starte Hotspot %s", self.cfg.get("hotspot_ssid"))
        return self.nm("device", "wifi", "hotspot", "ifname", "wlan0", "con-name", HOTSPOT,
                       "ssid", str(self.cfg.get("hotspot_ssid", "Assistent-Einrichtung")), "password", pw)

    def hotspot_stoppen(self) -> tuple[int, str]:
        return self.nm("connection", "down", HOTSPOT)

    def _clients(self) -> int:
        rc, aus = self._run(["sudo", "-n", "/usr/sbin/iw", "dev", "wlan0", "station", "dump"], 10)
        return aus.count("Station ") if rc == 0 else 0

    def wachhund_schritt(self, st: dict, jetzt: float):
        """Ein Durchlauf der Überwachung. st hält den Zustand zwischen den Durchläufen."""
        if not self.cfg.get("hotspot", True) or self._beschaeftigt:
            return
        if self.hotspot_aktiv():
            st["offline_seit"] = None
            st.setdefault("hotspot_seit", jetzt)
            # alle 10 min: ist das normale WLAN wieder da? (nur wenn niemand am Hotspot hängt)
            if jetzt - st["hotspot_seit"] > 600 and self._clients() == 0:
                self.hotspot_stoppen()
                for _ in range(12):
                    self._schlafen(5)
                    if self.verbunden():
                        log.info("WLAN wieder da – Hotspot bleibt aus")
                        st.pop("hotspot_seit", None)
                        return
                self.hotspot_starten()
                st["hotspot_seit"] = jetzt
            return
        st.pop("hotspot_seit", None)
        if self.verbunden():
            st["offline_seit"] = None
            return
        st["offline_seit"] = st.get("offline_seit") or jetzt
        if jetzt - st["offline_seit"] >= float(self.cfg.get("hotspot_nach_s", 180)):
            rc, aus = self.hotspot_starten()
            if rc == 0:
                st["hotspot_seit"] = jetzt
            else:
                log.warning("Hotspot ließ sich nicht starten: %s", aus.strip()[:200])
            st["offline_seit"] = None

    def wachhund(self, abstand: float = 15.0):
        st: dict = {}
        while True:
            try:
                self.wachhund_schritt(st, time.monotonic())
            except Exception:  # noqa: BLE001
                log.exception("WLAN-Wachhund")
            time.sleep(abstand)
