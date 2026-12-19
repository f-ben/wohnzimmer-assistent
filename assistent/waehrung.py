"""Währungen umrechnen mit den Referenzkursen der Europäischen Zentralbank (kostenlos, ohne Schlüssel).

Eine Websuche liefert in ihren Auszügen oft keinen aktuellen Kurs; kleine Modelle suchen dann ein zweites Mal
oder raten aus dem Gedächtnis. Deshalb holt der Assistent den Kurs direkt an der Quelle.
"""
from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import date

import httpx

log = logging.getLogger(__name__)

QUELLE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
FRISCH_S = 3600  # die Zentralbank veröffentlicht nur einmal am Tag

# Code → (vorgelesener Name, Muster in der gesprochenen Frage). Reihenfolge zählt: genaue Namen vor "Dollar".
WAEHRUNGEN: dict[str, tuple[str, str]] = {
    "EUR": ("Euro", r"euros?|eur|€"),
    "CAD": ("Kanadische Dollar", r"(?:kanadische[nrs]?\s+|kanada[- ]?)dollars?"),
    "AUD": ("Australische Dollar", r"(?:australische[nrs]?\s+|australien[- ]?)dollars?"),
    "NZD": ("Neuseeland-Dollar", r"(?:neuseeländische[nrs]?\s+|neuseeland[- ]?)dollars?"),
    "HKD": ("Hongkong-Dollar", r"hongkong[- ]?dollars?"),
    "SGD": ("Singapur-Dollar", r"singapur[- ]?dollars?"),
    "USD": ("US-Dollar", r"(?:(?:us|u\.s\.)[- ]?|amerikanische[nrs]?\s+)?dollars?|usd|\$"),
    # "ein Pfund Butter" ist ein Gewicht: kein Treffer, wenn danach noch ein Hauptwort kommt
    "GBP": ("Britische Pfund", r"(?:britische[sn]?\s+)?pfund(?:\s+sterling|(?!\s+(?!euro)(?-i:[A-ZÄÖÜ])))|gbp|£"),
    "CHF": ("Schweizer Franken", r"(?:schweizer\s+)?franken|chf"),
    "JPY": ("Yen", r"(?:japanische[nr]?\s+)?yen"),
    "CNY": ("Yuan", r"(?:chinesische[nr]?\s+)?(?:yuan|renminbi)"),
    "SEK": ("Schwedische Kronen", r"schwedische[nr]?\s+kronen?"),
    "NOK": ("Norwegische Kronen", r"norwegische[nr]?\s+kronen?"),
    "DKK": ("Dänische Kronen", r"dänische[nr]?\s+kronen?"),
    "CZK": ("Tschechische Kronen", r"tschechische[nr]?\s+kronen?"),
    "ISK": ("Isländische Kronen", r"isländische[nr]?\s+kronen?"),
    "PLN": ("Złoty", r"(?:polnische[nr]?\s+)?(?:zloty|złoty)s?"),
    "HUF": ("Forint", r"(?:ungarische[nr]?\s+)?forint"),
    "RON": ("Rumänische Leu", r"rumänische[nr]?\s+(?:leu|lei)"),
    "TRY": ("Türkische Lira", r"(?:türkische[nr]?\s+)?lira"),
    "INR": ("Indische Rupien", r"(?:indische[nr]?\s+)?rupien?"),
    "IDR": ("Indonesische Rupiah", r"(?:indonesische[nr]?\s+)?rupiah"),
    "THB": ("Thailändische Baht", r"(?:thailändische[nr]?\s+)?baht"),
    "KRW": ("Südkoreanische Won", r"(?:südkoreanische[nr]?\s+)?won"),
    "ILS": ("Schekel", r"(?:israelische[nr]?\s+)?sc?hekel"),
    "MXN": ("Mexikanische Peso", r"mexikanische[nr]?\s+pesos?"),
    "PHP": ("Philippinische Peso", r"philippinische[nr]?\s+pesos?"),
    "BRL": ("Brasilianische Real", r"brasilianische[nr]?\s+real"),
    "ZAR": ("Südafrikanische Rand", r"südafrikanische[nr]?\s+rand"),
    "MYR": ("Malaysische Ringgit", r"(?:malaysische[nr]?\s+)?ringgit"),
}

# "Dollarkurs", "Dollar-Kurs" zählen mit; "Europa" oder "Eurovision" nicht
_NAME = re.compile(
    r"(?<![\wäöüß])(?:" + "|".join(f"(?P<{code}>{muster})" for code, (_, muster) in WAEHRUNGEN.items())
    + r")(?=(?:[- ]?kurs\w*)?(?![A-Za-zÄÖÜäöüß]))", re.IGNORECASE)
_ZAHL = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
_BETRAG_DAVOR = re.compile(rf"(?:(?<![\d.,])(?P<zahl>{_ZAHL})|\b(?P<eins>ein|eine|einen|einem))\s*$", re.IGNORECASE)
_ZIEL_DAVOR = re.compile(r"\b(?:in|nach|wie ?viele?)\s+$", re.IGNORECASE)
_KURS = re.compile(r"kurs|\bum(?:ge)?rechne|\brechne\b.*\bum\b|\bwie steh(?:t|en)\b", re.IGNORECASE)
_WIE_VIEL = re.compile(r"\b(?:was|wie ?viel) (?:ist|sind|macht|wären)\b", re.IGNORECASE)


