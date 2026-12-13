"""Wake Word und Stimme im Webinterface wählen – inklusive Herunterladen mit Fortschritt.

Bewusst ohne openwakeword/piper zu importieren: das Webinterface soll auf dem 1-GB-Pi klein bleiben.
Probehören läuft in einem eigenen kurzen Prozess (probe.py)."""
from __future__ import annotations

import importlib.util
import json
import logging
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
OWW = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
KATALOG_GUELTIG_S = 24 * 3600

# Fertige Wake Words von openWakeWord (englisch gesprochen, funktionieren aber auch mit deutschem Akzent)
WAKEWORDS = {
    "alexa": "Alexa",
    "hey_jarvis": "Hey Jarvis",
    "hey_mycroft": "Hey Mycroft",
    "hey_rhasspy": "Hey Rhasspy",
}
WW_DATEI = "{}_v0.1.onnx"
WW_BASIS = ["melspectrogram.onnx", "embedding_model.onnx"]

# Falls der Katalog nicht geladen werden kann (kein Internet): bekannte deutsche Stimmen, Größen in MB
STIMMEN_OFFLINE = {
    "de_DE-thorsten-low": 63, "de_DE-thorsten-medium": 63, "de_DE-thorsten-high": 114,
    "de_DE-thorsten_emotional-medium": 77, "de_DE-kerstin-low": 63, "de_DE-ramona-low": 63,
    "de_DE-eva_k-x_low": 20, "de_DE-karlsson-low": 63, "de_DE-pavoque-low": 63, "de_DE-mls-medium": 77,
}
QUALITAET = {"x_low": "sehr einfach", "low": "einfach", "medium": "mittel", "high": "hoch"}
STIMME_NAME = re.compile(r"^[a-z]{2,3}_[A-Z]{2}-[a-z0-9_]+-(x_low|low|medium|high)$")
EIGENES_WW = re.compile(r"^[A-Za-z0-9_\-]{1,40}\.onnx$")


def _pfad_stimme(stimme: str) -> str:
    """de_DE-thorsten-medium → de/de_DE/thorsten/medium/de_DE-thorsten-medium"""
    sprache, name, q = stimme.split("-")
    return f"{sprache.split('_')[0]}/{sprache}/{name}/{q}/{stimme}"


def _herunterladen(url: str, ziel: Path, fortschritt: Callable[[int, int], None], abbrechen: threading.Event,
                   oeffnen=urllib.request.urlopen):
    """Lädt url nach ziel (erst als .part, dann umbenannt). fortschritt(geladen, gesamt) nach jedem Block."""
    teil = ziel.with_name(ziel.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "wohnzimmer-assistent"})
    with oeffnen(req, timeout=30) as r, open(teil, "wb") as f:
        gesamt = int(r.headers.get("Content-Length") or 0)
        geladen = 0
        while True:
            if abbrechen.is_set():
                raise InterruptedError("abgebrochen")
            block = r.read(256 * 1024)
            if not block:
                break
            f.write(block)
            geladen += len(block)
            fortschritt(geladen, gesamt)
    if gesamt and geladen != gesamt:
        teil.unlink(missing_ok=True)
        raise IOError(f"unvollständig ({geladen} von {gesamt} Bytes)")
    teil.replace(ziel)


