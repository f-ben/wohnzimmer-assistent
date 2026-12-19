"""Systembefehle fürs Webinterface: Status, Dienst, Logs. Alles über eine austauschbare ausfuehren-Funktion,
damit es sich ohne echten Pi testen lässt. Rechte über /etc/sudoers.d/assistent-web (web_einrichten.sh)."""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Callable

DIENST = "assistent"
# sudo protokolliert jeden Aufruf (der WLAN-Wächter fragt alle 15 s nmcli) – im Webinterface nur Rauschen
RAUSCHEN = re.compile(r" sudo\[\d+\]: | pam_unix\(sudo:session\)")


def rauschen(zeile: str) -> bool:
    return bool(RAUSCHEN.search(zeile))


# journalctl setzt Datum+Uhrzeit vor die Zeile, der Assistent schreibt seine Uhrzeit aber selbst dahinter –
# dann steht sie doppelt da. Nur dann den Journal-Zeitstempel weglassen (Zeilen anderer Programme behalten ihn).
DOPPELTE_ZEIT = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+(?:[+-]\d\d:?\d\d|Z)? (?=\S+ [^\s:]+(?:\[\d+\])?: \d\d:\d\d:\d\d )")


def zeit_entdoppeln(zeile: str) -> str:
    return DOPPELTE_ZEIT.sub("", zeile, count=1)


def ausfuehren(befehl: list[str], timeout: float = 20.0) -> tuple[int, str]:
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def _lesen(pfad: str) -> str:
    try:
        return Path(pfad).read_text()
    except OSError:
        return ""


class System:
    def __init__(self, basis: Path, run: Callable | None = None, proc: str = "/proc", sys_: str = "/sys"):
        self.basis = Path(basis)
        self._run = run or ausfuehren
        self.proc, self.sys = proc, sys_
        self._journal_sudo: bool | None = None

    def sudo(self, *befehl: str, timeout: float = 30.0) -> tuple[int, str]:
        return self._run(["sudo", "-n", *befehl], timeout)

    # ------------------------------------------------------------ Status

    def status(self) -> dict:
        mem = {}
        for z in _lesen(f"{self.proc}/meminfo").splitlines():
            teile = z.split()
            if len(teile) >= 2 and teile[0] in ("MemTotal:", "MemAvailable:", "SwapTotal:", "SwapFree:"):
                mem[teile[0][:-1]] = int(teile[1]) // 1024
        temp = _lesen(f"{self.sys}/class/thermal/thermal_zone0/temp").strip()
        uptime = _lesen(f"{self.proc}/uptime").split()
        try:
            last = [round(x, 2) for x in os.getloadavg()]
        except OSError:
            last = []
        platte = shutil.disk_usage(self.basis)
        _, dienst = self._run(["systemctl", "is-active", DIENST], 5)
        _, ips = self._run(["hostname", "-I"], 5)
        _, drossel = self._run(["vcgencmd", "get_throttled"], 5)
        return {
            "rechner": socket.gethostname(),
            "ip": [a for a in ips.split() if ":" not in a][:3],   # nur IPv4, IPv6 ist hier nur Ballast
            "dienst": dienst.strip() or "unbekannt",
            "laufzeit_s": int(float(uptime[0])) if uptime else None,
            "last": last,
            "kerne": os.cpu_count(),
            "ram_mb": mem.get("MemTotal"), "ram_frei_mb": mem.get("MemAvailable"),
            "swap_mb": mem.get("SwapTotal"), "swap_frei_mb": mem.get("SwapFree"),
            "temperatur_c": round(int(temp) / 1000, 1) if temp.isdigit() else None,
            "platte_frei_gb": round(platte.free / 1e9, 1), "platte_gb": round(platte.total / 1e9, 1),
            "gedrosselt": drossel.strip().split("=")[-1] if "throttled" in drossel else None,
            "zeit": time.time(),
        }

    # ------------------------------------------------------------ Dienste

    def dienst(self, aktion: str, dienst: str = DIENST) -> tuple[int, str]:
        if aktion not in ("start", "stop", "restart") or dienst not in (DIENST, "assistent-web"):
            return 1, "nicht erlaubt"
        return self.sudo("/usr/bin/systemctl", aktion, dienst)

    def neustarten(self) -> tuple[int, str]:
        return self.sudo("/usr/bin/systemctl", "reboot")

    # ------------------------------------------------------------ Logs

    def _journal_befehl(self, *argumente: str) -> list[str]:
        # Assistent und Webinterface zusammen: so steht im Log auch, was im Webinterface geändert wurde
        befehl = ["journalctl", "-u", DIENST, "-u", "assistent-web", "--no-pager", "-o", "short-iso", *argumente]
        return ["sudo", "-n", "/usr/bin/" + befehl[0], *befehl[1:]] if self._journal_sudo else befehl

    def logs(self, zeilen: int = 300) -> str:
        zeilen = max(10, min(int(zeilen), 5000))
        if self._journal_sudo is None:
            self._journal_sudo = False
            rc, aus = self._run(self._journal_befehl("-n", "1"), 10)
            if rc != 0 or "insufficient permissions" in aus or "Keine Journal" in aus:
                self._journal_sudo = True
        # Mehr holen und das sudo-Rauschen herausfiltern, damit trotzdem etwa so viele echte Zeilen kommen
        rc, aus = self._run(self._journal_befehl("-n", str(min(zeilen * 4, 20000))), 20)
        echte = [zeit_entdoppeln(z) for z in aus.splitlines() if not rauschen(z)]
        return "\n".join(echte[-zeilen:]) + ("\n" if echte else "")

    def logs_folgen(self) -> subprocess.Popen:
        if self._journal_sudo is None:
            self.logs(10)
        return subprocess.Popen(self._journal_befehl("-f", "-n", "0"), stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, bufsize=1)
