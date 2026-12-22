"""Rezeptseiten: Zutatenliste finden und den Text dort beginnen lassen. Nur Standardbibliothek.

Die Zutaten wählt das Sprachmodell aus und trägt sie ein – hier wird nur dafür gesorgt, dass es sie vor sich hat.
Kleine Modelle öffnen den Suchtreffer sonst oft nicht und erfinden Zutaten („1/2 Liter Butter“, 22.12.2026).
"""
from __future__ import annotations

import html as _html
import json
import re

_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
_UEBERSCHRIFT = re.compile(r"^.{0,25}\bZutaten\b.{0,60}$", re.IGNORECASE | re.MULTILINE)
_MENGE = re.compile(r"\s*(ca\. |etwas |[\d½¼¾⅓⅔])", re.IGNORECASE)
MAX_ZUTATEN = 60


def rezept_gesucht(frage: str, anfrage: str = "") -> bool:
    """Geht es um ein Rezept? „Zeig mir ein paar Rezepte“ nicht: Da will jemand auswählen."""
    if re.search(r"\brezept(e|en|ideen)\b", frage or "", re.IGNORECASE):
        return False
    return bool(re.search(r"rezept|zutat", f"{frage} {anfrage}", re.IGNORECASE))


def zutatenliste(html: str) -> list[str]:
    """Zutaten aus den unsichtbaren Rezeptdaten (schema.org „recipeIngredient“), die viele Seiten für Suchmaschinen
    mitliefern; [] ohne."""
    def suchen(o) -> list:
        if isinstance(o, dict):
            z = o.get("recipeIngredient")
            if z:
                return [z] if isinstance(z, str) else z if isinstance(z, list) else []
            o = list(o.values())
        if isinstance(o, list):
            for v in o:
                if isinstance(v, (dict, list)) and (z := suchen(v)):
                    return z
        return []

    for block in _LD.findall(html):
        try:
            gefunden = suchen(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
        zeilen = [" ".join(_html.unescape(str(z)).split())[:200] for z in gefunden]
        if zeilen := [z for z in zeilen if z]:
            return zeilen[:MAX_ZUTATEN]
    return []


def ab_zutaten(text: str) -> str:
    """Text ab der Überschrift „Zutaten“, unter der die meisten Mengenangaben stehen (Menüs, Werbung und Einleitung
    davor fallen weg); "" wenn es keine solche Stelle gibt."""
    beste, start = 0, 0
    for m in _UEBERSCHRIFT.finditer(text):
        mengen = sum(bool(_MENGE.match(z)) for z in text[m.end():m.end() + 900].split("\n"))
        if mengen and mengen >= beste:      # Gleichstand: die Überschrift direkt über den Mengen
            beste, start = mengen, m.start()
    return text[start:] if beste >= 3 else ""


def rezept_text(html: str, text: str) -> str:
    """Text einer Rezeptseite: die mitgelieferte Zutatenliste zuerst, dann der sichtbare Text ab „Zutaten“.
    "" wenn die Seite kein Rezept mit Zutaten ist."""
    liste, ab = zutatenliste(html), ab_zutaten(text)
    if not liste:
        return ab
    return "Zutaten laut Seite:\n" + "\n".join("- " + z for z in liste) + "\n\n" + (ab or text)