def _zahl(text: str) -> float:
    if "," in text or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
        return float(text.replace(".", "").replace(",", "."))
    return float(text)


def erkennen(text: str) -> dict | None:
    """Ist das eine Frage zum Umrechnen? → {"von", "nach", "betrag"} (betrag None, wenn keiner in Ziffern dasteht)."""
    treffer = [(m.lastgroup, m.start(), m.end()) for m in _NAME.finditer(text)]
    fremde = [code for code, _, _ in treffer if code != "EUR"]
    if not fremde:
        return None

    von, nach, betrag = None, None, None
    for code, anfang, ende in treffer:
        davor = _BETRAG_DAVOR.search(text[:anfang])
        zeichen = re.match(rf"\s*({_ZAHL})", text[ende:]) if text[anfang:ende] in ("$", "£", "€") else None
        if von is None and (davor or zeichen):
            von = code
            if zeichen and not davor:
                betrag = _zahl(zeichen.group(1))
            else:
                betrag = 1.0 if davor.group("eins") else _zahl(davor.group("zahl"))

    # "Wie viel Dollar hat der Film eingespielt?" ist keine Umrechnung
    zwei = len({code for code, _, _ in treffer}) > 1
    if not (zwei or _KURS.search(text) or (betrag is not None and _WIE_VIEL.search(text))):
        return None

    for code, anfang, _ in treffer:
        if code != von and _ZIEL_DAVOR.search(text[:anfang]):
            nach = code
            break
    andere = [code for code, _, _ in treffer if code not in (von, nach)]
    if von is None:
        von = andere.pop(0) if andere else ("EUR" if nach != "EUR" else fremde[0])
    if nach is None:
        nach = next((c for c in andere if c != von), "EUR" if von != "EUR" else "USD")
    if von == nach:
        return None
    return {"von": von, "nach": nach, "betrag": betrag}


def kurse_lesen(xml: str) -> tuple[date, dict[str, float]]:
    """Die Tagesdatei der Zentralbank: Wie viel der jeweiligen Währung es für 1 Euro gibt."""
    stand, kurse = None, {"EUR": 1.0}
    for knoten in ET.fromstring(xml).iter():
        if "time" in knoten.attrib:
            stand = date.fromisoformat(knoten.attrib["time"])
        if "currency" in knoten.attrib:
            kurse[knoten.attrib["currency"]] = float(knoten.attrib["rate"])
    if stand is None or len(kurse) < 2:
        raise ValueError("keine Kurse in der Antwort")
    return stand, kurse


def _de(wert: float, stellen: int) -> str:
    text = f"{wert:,.{stellen}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return text[:-stellen - 1] if stellen and text.endswith("," + "0" * stellen) else text


def _kurs_de(wert: float) -> str:
    return _de(wert, 4 if wert >= 0.1 else 6)


class Kurse:
    """Holt die Tagesdatei und merkt sie sich eine Stunde."""

    def __init__(self):
        self._gemerkt: tuple[float, date, dict[str, float]] | None = None

    def holen(self, http: httpx.Client) -> tuple[date, dict[str, float]]:
        if self._gemerkt and time.monotonic() - self._gemerkt[0] < FRISCH_S:
            return self._gemerkt[1], self._gemerkt[2]
        try:
            r = http.get(QUELLE, timeout=5)
            r.raise_for_status()
            stand, kurse = kurse_lesen(r.text)
        except Exception as e:  # noqa: BLE001
            if not self._gemerkt:
                raise
            log.warning("Wechselkurse nicht abrufbar (%s) – nehme die gemerkten", e)
            return self._gemerkt[1], self._gemerkt[2]
        self._gemerkt = (time.monotonic(), stand, kurse)
        return stand, kurse

    def umrechnen(self, http: httpx.Client, von: str, nach: str = "EUR", betrag: float | None = None) -> dict:
        von, nach = von.strip().upper(), nach.strip().upper()
        stand, kurse = self.holen(http)
        for code in (von, nach):
            if code not in kurse:
                return {"fehler": f"Für '{code}' gibt es keinen Kurs der Europäischen Zentralbank. "
                                  f"Bekannt: {', '.join(sorted(kurse))}."}
        name = {c: WAEHRUNGEN.get(c, (c, ""))[0] for c in (von, nach)}
        faktor = kurse[nach] / kurse[von]
        ergebnis = {
            "kurs": f"1 {name[von]} = {_kurs_de(faktor)} {name[nach]}",
            "gegenkurs": f"1 {name[nach]} = {_kurs_de(1 / faktor)} {name[von]}",
            "stand": f"{stand.day}.{stand.month}.{stand.year}",
            "quelle": "Europäische Zentralbank",
        }
        if betrag is not None:
            betrag = float(betrag)
            ergebnis["umgerechnet"] = f"{_de(betrag, 2)} {name[von]} = {_de(betrag * faktor, 2)} {name[nach]}"
        return ergebnis
