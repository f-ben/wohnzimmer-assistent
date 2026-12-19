"""Schnellzugriff: die Kacheln der Handy-App (app.befehle) im Webinterface bearbeiten.

Gespeichert wird nur der Block `befehle:` im Abschnitt `app:` von config.yaml – Kommentare und alles andere bleiben
stehen. „Standard“ heißt: der Block fehlt, dann gelten die Kacheln aus assistent/config.py."""
from __future__ import annotations

import json
import re

SYMBOLE = ["licht", "mond", "timer", "wetter", "sonne", "musik", "einkauf"]
GERAET = re.compile(r"^(light|switch)\.[a-z0-9_]{1,100}$")
HOECHSTENS = 24
FELDER = ("titel", "satz", "entity", "symbol")


def pruefen(liste) -> tuple[list[dict], list[str]]:
    """→ (bereinigte Kacheln, Fehler). Jede Kachel braucht einen Titel und einen Satz oder ein Gerät."""
    if not isinstance(liste, list):
        return [], ["Liste der Kacheln erwartet."]
    if len(liste) > HOECHSTENS:
        return [], [f"Höchstens {HOECHSTENS} Kacheln."]
    aus, fehler, titel_gesehen = [], [], set()
    for i, b in enumerate(liste, 1):
        if not isinstance(b, dict):
            fehler.append(f"Kachel {i}: ungültig.")
            continue
        titel = " ".join(str(b.get("titel", "") or "").split())
        satz = " ".join(str(b.get("satz", "") or "").split())
        entity = str(b.get("entity", "") or "").strip().lower()
        symbol = str(b.get("symbol", "") or "").strip().lower()
        name = f"Kachel {i}" + (f" („{titel}“)" if titel else "")
        if not titel:
            fehler.append(f"{name}: Titel fehlt.")
        elif len(titel) > 40:
            fehler.append(f"{name}: Titel höchstens 40 Zeichen.")
        elif titel.lower() in titel_gesehen:
            fehler.append(f"{name}: Titel gibt es schon – die App unterscheidet Kacheln am Titel.")
        if len(satz) > 300:
            fehler.append(f"{name}: Satz höchstens 300 Zeichen.")
        if entity and not GERAET.match(entity):
            fehler.append(f"{name}: Gerät muss ein Licht oder Schalter sein, z. B. light.wohnzimmer.")
        if not satz and not entity:
            fehler.append(f"{name}: Satz oder Gerät angeben.")
        if symbol and symbol not in SYMBOLE:
            fehler.append(f"{name}: unbekanntes Symbol {symbol!r}.")
        titel_gesehen.add(titel.lower())
        k = {"titel": titel, "satz": satz, "entity": entity, "symbol": symbol}
        aus.append({f: k[f] for f in FELDER if k[f]})
    return (aus, fehler) if not fehler else ([], fehler)


def _zeile(b: dict, einrueckung: str) -> str:
    teile = ", ".join(f"{f}: {json.dumps(b[f], ensure_ascii=False)}" for f in FELDER if b.get(f))
    return f"{einrueckung}- {{{teile}}}\n"


def befehle_setzen(text: str, liste: list[dict] | None) -> str:
    """Ersetzt app.befehle im config.yaml-Text; liste=None entfernt den Block (= Standard-Kacheln)."""
    zeilen = text.splitlines(keepends=True)
    kopf = next((i for i, z in enumerate(zeilen) if re.match(r"^app:\s*(#.*)?$", z)), None)

    def block(einr: str) -> list[str]:
        if not liste:
            return [f"{einr}befehle: []\n"]
        return [f"{einr}befehle:\n"] + [_zeile(b, einr + "  ") for b in liste]

    if kopf is None:
        if liste is None:
            return text
        if text and not text.endswith("\n"):
            text += "\n"
        return text + "\napp:\n" + "".join(block("  "))
    ende = next((i for i in range(kopf + 1, len(zeilen)) if zeilen[i].strip() and not zeilen[i][0].isspace()
                 and not zeilen[i].lstrip().startswith("#")), len(zeilen))
    schluessel = next((i for i in range(kopf + 1, ende) if re.match(r"^\s+befehle:", zeilen[i])), None)
    if schluessel is None:
        if liste is None:
            return text
        einr = next((re.match(r"^(\s+)", zeilen[i]).group(1) for i in range(kopf + 1, ende)
                     if zeilen[i].strip() and not zeilen[i].lstrip().startswith("#")), "  ")
        if zeilen and not zeilen[-1].endswith("\n") and ende == len(zeilen):
            zeilen[-1] += "\n"
        zeilen[kopf + 1:kopf + 1] = block(einr)
        return "".join(zeilen)
    einr = re.match(r"^(\s+)", zeilen[schluessel]).group(1)
    # Zum Block gehören tiefer eingerückte Zeilen und Listenpunkte auf gleicher Höhe; Leer- und Kommentarzeilen
    # am Ende des Blocks bleiben draußen stehen.
    letzte = schluessel
    for i in range(schluessel + 1, ende):
        z = zeilen[i]
        if not z.strip() or z.lstrip().startswith("#"):
            continue
        tiefe = len(z) - len(z.lstrip())
        if tiefe > len(einr) or (tiefe == len(einr) and z.lstrip().startswith("-")):
            letzte = i
        else:
            break
    zeilen[schluessel:letzte + 1] = [] if liste is None else block(einr)
    return "".join(zeilen)


def eigene_liste(cfg_text_daten: dict | None) -> bool:
    """Steht app.befehle in config.yaml (sonst gelten die Standard-Kacheln)?"""
    app = (cfg_text_daten or {}).get("app")
    return isinstance(app, dict) and "befehle" in app
