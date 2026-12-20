"""Stromüberschuss: Bewertung und Werkzeug mit nachgebautem Home Assistant + Open-Meteo."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import httpx
import pytest

from assistent import strom
from assistent.config import STANDARD, _mischen
from assistent.werkzeuge import Werkzeuge


def _sonnentag(datum: str, spitze_w: float) -> dict[str, float]:
    """Glockenkurve 8–16 Uhr mit Maximum um 12 Uhr, für zwei Tage."""
    tage = [datetime.fromisoformat(datum), datetime.fromisoformat(datum) + timedelta(days=1)]
    p = {}
    for tag in tage:
        for h in range(24):
            x = max(0.0, 1 - ((h - 12.5) / 4.5) ** 2)
            p[tag.replace(hour=h).strftime("%Y-%m-%dT%H:00")] = spitze_w * x
    return p


WASCHEN = strom.lastprofil(1.0, 2.0, 2000)


def test_lastprofil_energie_und_spitze():
    assert len(WASCHEN) == 8
    assert sum(WASCHEN) / 4 / 1000 == pytest.approx(1.0)
    assert max(WASCHEN) == 2000
    flach = strom.lastprofil(1.5, 2.5, 500)
    assert len(set(flach)) == 1 and sum(flach) / 4 / 1000 == pytest.approx(1.5)


def test_mittags_viel_sonne_ja():
    prognose = _sonnentag("2026-06-20", 12000)
    jetzt = datetime(2026, 6, 20, 11, 30)
    m = strom.Messung(ueberschuss_w=8000, erzeugung_w=_wert(prognose, jetzt))
    e = strom.bewerten(m, prognose, jetzt, WASCHEN)
    assert e["urteil"] == "ja" and e["sonnenanteil_prozent"] >= 95
    assert "naechste_gute_zeit" not in e


def test_morgens_wenig_sonne_naechste_gute_zeit():
    prognose = _sonnentag("2026-06-20", 6000)
    jetzt = datetime(2026, 6, 20, 7, 0)
    m = strom.Messung(ueberschuss_w=-300, erzeugung_w=0)
    e = strom.bewerten(m, prognose, jetzt, WASCHEN)
    assert e["urteil"] == "nein"
    assert e["naechste_gute_zeit"].startswith("heute ab ")
    stunde = int(e["naechste_gute_zeit"].split("ab ")[1][:2])
    assert 8 <= stunde <= 12


def test_abends_naechste_zeit_morgen():
    prognose = _sonnentag("2026-12-12", 4000)
    jetzt = datetime(2026, 12, 12, 19, 0)
    e = strom.bewerten(strom.Messung(-400, 0), prognose, jetzt, WASCHEN)
    assert e["urteil"] == "nein" and e["naechste_gute_zeit"].startswith("morgen ab ")


def test_trueber_wintertag_keine_gute_zeit():
    prognose = _sonnentag("2026-12-12", 600)
    jetzt = datetime(2026, 12, 12, 12, 0)
    e = strom.bewerten(strom.Messung(-100, 500), prognose, jetzt, WASCHEN)
    assert e["urteil"] == "nein" and "keine" in e["naechste_gute_zeit"]


def test_knapper_ueberschuss_geht():
    prognose = _sonnentag("2026-04-10", 3000)
    jetzt = datetime(2026, 4, 10, 12, 0)
    erzeugung_w = _wert(prognose, jetzt)
    e = strom.bewerten(strom.Messung(ueberschuss_w=erzeugung_w - 2400, erzeugung_w=erzeugung_w), prognose, jetzt, WASCHEN)
    assert e["urteil"] == "geht" and 50 <= e["sonnenanteil_prozent"] < 80


def test_echte_anlage_schwaecher_als_prognose_wird_korrigiert():
    prognose = _sonnentag("2026-06-20", 10000)
    jetzt = datetime(2026, 6, 20, 12, 0)
    # Prognose sagt ~10 kW, Anlage liefert gerade nur 2 kW (Wolke/Schnee) → nicht blind "ja"
    e = strom.bewerten(strom.Messung(ueberschuss_w=1500, erzeugung_w=2000), prognose, jetzt, WASCHEN)
    assert e["urteil"] != "ja" or e["sonnenanteil_prozent"] < 100


def test_sonnenuntergang_hinweis():
    prognose = _sonnentag("2026-06-20", 12000)
    jetzt = datetime(2026, 6, 20, 15, 0)
    m = strom.Messung(ueberschuss_w=5000, erzeugung_w=_wert(prognose, jetzt))
    e = strom.bewerten(m, prognose, jetzt, WASCHEN, sonnenuntergang=datetime(2026, 6, 20, 16, 0))
    assert "Sonnenuntergang" in e.get("hinweis", "")


def _wert(prognose, t):
    return strom._wert_zur_zeit(prognose, t)


def test_prognose_aus_einstrahlung():
    p = strom.erzeugung_prognose_w(["2026-06-20T12:00"], [[1000.0], [500.0]],
                         [{"kwp": 10}, {"kwp": 4}])
    assert p["2026-06-20T12:00"] == pytest.approx((10 + 2) * 1000 * strom.PERFORMANCE_RATIO)


# ---------------------------------------------------------------- Werkzeug

@pytest.fixture
def cfg(tmp_path):
    c = _mischen(STANDARD, {})
    c["daten_ordner"] = tmp_path
    c["homeassistant"].update(url="http://ha:8123", token="x")
    c["strom"]["modus"] = "prognose"
    return c


def _werkzeuge(cfg, netz_w=-3000, einheit="W", verlauf=(-2800, -3200)):
    w = Werkzeuge(cfg, ansage=lambda t: None)
    aufrufe = []

    def fake_ha(methode, pfad, **kw):
        aufrufe.append(pfad)
        if pfad.startswith("/api/states/sensor.netz"):
            return {"state": str(netz_w), "attributes": {"unit_of_measurement": einheit}}
        if pfad.startswith("/api/states/sensor.erzeugung"):
            return {"state": "4000", "attributes": {"unit_of_measurement": "W"}}
        if pfad.startswith("/api/states/sensor.soc"):
            return {"state": "73.4", "attributes": {}}
        if pfad.startswith("/api/history/period/"):
            eid = kw["params"]["filter_entity_id"]
            return [[{"state": str(v)} for v in verlauf]] if "netz" in eid else [[{"state": "4000"}]]
        raise AssertionError(pfad)

    w._ha = fake_ha
    heute = datetime.now(w.zone)
    stunden = [(heute.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00")
               for h in range(48)]
    abfragen = []

    def meteo(req):
        abfragen.append(dict(req.url.params))
        gti = [800.0 if 9 <= (h % 24) <= 15 else 0.0 for h in range(48)]
        return httpx.Response(200, json={"hourly": {"time": stunden, "global_tilted_irradiance": gti},
                                         "daily": {"sunset": [heute.strftime("%Y-%m-%dT16:30")]}})

    w.http = httpx.Client(transport=httpx.MockTransport(meteo))
    return w, aufrufe, abfragen


def test_werkzeug_ohne_sensor_meldet_einrichtung(cfg):
    w, _, _ = _werkzeuge(cfg)
    assert "strom_ueberschuss_pruefen" in [d["name"] for d in w.definitionen()]
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "waschmaschine"}))
    assert "strom.zaehler_sensor" in e["fehler"]


def test_werkzeug_rechnet_mit_ha_und_prognose(cfg):
    cfg["strom"].update(zaehler_sensor="sensor.netz", erzeugung_sensor="sensor.erzeugung", speicher_sensor="sensor.soc")
    w, aufrufe, abfragen = _werkzeuge(cfg)
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "Wäsche"}))
    assert e["ueberschuss_jetzt_w"] == 3000          # Mittel aus -2800, -3200, -3000 → Einspeisung 3000 W
    assert e["erzeugung_jetzt_w"] == 4000 and e["speicher_prozent"] == 73
    assert e["geraet"]["kwh"] == 1.0 and e["geraet"]["name"] == "Wäsche"
    assert e["urteil"] in ("ja", "geht", "nein")
    assert abfragen[0]["hourly"] == "global_tilted_irradiance" and abfragen[0]["tilt"] == "30"
    assert not w.aktion_ausgefuehrt                  # reine Abfrage → Nachfrage bleibt möglich


def test_werkzeug_kw_und_vorzeichen(cfg):
    cfg["strom"].update(zaehler_sensor="sensor.netz", vorzeichen="einspeisung_positiv", mittel_minuten=5)
    w, _, _ = _werkzeuge(cfg, netz_w=2.5, einheit="kW", verlauf=(2.5,))
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "trockner"}))
    assert e["ueberschuss_jetzt_w"] == 2500
    assert e["geraet"]["kwh"] == 1.5


def test_werkzeug_mehrere_dachflaechen(cfg):
    cfg["strom"].update(zaehler_sensor="sensor.netz",
                     flaechen=[{"kwp": 8.5, "neigung": 35, "ausrichtung": -90},
                               {"kwp": 8.5, "neigung": 35, "ausrichtung": 90}])
    w, _, abfragen = _werkzeuge(cfg)
    w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "spuelmaschine"})
    assert [a["azimuth"] for a in abfragen] == ["-90", "90"]


def test_werkzeug_unbekanntes_geraet_mit_angaben(cfg):
    cfg["strom"].update(zaehler_sensor="sensor.netz")
    w, _, _ = _werkzeuge(cfg)
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "Auto laden", "kwh": 10, "stunden": 4}))
    assert e["geraet"]["kwh"] == 10.0 and e["geraet"]["stunden"] == 4.0


# ---------------------------------------------------------------- Schwellen-Modus (Alexa-Skill)

from zoneinfo import ZoneInfo  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
MITTAG = datetime(2026, 6, 20, 12, 0, tzinfo=TZ)
SOMMER = strom.Sonne(oben=True, untergang=datetime(2026, 6, 20, 21, 40, tzinfo=TZ),
                  aufgang=datetime(2026, 6, 21, 5, 10, tzinfo=TZ))


def _vh(*eintraege):
    """Vorhersage ab der nächsten vollen Stunde: (zustand, wolken, regen) je Stunde."""
    return [{"datetime": (MITTAG + timedelta(hours=i + 1)).isoformat(), "condition": z,
             "cloud_coverage": w, "precipitation": r} for i, (z, w, r) in enumerate(eintraege)]


def test_schwelle_ja_wetter_bleibt_gut():
    e = strom.schwellen_check(-2300, 1500, "sunny", 5, _vh(("sunny", 0, 0), ("sunny", 10, 0)), SOMMER, MITTAG)
    assert e["urteil"] == "ja"
    assert e["antwort"] == ("Ja, gerade werden 2300 Watt Strom ins Netz eingespeist. "
                            "Das Wetter bleibt die nächsten zwei Stunden gut, du kannst loslegen.")


def test_schwelle_ja_aber_regen_kommt():
    e = strom.schwellen_check(-2000, 1500, "sunny", 10, _vh(("rainy", 90, 2.0)), SOMMER, MITTAG)
    assert e["antwort"].endswith("Aber in etwa einer Stunde soll es regnen. Starte am besten sofort.")


def test_schwelle_noch_nicht_es_klart_auf():
    e = strom.schwellen_check(-400, 1500, "cloudy", 90, _vh(("sunny", 10, 0)), SOMMER, MITTAG)
    assert e["urteil"] == "noch_nicht"
    assert e["antwort"] == ("Noch nicht. Gerade gibt es nur 400 Watt Überschuss, für die Waschmaschine wären "
                            "1500 Watt gut. Aber in etwa einer Stunde soll es aufklaren. Warten lohnt sich.")


def test_schwelle_nein_netzbezug_sonne_scheint():
    e = strom.schwellen_check(800, 1500, "sunny", 0, _vh(("sunny", 0, 0)), SOMMER, MITTAG)
    assert e["urteil"] == "nein"
    assert "Gerade werden 800 Watt aus dem Netz bezogen." in e["antwort"]
    assert "im Haus wird gerade viel Strom verbraucht" in e["antwort"]


def test_schwelle_sonne_weg_abends():
    abend = datetime(2026, 12, 12, 19, 0, tzinfo=TZ)
    winter = strom.Sonne(oben=False, untergang=datetime(2026, 12, 13, 16, 25, tzinfo=TZ),
                      aufgang=datetime(2026, 12, 13, 8, 15, tzinfo=TZ))
    e = strom.schwellen_check(350, 1500, "clear-night", 0, [], winter, abend)
    assert e["antwort"] == ("Nein. Gerade werden 350 Watt aus dem Netz bezogen. "
                            "Die Sonne ist für heute weg, es lohnt sich nicht mehr zu warten.")


def test_schwelle_keine_daten():
    e = strom.schwellen_check(None, 1500, "sunny", 0, [], SOMMER, MITTAG)
    assert e["antwort"] == "Ich bekomme gerade keine Daten vom Stromzähler."


def test_schwelle_ohne_vorhersage():
    e = strom.schwellen_check(-1800, 1500, "sunny", 0, None, SOMMER, MITTAG)
    assert e["antwort"].endswith("Du kannst loslegen. Die Wettervorhersage konnte ich allerdings nicht abrufen.")


def test_schwelle_tiefe_sonne_vor_untergang():
    spaet = datetime(2026, 6, 20, 20, 50, tzinfo=TZ)
    e = strom.schwellen_check(-1600, 1500, "sunny", 0, [], SOMMER, spaet)
    assert e["urteil"] == "ja"


def _ha_schwelle(cfg, netz="-1900", schwelle="1700", wetter_ok=True):
    cfg["strom"].update(modus="schwelle", zaehler_sensor="sensor.zahler_411_kpl_leistung",
                     wetter_entity="weather.forecast_home_2", schwelle_entity="input_number.waesche_schwelle_watt")
    w = Werkzeuge(cfg, ansage=lambda t: None)
    jetzt = datetime.now(w.zone)
    aufrufe = []

    def fake_ha(methode, pfad, **kw):
        aufrufe.append((methode, pfad, kw.get("json")))
        if pfad == "/api/states/sensor.zahler_411_kpl_leistung":
            return {"state": netz, "attributes": {"unit_of_measurement": "W"}}
        if pfad == "/api/states/input_number.waesche_schwelle_watt":
            return {"state": schwelle}
        if pfad == "/api/states/weather.forecast_home_2":
            return {"state": "sunny", "attributes": {"cloud_coverage": 5}}
        if pfad.startswith("/api/services/weather/get_forecasts"):
            if not wetter_ok:
                raise httpx.ConnectError("weg")
            return {"changed_states": [], "service_response": {"weather.forecast_home_2": {"forecast": [
                {"datetime": (jetzt + timedelta(minutes=40)).isoformat(), "condition": "sunny",
                 "cloud_coverage": 0, "precipitation": 0}]}}}
        if pfad == "/api/states/sun.sun":
            return {"state": "above_horizon", "attributes": {
                "next_setting": (jetzt + timedelta(hours=6)).isoformat(),
                "next_rising": (jetzt + timedelta(hours=20)).isoformat()}}
        raise AssertionError(pfad)

    w._ha = fake_ha
    return w, aufrufe


def test_werkzeug_schwellenmodus_wie_alexa(cfg):
    w, aufrufe = _ha_schwelle(cfg)
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "waschmaschine"}))
    assert e["urteil"] == "ja" and e["schwelle_w"] == 1700          # Schwelle aus input_number
    assert e["antwort"].startswith("Ja, gerade werden 1900 Watt Strom ins Netz eingespeist.")
    post = [a for a in aufrufe if a[0] == "POST"][0]
    assert post[1].endswith("?return_response") and post[2] == {"entity_id": "weather.forecast_home_2", "type": "hourly"}


def test_werkzeug_schwellenmodus_trockner_eigene_schwelle_und_wetterausfall(cfg):
    w, _ = _ha_schwelle(cfg, netz="-500", wetter_ok=False)
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "Trockner"}))
    assert e["schwelle_w"] == 800 and "für den Trockner wären 800 Watt gut" in e["antwort"]


def test_werkzeug_schwellenmodus_zaehler_offline(cfg):
    w, _ = _ha_schwelle(cfg, netz="unavailable")
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "waschmaschine"}))
    assert e["antwort"] == "Ich bekomme gerade keine Daten vom Stromzähler."


def test_ohne_geraet_aktueller_bezug(cfg):
    """„Wie viel Strom verbrauchen wir gerade?“ → dasselbe Werkzeug ohne Gerät, nur der Netzzähler."""
    w, aufrufe = _ha_schwelle(cfg, netz="850")
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {}))
    assert e["netz_w"] == 850 and e["bezug_w"] == 850 and e["einspeisung_w"] == 0
    assert e["antwort"] == "Gerade werden 850 Watt aus dem Netz bezogen."
    assert [a[1] for a in aufrufe] == ["/api/states/sensor.zahler_411_kpl_leistung"]   # kein Wetter, keine Sonne
    assert not w.aktion_ausgefuehrt


def test_ohne_geraet_einspeisung_kw_und_vorzeichen(cfg):
    w, _ = _ha_schwelle(cfg, netz="-1.25")
    w._ha = lambda m, p, **kw: {"state": "-1.25", "attributes": {"unit_of_measurement": "kW"}}
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {"geraet": "  "}))
    assert e["einspeisung_w"] == 1250 and e["antwort"] == "Gerade werden 1250 Watt ins Netz eingespeist."
    cfg["strom"]["vorzeichen"] = "einspeisung_positiv"
    w._ha = lambda m, p, **kw: {"state": "300", "attributes": {"unit_of_measurement": "W"}}
    assert json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {}))["netz_w"] == -300


def test_ohne_geraet_mit_erzeugung_hausverbrauch(cfg):
    w, _ = _ha_schwelle(cfg)
    cfg["strom"]["erzeugung_sensor"] = "sensor.erzeugung"
    werte = {"/api/states/sensor.zahler_411_kpl_leistung": "-400", "/api/states/sensor.erzeugung": "2400"}
    w._ha = lambda m, p, **kw: {"state": werte[p], "attributes": {"unit_of_measurement": "W"}}
    e = json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {}))
    assert e["erzeugung_w"] == 2400 and e["hausverbrauch_w"] == 2000
    assert e["antwort"].endswith("Die Anlage erzeugt 2400 Watt, im Haus werden 2000 Watt verbraucht.")


def test_ohne_geraet_zaehler_offline(cfg):
    w, _ = _ha_schwelle(cfg, netz="unavailable")
    assert json.loads(w.ausfuehren("strom_ueberschuss_pruefen", {}))["antwort"] == \
        "Ich bekomme gerade keine Daten vom Stromzähler."


def test_geraet_ist_optional_und_verbrauchsfragen_waehlen_das_werkzeug(cfg):
    from assistent.gehirn import werkzeuge_fuer

    w = Werkzeuge(cfg, ansage=lambda t: None)
    d = next(x for x in w.definitionen() if x["name"] == "strom_ueberschuss_pruefen")
    assert d["input_schema"]["required"] == [] and "Wie viel Strom verbrauchen wir gerade" in d["description"]
    for frage in ("Wie hoch ist der Verbrauch gerade?", "Speisen wir gerade ein?", "Wie viel Watt ziehen wir?"):
        assert "strom_ueberschuss_pruefen" in [x["name"] for x in werkzeuge_fuer(frage, w.definitionen(), set())]