def yaml_wert_setzen(text: str, abschnitt: str, schluessel: str, wert) -> str:
    """Setzt abschnitt.schluessel in config.yaml-Text, ohne Kommentare und Reihenfolge anzufassen."""
    w = json.dumps(wert, ensure_ascii=False) if isinstance(wert, str) else repr(wert)
    zeilen = text.splitlines(keepends=True)
    kopf = next((i for i, z in enumerate(zeilen) if re.match(rf"^{re.escape(abschnitt)}:\s*(#.*)?$", z)), None)
    if kopf is None:
        if text and not text.endswith("\n"):
            text += "\n"
        return text + f"\n{abschnitt}:\n  {schluessel}: {w}\n"
    ende = next((i for i in range(kopf + 1, len(zeilen)) if zeilen[i].strip() and not zeilen[i][0].isspace()
                 and not zeilen[i].lstrip().startswith("#")), len(zeilen))
    muster = re.compile(rf"^(\s+){re.escape(schluessel)}:\s*(?:\"[^\"]*\"|'[^']*'|[^#\n]*?)(\s*#.*)?(\r?\n)?$")
    for i in range(kopf + 1, ende):
        m = muster.match(zeilen[i])
        if m:
            kommentar = m.group(2) or ""
            if kommentar and not kommentar.startswith((" ", "\t")):
                kommentar = " " + kommentar
            zeilen[i] = f"{m.group(1)}{schluessel}: {w}{kommentar}{m.group(3) or ''}"
            return "".join(zeilen)
    einrueckung = next((re.match(r"^(\s+)", zeilen[i]).group(1) for i in range(kopf + 1, ende)
                        if zeilen[i].strip() and not zeilen[i].lstrip().startswith("#")), "  ")
    zeilen.insert(kopf + 1, f"{einrueckung}{schluessel}: {w}\n")
    return "".join(zeilen)


