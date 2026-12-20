"""Stromüberschuss: "Kann ich jetzt Wäsche waschen?"

Liest den aktuellen Überschuss aus Home Assistant (Mittelwert der letzten Minuten),
schätzt mit der Open-Meteo-Einstrahlungsprognose, wie sich die Erzeugung über die
Laufzeit des Geräts entwickelt, und gibt eine Empfehlung samt nächster guter Zeit zurück.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

PERFORMANCE_RATIO = 0.85  # Verluste Wechselrichter, Temperatur, Verschmutzung


@dataclass
class Messung:
    ueberschuss_w: float              # positiv = Strom übrig (Einspeisung), negativ = Netzbezug
    erzeugung_w: float | None = None  # aktuelle Leistung der eigenen Erzeugung, wenn bekannt
    speicher_prozent: float | None = None


def erzeugung_prognose_w(stunden: list[str], einstrahlung: list[list[float]], flaechen: list[dict]) -> dict[str, float]:
    """Open-Meteo global_tilted_irradiance (W/m², eine Liste je Dachfläche) → erwartete Erzeugung in W."""
    ergebnis = {}
    for i, zeit in enumerate(stunden):
        w = 0.0
        for f, werte in zip(flaechen, einstrahlung):
            gti = werte[i] if i < len(werte) and werte[i] is not None else 0.0
            w += gti / 1000.0 * float(f["kwp"]) * 1000.0 * PERFORMANCE_RATIO
        ergebnis[zeit] = w
    return ergebnis


def lastprofil(kwh: float, stunden: float, spitze_w: float) -> list[float]:
    """Leistung je Viertelstunde: zuerst die Heizphase mit spitze_w (max. 20 % der Laufzeit), dann der Rest gleichmäßig."""
    schritte = max(1, round(stunden * 4))
    mittel = kwh * 1000 / stunden
    if spitze_w <= mittel:
        return [mittel] * schritte
    heiz = max(1, min(round(schritte * 0.2), round(kwh * 1000 * 0.7 / spitze_w * 4)))
    rest_kwh = max(0.0, kwh - spitze_w * heiz / 4 / 1000)
    rest_w = rest_kwh * 1000 / ((schritte - heiz) / 4) if schritte > heiz else 0.0
    return [spitze_w] * heiz + [rest_w] * (schritte - heiz)


def bewerten(messung: Messung, prognose: dict[str, float], jetzt: datetime,
             profil: list[float], sonnenuntergang: datetime | None = None) -> dict:
    """Wie viel vom Strombedarf des Geräts käme von der Sonne, wenn es jetzt startet – und wann es besser wäre.

    prognose: 'YYYY-MM-DDTHH:00' (Ortszeit, Open-Meteo-Stempel) → erwartete Erzeugung in W.
    profil:   Leistung des Geräts je Viertelstunde in W.
    """
    erzeugung_jetzt_prognose = _wert_zur_zeit(prognose, jetzt)
    if messung.erzeugung_w is not None:
        hausverbrauch = max(0.0, messung.erzeugung_w - messung.ueberschuss_w)
        korrektur = messung.erzeugung_w / erzeugung_jetzt_prognose if erzeugung_jetzt_prognose > 300 else 1.0
    else:
        hausverbrauch = max(0.0, erzeugung_jetzt_prognose - messung.ueberschuss_w)
        korrektur = 1.0
    korrektur = max(0.3, min(korrektur, 2.0))  # Prognose an die echte Anlage anpassen, begrenzt

    def ueberschuss_um(t: datetime) -> float:
        return _wert_zur_zeit(prognose, t) * korrektur - hausverbrauch

    def deckung(start: datetime, erster_messwert: float | None = None) -> float:
        bedarf = sum(profil)
        if bedarf <= 0:
            return 1.0
        gedeckt = 0.0
        for k, p in enumerate(profil):
            u = erster_messwert if (k == 0 and erster_messwert is not None) else ueberschuss_um(start + timedelta(minutes=15 * k))
            gedeckt += min(max(u, 0.0), p)
        return gedeckt / bedarf

    # Erste Viertelstunde mit dem echten Messwert statt der Prognose
    anteil = deckung(jetzt, messung.ueberschuss_w)
    urteil = "ja" if anteil >= 0.8 else "geht" if anteil >= 0.5 else "nein"

    naechste = None
    if urteil != "ja":
        t = _auf_viertelstunde(jetzt) + timedelta(minutes=15)
        ende = (jetzt + timedelta(days=1)).replace(hour=21, minute=0, second=0, microsecond=0)
        while t < ende:
            if deckung(t) >= 0.8:
                naechste = t
                break
            t += timedelta(minutes=15)

    bedarf_kwh = sum(profil) / 4 / 1000
    ergebnis = {
        "urteil": urteil,
        "sonnenanteil_prozent": round(anteil * 100),
        "ueberschuss_jetzt_w": round(messung.ueberschuss_w),
        "geraet": {"kwh": round(bedarf_kwh, 2), "stunden": len(profil) / 4, "spitze_w": round(max(profil))},
        "erklaerung": {
            "ja": "Jetzt starten: der Strom käme größtenteils von der Sonne.",
            "geht": "Geht, aber ein spürbarer Teil käme aus dem Netz.",
            "nein": "Jetzt lieber nicht, das Gerät liefe größtenteils mit Netzstrom.",
        }[urteil],
    }
    if messung.erzeugung_w is not None:
        ergebnis["erzeugung_jetzt_w"] = round(messung.erzeugung_w)
    if messung.speicher_prozent is not None:
        ergebnis["speicher_prozent"] = round(messung.speicher_prozent)
    if naechste is not None:
        tag = "heute" if naechste.date() == jetzt.date() else "morgen"
        ergebnis["naechste_gute_zeit"] = f"{tag} ab {naechste:%H:%M} Uhr"
    elif urteil != "ja":
        ergebnis["naechste_gute_zeit"] = "laut Prognose heute und morgen keine"
    if sonnenuntergang and jetzt < sonnenuntergang < jetzt + timedelta(hours=len(profil) / 4) and urteil != "nein":
        ergebnis["hinweis"] = f"Sonnenuntergang um {sonnenuntergang:%H:%M} Uhr – das Ende läuft eventuell mit Netzstrom."
    return ergebnis


def _auf_viertelstunde(t: datetime) -> datetime:
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


def _wert_zur_zeit(prognose: dict[str, float], t: datetime) -> float:
    """Linear zwischen den Stundenwerten interpolieren (Open-Meteo: Mittel der Vorstunde → Mitte der Stunde)."""
    x = t + timedelta(minutes=30)          # Stempel S gilt für die Stundenmitte S − 30 min
    s1 = x.replace(minute=0, second=0, microsecond=0)
    a = prognose.get(s1.strftime("%Y-%m-%dT%H:00"), 0.0)
    b = prognose.get((s1 + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00"), 0.0)
    f = (x - s1).total_seconds() / 3600
    return a + (b - a) * f


# ---------------------------------------------------------------- Schwellen-Modus (wie der Alexa-Skill)

REGEN = {"rainy", "pouring", "snowy", "snowy-rainy", "lightning", "lightning-rainy", "hail", "exceptional"}
NACH_ZUSTAND = {"sunny": 100, "clear-night": 100, "partlycloudy": 60, "windy": 60, "windy-variant": 40,
                "cloudy": 15, "fog": 10}
GRUNDTEXT = {"regen": "soll es regnen", "wolken": "zieht es zu", "tief": "steht die Sonne zu tief",
             "sonne": "geht die Sonne unter"}


@dataclass
class Sonne:
    oben: bool
    untergang: datetime     # nächster Untergang (sun.sun next_setting)
    aufgang: datetime       # nächster Aufgang (sun.sun next_rising)


def _zahl(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _bewerte(zustand: str, wolken, niederschlag, t: datetime, sonne: Sonne) -> tuple[int, str]:
    """Sonnen-Bewertung 0..100 für einen Zeitpunkt – wie im HA-Template."""
    sonne_da = (sonne.oben and t < sonne.untergang) or (not sonne.oben and t > sonne.aufgang)
    tief = sonne.oben and (sonne.untergang - t).total_seconds() < 3600
    if not sonne_da:
        return 0, "sonne"
    if zustand in REGEN or (_zahl(niederschlag) or 0.0) >= 0.3:
        return 5, "regen"
    w = _zahl(wolken)
    p = (100 - w) if w is not None else NACH_ZUSTAND.get(zustand, 30)
    return int(round(p * (0.25 if tief else 1))), ("tief" if tief else "wolken")


def _wann(minuten: int) -> str:
    if minuten < 50:
        return "in weniger als einer Stunde"
    return "in etwa einer Stunde" if minuten < 100 else "in knapp zwei Stunden"


def schwellen_check(bezug_w: float | None, schwelle_w: float, wetter_zustand: str, wolken_jetzt,
                    vorhersage: list[dict] | None, sonne: Sonne, jetzt: datetime,
                    geraet_text: str = "die Waschmaschine") -> dict:
    """Portierung des Alexa-Skills. bezug_w: + = Netzbezug, − = Einspeisung. Gibt Urteil und fertigen Satz zurück."""
    if bezug_w is None:
        return {"urteil": "unbekannt", "antwort": "Ich bekomme gerade keine Daten vom Stromzähler."}
    leistung = int(round(bezug_w))
    schwelle = int(schwelle_w)
    jetzt_punkte, _ = _bewerte(wetter_zustand, wolken_jetzt, 0, jetzt, sonne)

    n, besser_min, schlecht_min, schlecht_grund = 0, None, None, ""
    for f in vorhersage or []:
        try:
            start = datetime.fromisoformat(str(f["datetime"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if not (jetzt < start < jetzt + timedelta(hours=2)):
            continue
        punkte, grund = _bewerte(f.get("condition", ""), f.get("cloud_coverage"), f.get("precipitation"),
                                 start + timedelta(minutes=30), sonne)
        minuten = int((start - jetzt).total_seconds() / 60)
        n += 1
        if besser_min is None and punkte >= 60 and punkte >= jetzt_punkte + 30:
            besser_min = minuten
        if schlecht_min is None and punkte <= 30:
            schlecht_min, schlecht_grund = minuten, grund
    sonne_weg = (not sonne.oben and sonne.aufgang > jetzt + timedelta(hours=2)) or \
                (sonne.oben and (sonne.untergang - jetzt).total_seconds() < 2700)

    if -leistung >= schwelle:
        urteil = "ja"
        teile = [f"Ja, gerade werden {-leistung} Watt Strom ins Netz eingespeist."]
        if schlecht_min is not None:
            teile.append(f"Aber {_wann(schlecht_min)} {GRUNDTEXT[schlecht_grund]}. Starte am besten sofort.")
        elif n == 0:
            teile.append("Du kannst loslegen. Die Wettervorhersage konnte ich allerdings nicht abrufen.")
        else:
            teile.append("Das Wetter bleibt die nächsten zwei Stunden gut, du kannst loslegen.")
    else:
        spaeter = besser_min is not None and not sonne_weg
        urteil = "noch_nicht" if spaeter else "nein"
        teile = ["Noch nicht." if spaeter else "Nein."]
        if leistung < 0:
            teile.append(f"Gerade gibt es nur {-leistung} Watt Überschuss, für {geraet_text} wären {schwelle} Watt gut.")
        else:
            teile.append(f"Gerade werden {leistung} Watt aus dem Netz bezogen.")
        if sonne_weg:
            teile.append("Die Sonne ist für heute weg, es lohnt sich nicht mehr zu warten.")
        elif besser_min is not None:
            teile.append(f"Aber {_wann(besser_min)} soll es aufklaren. Warten lohnt sich.")
        elif jetzt_punkte >= 60:
            teile.append("Die Sonne scheint zwar, aber im Haus wird gerade viel Strom verbraucht. Frag mich gleich nochmal.")
        elif n == 0:
            teile.append("Die Wettervorhersage konnte ich nicht abrufen.")
        else:
            teile.append("Laut Vorhersage wird es in den nächsten zwei Stunden auch nicht besser.")
    return {"urteil": urteil, "antwort": " ".join(teile), "netz_w": leistung, "schwelle_w": schwelle}
