"""Webinterface: Musik-Freigabe einrichten (einhängen über den sudo-Helfer aus musik_einrichten.sh).

Das Passwort geht nur über stdin an den Helfer, der es in /etc/assistent/musik-zugang (nur root) ablegt.
Es landet weder in config.yaml noch in der .env noch im Log und wird nie an den Browser zurückgegeben.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable

HELFER = "/usr/local/sbin/assistent-musik-einhaengen"
# Wie im Helfer: keine Zeichen, die in einer systemd-Unit oder der Shell etwas bedeuten
_FREIGABE = re.compile(r"^//[A-Za-z0-9._-]+(/[^/%$`\"\\;|&<>*?']+)+$")
_BENUTZER = re.compile(r"^[A-Za-z0-9._@-]*$")
_OPTIONEN = re.compile(r"^[A-Za-z0-9=.,_-]*$")


def mit_eingabe(befehl: list[str], eingabe: str, timeout: float = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(befehl, input=eingabe, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def freigabe_normalisieren(text: str) -> str:
    r"""'\\192.168.100.250\public\Musik\' → '//192.168.100.250/public/Musik'; smb://… geht auch."""
    t = str(text or "").strip().replace("\\", "/")
    if t.lower().startswith("smb:"):
        t = t[4:]
    t = "//" + t.lstrip("/") if t else ""
    return t.rstrip("/")


def pruefen(freigabe: str, benutzer: str, optionen: str) -> str | None:
    """Fehlertext oder None."""
    if not _FREIGABE.match(freigabe):
        return "Freigabe bitte so angeben: \\\\server\\freigabe\\ordner (oder //server/freigabe/ordner)."
    if not _BENUTZER.match(benutzer):
        return "Der Benutzername enthält unerlaubte Zeichen."
    if not _OPTIONEN.match(optionen):
        return "Die Optionen enthalten unerlaubte Zeichen."
    return None


class Musikquelle:
    def __init__(self, run: Callable, eingabe_run: Callable = mit_eingabe, helfer: str = HELFER,
                 mpv_da: Callable[[], bool] = lambda: shutil.which("mpv") is not None):
        self.run = run
        self.eingabe_run = eingabe_run
        self.helfer = helfer
        self._mpv_da = mpv_da

    def eingerichtet(self) -> dict:
        """Hat Ben musik_einrichten.sh schon laufen lassen?"""
        return {"helfer": Path(self.helfer).exists(), "mpv": self._mpv_da()}

    def status(self) -> dict:
        if not Path(self.helfer).exists():
            return {"ok": False, "text": "Noch nicht eingerichtet: auf dem Pi einmal bash musik_einrichten.sh ausführen."}
        rc, aus = self.run(["sudo", "-n", self.helfer, "status"], 30)
        return {"ok": rc == 0, "text": aus.strip()[-600:]}

    def einhaengen(self, freigabe: str, benutzer: str, passwort: str, optionen: str = "") -> dict:
        if not Path(self.helfer).exists():
            return {"fehler": "Erst auf dem Pi einmal ausführen: bash musik_einrichten.sh "
                              "(installiert mpv, cifs-utils und den Einhäng-Helfer)."}
        if "\n" in passwort or "\r" in passwort or len(passwort) > 200:
            return {"fehler": "Ungültiges Passwort."}
        rc, aus = self.eingabe_run(["sudo", "-n", self.helfer, "einhaengen", freigabe, benutzer, optionen],
                                   passwort + "\n", 60)
        text = aus.strip()[-800:]
        if rc != 0:
            return {"fehler": _fehler_erklaeren(text) or "Einhängen fehlgeschlagen.", "ausgabe": text}
        return {"ok": True, "text": text}

    def aushaengen(self) -> dict:
        if not Path(self.helfer).exists():
            return {"ok": True}
        rc, aus = self.run(["sudo", "-n", self.helfer, "aushaengen"], 30)
        return {"ok": rc == 0, "text": aus.strip()[-300:]}


def _fehler_erklaeren(text: str) -> str:
    """mount.cifs meldet Fehlernummern – in Worte fassen, was zu tun ist."""
    t = text.lower()
    if "error(13)" in t or "permission denied" in t:
        return "Zugriff verweigert: Benutzername oder Passwort falsch (oder kein Gastzugang erlaubt)."
    if "error(2)" in t or "no such file" in t:
        return "Freigabe oder Ordner gibt es auf dem Server nicht – Schreibweise prüfen."
    if "error(112)" in t or "host is down" in t or "error(113)" in t or "no route" in t:
        return "Der Server ist nicht erreichbar – ist das NAS an?"
    if "error(95)" in t or "operation not supported" in t:
        return "Der Server spricht eine alte SMB-Version: unter Optionen vers=1.0 eintragen."
    if "sudo" in t and ("password" in t or "passwort" in t):
        return "Keine Rechte: auf dem Pi einmal bash musik_einrichten.sh ausführen."
    if "fehler:" in t:
        return text.split("FEHLER:", 1)[-1].strip().splitlines()[0] if "FEHLER:" in text else ""
    return ""