class Modelle:
    def __init__(self, basis: Path, config_lesen: Callable[[], dict], config_speichern: Callable[[str], dict],
                 neustarten: Callable[[], tuple[int, str]], oeffnen=urllib.request.urlopen,
                 ww_ordner: Path | None = None, probe_lauf=None):
        self.basis = Path(basis)
        self.stimmen_ordner = self.basis / "stimmen"
        self.modelle_ordner = self.basis / "modelle"
        self._config_lesen = config_lesen        # → {"text": …}
        self._config_speichern = config_speichern
        self._neustarten = neustarten
        self._oeffnen = oeffnen
        self._ww_ordner = ww_ordner
        self._probe_lauf = probe_lauf or self._probe_subprozess
        self.auftrag: dict = {}
        self._abbrechen = threading.Event()
        self._lock = threading.Lock()

    # ------------------------------------------------------------ Aktuelle Einstellungen

    def _aktuell(self) -> dict:
        from ..config import STANDARD, _mischen, yaml_laden

        try:
            daten = yaml_laden(self._config_lesen()["text"], "config.yaml") or {}
        except Exception:  # noqa: BLE001
            daten = {}
        return _mischen(STANDARD, daten)

    @property
    def ww_ordner(self) -> Path | None:
        if self._ww_ordner is None:
            spec = importlib.util.find_spec("openwakeword")   # findet das Paket, ohne es zu laden
            if spec and spec.submodule_search_locations:
                self._ww_ordner = Path(list(spec.submodule_search_locations)[0]) / "resources" / "models"
        return self._ww_ordner

    # ------------------------------------------------------------ Wake Word

    def wakewords(self) -> dict:
        c = self._aktuell()["wakeword"]
        liste = []
        for wid, titel in WAKEWORDS.items():
            da = bool(self.ww_ordner and (self.ww_ordner / WW_DATEI.format(wid)).exists())
            liste.append({"id": wid, "titel": titel, "installiert": da, "eigen": False, "mb": 1})
        if self.modelle_ordner.exists():
            for p in sorted(self.modelle_ordner.glob("*.onnx")):
                liste.append({"id": str(p), "titel": p.stem.replace("_", " ").title() + " (eigenes Modell)",
                              "installiert": True, "eigen": True})
        aktiv = str(c.get("modell", ""))
        if aktiv and not any(x["id"] == aktiv for x in liste):
            liste.append({"id": aktiv, "titel": Path(aktiv).stem, "installiert": Path(aktiv).exists(), "eigen": True})
        return {"aktiv": aktiv, "schwelle": float(c.get("schwelle", 0.5)), "liste": liste}

    def wakeword_hochladen(self, dateiname: str, roh: bytes) -> dict:
        if not EIGENES_WW.match(dateiname or ""):
            return {"fehler": "Bitte eine .onnx-Datei mit einfachem Namen (z. B. hey_claude.onnx)."}
        if len(roh) < 1000:
            return {"fehler": "Die Datei ist leer oder kein Modell."}
        self.modelle_ordner.mkdir(parents=True, exist_ok=True)
        ziel = self.modelle_ordner / dateiname
        ziel.write_bytes(roh)
        return {"ok": True, "id": str(ziel), "hinweis": f"{dateiname} hochgeladen – jetzt auswählen und übernehmen."}

    # ------------------------------------------------------------ Stimmen

    def _katalog(self) -> tuple[dict, bool]:
        """voices.json von Hugging Face (einen Tag zwischengespeichert). Ohne Internet: eingebaute Liste."""
        cache = self.basis / "daten" / "piper_voices.json"
        try:
            if time.time() - cache.stat().st_mtime < KATALOG_GUELTIG_S:
                return json.loads(cache.read_text(encoding="utf-8")), True
        except (OSError, ValueError):
            pass
        try:
            req = urllib.request.Request(HF + "voices.json", headers={"User-Agent": "wohnzimmer-assistent"})
            with self._oeffnen(req, timeout=15) as r:
                daten = json.loads(r.read())
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(daten), encoding="utf-8")
            return daten, True
        except Exception as e:  # noqa: BLE001
            log.info("Stimmenkatalog nicht erreichbar: %s", e)
            try:
                return json.loads(cache.read_text(encoding="utf-8")), True
            except (OSError, ValueError):
                pass
        return {k: {"files": {f"{_pfad_stimme(k)}.onnx": {"size_bytes": mb * 1_000_000}}}
                for k, mb in STIMMEN_OFFLINE.items()}, False

    def stimmen(self, sprache: str = "de_") -> dict:
        katalog, online = self._katalog()
        aktiv = str(self._aktuell()["tts"]["stimme"])
        installiert = {p.name[:-5] for p in self.stimmen_ordner.glob("*.onnx")
                       if (self.stimmen_ordner / (p.name + ".json")).exists()} if self.stimmen_ordner.exists() else set()
        namen = {k for k in katalog if k.startswith(sprache) and STIMME_NAME.match(k)} | installiert | {aktiv}
        liste = []
        for k in sorted(namen):
            if not STIMME_NAME.match(k):
                continue
            _, name, q = k.split("-")
            info = katalog.get(k, {})
            groesse = sum(v.get("size_bytes", 0) for n, v in info.get("files", {}).items() if n.endswith(".onnx"))
            liste.append({"id": k, "titel": f"{name.replace('_', ' ').title()} ({QUALITAET.get(q, q)})",
                          "sprache": k.split("-")[0], "mb": round(groesse / 1e6) if groesse else None,
                          "sprecher": int(info.get("num_speakers", 1) or 1), "installiert": k in installiert})
        return {"aktiv": aktiv, "liste": liste, "online": online}

    # ------------------------------------------------------------ Herunterladen

    def fortschritt(self) -> dict:
        with self._lock:
            return dict(self.auftrag)

    def laden_starten(self, art: str, wid: str, anwenden: bool = False, schwelle: float | None = None) -> dict:
        if art == "stimme":
            if not STIMME_NAME.match(wid or ""):
                return {"fehler": "Unbekannte Stimme."}
            # Die große Datei zuerst, damit der Balken nicht nach der kleinen .json auf 100 % springt
            dateien = [(HF + _pfad_stimme(wid) + ".onnx", self.stimmen_ordner / f"{wid}.onnx"),
                       (HF + _pfad_stimme(wid) + ".onnx.json", self.stimmen_ordner / f"{wid}.onnx.json")]
        elif art == "wakeword":
            if wid not in WAKEWORDS:
                return {"fehler": "Nur die fertigen Wake Words lassen sich herunterladen."}
            if self.ww_ordner is None:
                return {"fehler": "openWakeWord ist nicht installiert."}
            namen = [n for n in WW_BASIS if not (self.ww_ordner / n).exists()] + [WW_DATEI.format(wid)]
            dateien = [(OWW + n, self.ww_ordner / n) for n in namen]
        else:
            return {"fehler": "unbekannte Art"}
        with self._lock:
            if self.auftrag and not self.auftrag.get("fertig"):
                return {"fehler": "Es läuft schon ein Download."}
            self.auftrag = {"art": art, "id": wid, "geladen": 0, "gesamt": 0, "fertig": False, "datei": ""}
        self._abbrechen.clear()
        threading.Thread(target=self._laden, args=(art, wid, dateien, anwenden, schwelle), daemon=True,
                         name="modell-download").start()
        return {"ok": True}

    def laden_abbrechen(self) -> dict:
        self._abbrechen.set()
        return {"ok": True}

    def _laden(self, art: str, wid: str, dateien: list, anwenden: bool, schwelle: float | None):
        erledigt = 0
        try:
            for url, ziel in dateien:
                ziel.parent.mkdir(parents=True, exist_ok=True)

                def melden(geladen, gesamt, _name=ziel.name):
                    with self._lock:
                        self.auftrag.update(datei=_name, geladen=erledigt + geladen,
                                            gesamt=max(self.auftrag["gesamt"], erledigt + gesamt))
                _herunterladen(url, ziel, melden, self._abbrechen, self._oeffnen)
                erledigt = self.auftrag["geladen"]
            ergebnis = {"hinweis": "Heruntergeladen."}
            if anwenden:
                ergebnis = self.anwenden(art, wid, schwelle)
        except InterruptedError:
            ergebnis = {"fehler": "Download abgebrochen."}
        except Exception as e:  # noqa: BLE001
            log.warning("Download %s fehlgeschlagen: %s", wid, e)
            ergebnis = {"fehler": f"Download fehlgeschlagen: {e}. Ist der Pi mit dem Internet verbunden?"}
        finally:
            for _, ziel in dateien:
                ziel.with_name(ziel.name + ".part").unlink(missing_ok=True)
        with self._lock:
            self.auftrag.update(fertig=True, **ergebnis)

    # ------------------------------------------------------------ Übernehmen

    def anwenden(self, art: str, wid: str, schwelle: float | None = None) -> dict:
        text = self._config_lesen()["text"]
        if art == "stimme":
            if not (self.stimmen_ordner / f"{wid}.onnx").exists():
                return {"fehler": "Die Stimme ist noch nicht heruntergeladen."}
            text = yaml_wert_setzen(text, "tts", "stimme", wid)
            name = wid
        elif art == "wakeword":
            erlaubt = {x["id"]: x for x in self.wakewords()["liste"]}
            if wid not in erlaubt:
                return {"fehler": "Unbekanntes Wake Word."}
            if not erlaubt[wid]["installiert"]:
                return {"fehler": "Das Wake Word ist noch nicht heruntergeladen."}
            text = yaml_wert_setzen(text, "wakeword", "modell", wid)
            if schwelle is not None:
                text = yaml_wert_setzen(text, "wakeword", "schwelle", round(min(0.95, max(0.1, float(schwelle))), 2))
            name = erlaubt[wid]["titel"]
        else:
            return {"fehler": "unbekannte Art"}
        e = self._config_speichern(text)
        if "fehler" in e:
            return e
        rc, aus = self._neustarten()
        if rc != 0:
            return {"fehler": f"Gespeichert, aber der Neustart ging nicht: {aus.strip()[:200]}"}
        return {"ok": True, "hinweis": f"{name} übernommen – der Assistent startet neu (etwa 30 Sekunden)."}

    # ------------------------------------------------------------ Probehören

    def probe(self, stimme: str, text: str) -> tuple[bytes | None, str]:
        if not STIMME_NAME.match(stimme or "") or not (self.stimmen_ordner / f"{stimme}.onnx").exists():
            return None, "Stimme nicht installiert."
        text = (text or "").strip()[:200] or "Hallo, so klinge ich. Was kann ich für dich tun?"
        return self._probe_lauf(stimme, text)

    def _probe_subprozess(self, stimme: str, text: str) -> tuple[bytes | None, str]:
        try:
            r = subprocess.run([sys.executable, "-m", "assistent.web.probe", str(self.stimmen_ordner), stimme],
                               input=text.encode(), capture_output=True, timeout=120, cwd=self.basis)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, str(e)
        if r.returncode != 0 or not r.stdout.startswith(b"RIFF"):
            return None, r.stderr.decode(errors="replace")[-300:]
        return r.stdout, ""
