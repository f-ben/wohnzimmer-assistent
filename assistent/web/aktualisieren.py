"""Update über das Webinterface: die ZIP von Claude hochladen statt scp + unzip.

Wie unzip -o, aber eigene Dateien bleiben garantiert unangetastet (config.yaml, .env, systemprompt.txt,
systemprompt_klein.txt, daten/, stimmen/, modelle/, .venv/) und nichts kann außerhalb des Projektordners landen."""
from __future__ import annotations

import io
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

PREFIX = "wohnzimmer-assistent/"
GESCHUETZT = {"config.yaml", ".env", "systemprompt.txt", "systemprompt_klein.txt"}
GESCHUETZTE_ORDNER = {"daten", "stimmen", "modelle", ".venv", ".git"}
MAX_GROESSE = 50 * 1024 * 1024


def einspielen(daten: bytes, basis: Path, run: Callable | None = None) -> dict:
    basis = Path(basis).resolve()
    try:
        z = zipfile.ZipFile(io.BytesIO(daten))
    except zipfile.BadZipFile:
        return {"fehler": "Das ist keine ZIP-Datei."}
    namen = z.namelist()
    if PREFIX + "assistent/__main__.py" not in namen:
        return {"fehler": "Das ist nicht das Paket wohnzimmer-assistent.zip."}
    if sum(i.file_size for i in z.infolist()) > MAX_GROESSE:
        return {"fehler": "Paket ist zu groß."}

    req_alt = _lesen(basis / "requirements.txt")
    geschrieben, uebersprungen = [], []
    for info in z.infolist():
        if info.is_dir() or not info.filename.startswith(PREFIX):
            continue
        rel = PurePosixPath(info.filename[len(PREFIX):])
        if not rel.parts or rel.is_absolute() or ".." in rel.parts or "__pycache__" in rel.parts:
            uebersprungen.append(str(rel))
            continue
        if str(rel) in GESCHUETZT or rel.parts[0] in GESCHUETZTE_ORDNER:
            uebersprungen.append(str(rel))
            continue
        ziel = (basis / Path(*rel.parts)).resolve()
        if basis not in ziel.parents:
            uebersprungen.append(str(rel))
            continue
        ziel.parent.mkdir(parents=True, exist_ok=True)
        tmp = ziel.with_name(ziel.name + ".neu")
        with z.open(info) as quelle, open(tmp, "wb") as aus:
            shutil.copyfileobj(quelle, aus)
        modus = (info.external_attr >> 16) & 0o777
        if modus & stat.S_IXUSR or rel.suffix == ".sh":
            tmp.chmod(0o755)
        tmp.replace(ziel)
        geschrieben.append(str(rel))

    ergebnis = {"dateien": len(geschrieben), "uebersprungen": sorted(set(uebersprungen))}
    if _lesen(basis / "requirements.txt") != req_alt and run is not None:
        pip = basis / ".venv" / "bin" / "pip"
        rc, aus = run([str(pip), "install", "-q", "-r", str(basis / "requirements.txt")], 900)
        ergebnis["pip"] = {"ok": rc == 0, "ausgabe": aus[-2000:]}
    return ergebnis


def _lesen(pfad: Path) -> str:
    try:
        return pfad.read_text(encoding="utf-8")
    except OSError:
        return ""
