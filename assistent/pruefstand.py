"""Prüfstand: feste Fragen an das eingestellte Gehirn schicken und zeigen, welche Werkzeuge es aufruft.

    python -m assistent.pruefstand                       alle Fragen mit config.yaml/.env
    python -m assistent.pruefstand --modell SmolLM3-3B --url http://server:1337/v1
    python -m assistent.pruefstand --app bild            wie in der Handy-App (Bildersuche)
    python -m assistent.pruefstand --licht light.buro an aus   prüft danach den Zustand in Home Assistant

Achtung: schaltet wirklich (Licht im Büro) und schreibt wirklich auf die Einkaufsliste.
Was der Prüfstand dort neu einträgt, entfernt er am Ende wieder (--liste_behalten lässt es stehen).
"""
from __future__ import annotations

import argparse
import json
import logging
import time

FRAGEN = {
    "einfach": "Wie viele Beine hat eine Spinne?",
    "suche": "Was gibt es Neues bei der Raumfahrt diese Woche? Such im Internet und fass die Fakten kurz zusammen.",
    "an": "Licht im Büro an",
    "aus": "Licht im Büro aus",
    "rezept": "Suche mir im Internet ein Rezept für Apfelkuchen und setze alle Zutaten auf die Einkaufsliste",
    "bild": "Zeig mir ein Bild von einem Okapi",
}


def pruefen(gehirn, fragen: list[str], ausgabe=print) -> list[dict]:
    """Stellt die Fragen nacheinander (jede ohne Verlauf) und schreibt Werkzeugaufrufe und Antwort mit."""
    ergebnisse = []
    original = gehirn._ausfuehren

    for name in fragen:
        frage = FRAGEN.get(name, name)
        aufrufe: list[tuple[str, dict, str]] = []

        def mitschreiben(werkzeug, eingabe, _liste=aufrufe):
            ergebnis = original(werkzeug, eingabe)
            _liste.append((werkzeug, eingabe, ergebnis))
            return ergebnis

        gehirn._ausfuehren = mitschreiben
        gehirn.vergessen()
        bilder: list[dict] = []
        t = time.monotonic()
        try:
            antwort = gehirn.fragen(frage, lambda s: None, bei_bildern=bilder.extend).strip()
            fehler = ""
        except Exception as e:  # noqa: BLE001
            antwort, fehler = "", f"{type(e).__name__}: {e}"
        finally:
            gehirn._ausfuehren = original
        dauer = time.monotonic() - t
        ausgabe(f"\n=== {name}: {frage}  ({dauer:.1f} s)")
        for werkzeug, eingabe, ergebnis in aufrufe:
            ausgabe(f"   → {werkzeug}({json.dumps(eingabe, ensure_ascii=False)[:160]}) = {ergebnis[:140]}")
        if fehler:
            ausgabe(f"   FEHLER: {fehler}")
        else:
            ausgabe("   Antwort: " + ("(nur Bestätigungston)" if gehirn.quittung and not antwort else repr(antwort)))
        if bilder:
            ausgabe(f"   {len(bilder)} Bilder an die App")
        ergebnisse.append({"name": name, "frage": frage, "aufrufe": aufrufe, "antwort": antwort,
                           "quittung": gehirn.quittung, "bilder": len(bilder), "fehler": fehler, "dauer": dauer})
    return ergebnisse


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fragen", nargs="*", help=f"Namen ({', '.join(FRAGEN)}) oder eigene Sätze; leer = alle außer bild")
    p.add_argument("--modell", help="statt lokal.modell aus config.yaml")
    p.add_argument("--url", help="statt lokal.url aus config.yaml")
    p.add_argument("--app", action="store_true", help="wie in der Handy-App fragen (Bilder, Antwort in Worten)")
    p.add_argument("--licht", help="entity_id, deren Zustand nach 'an'/'aus' angezeigt wird, z. B. light.buro")
    p.add_argument("--liste_behalten", action="store_true", help="neue Einträge auf der Einkaufsliste stehen lassen")
    p.add_argument("--log", action="store_true", help="ausführliches Log auf der Konsole")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO if a.log else logging.WARNING, format="%(name)s %(message)s")

    from . import config
    from .gehirn import gehirn_erstellen
    from .werkzeuge import Werkzeuge

    cfg = config.laden()
    if a.modell or a.url:
        cfg["gehirn"] = "lokal"
        cfg["lokal"].update({k: v for k, v in (("modell", a.modell), ("url", a.url)) if v})
    werkzeuge = Werkzeuge(cfg, ansage=print, zwischendurch=lambda t: None)
    gehirn = gehirn_erstellen(cfg, werkzeuge)
    gehirn.app = a.app
    print(f"Gehirn: {gehirn.beschreibung}" + (" (Kompaktmodus)" if getattr(gehirn, "kompakt", lambda: False)() else ""))

    liste_vorher = None
    if werkzeuge.ha_aktiv or cfg["einkaufsliste"]["quelle"] == "lokal":
        try:
            liste_vorher = werkzeuge._w_einkaufsliste_anzeigen().get("artikel")
        except Exception:  # noqa: BLE001
            pass
    fragen = a.fragen or [n for n in FRAGEN if n != "bild" or a.app]
    for name in fragen:
        pruefen(gehirn, [name])
        if a.licht and name in ("an", "aus") and werkzeuge.ha_aktiv:
            time.sleep(1.5)
            zustand = werkzeuge._ha("GET", f"/api/states/{a.licht}").get("state")
            print(f"   {a.licht} ist jetzt: {zustand}")
    if liste_vorher is not None and not a.liste_behalten:
        neu = [x for x in werkzeuge._w_einkaufsliste_anzeigen().get("artikel", []) if x not in liste_vorher]
        if neu:
            print(f"\nNeu auf der Einkaufsliste: {', '.join(neu)} – wird wieder entfernt")
            werkzeuge._w_einkaufsliste_entfernen(neu)


if __name__ == "__main__":
    main()
