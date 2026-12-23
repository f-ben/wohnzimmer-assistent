Machen wir einen vollständigen Durchlauf mit konkreten JSON-Daten. Ich zeige dir genau, was zwischen Benutzer → KI → Python → Home Assistant → KI → Python übertragen wird.

Wir nehmen einen etwas anspruchsvolleren Sprachbefehl:
„Schalte im Badezimmer alle Lampen aus, aber lass die kleine Spiegellampe an.“

Die Beispieldaten sind simuliert, aber so würde ich die Schnittstellen in deinem Projekt gestalten.

# 1. Spracheingabe → KI
Der Benutzer spricht. Die Sprache wird zunächst in Text umgewandelt.
Benutzereingabe

„Schalte im Badezimmer alle Lampen aus, aber lass die kleine Spiegellampe an.“
Python übergibt den Text an das Qwen-Modell.

Daten an die KI:
```json
{
  "task": "parse_intent",
  "user_text": "Schalte im Badezimmer alle Lampen aus, aber lass die kleine Spiegellampe an."
}
```


# 2. KI → Python: Absicht zurückgeben
Die KI analysiert den Satz und erzeugt eine strukturierte Suchanfrage.

Antwort des Modells:
```json
{
  "intent": "control",
  "domain": "light",
  "service": "turn_off",
  "area_name": "Badezimmer",
  "scope": "all",
  "exclusions": [
    "kleine Spiegellampe"
  ]
}
```

Python bekommt diese Daten und prüft zunächst:
- Ist light erlaubt? Ja.
- Ist turn_off erlaubt? Ja.
- Ist die Anfrage verständlich? Ja.
- Ist die Bereichssuche möglich? Ja.
Noch wurde kein Gerät geschaltet.

# 3. Python → Home Assistant: Geräte suchen
Jetzt muss Python die echten Geräte finden.

Dafür benötigt es die HA-Daten. Die Suche wird bei dir erst nach manueller Freigabe ausgeführt.

HTTP-Anfrage:
```http
GET /api/states
Authorization: Bearer <HA_TOKEN>
```


Du gibst ein:
SEND


Home Assistant liefert unter anderem diese Daten:

Simulierte HA-Antwort:
```json
[
  {
    "entity_id": "light.badlicht",
    "state": "on",
    "attributes": {
      "friendly_name": "Badlicht",
      "area_id": "badezimmer"
    }
  },
  {
    "entity_id": "light.deckenlampe_bad",
    "state": "on",
    "attributes": {
      "friendly_name": "Deckenlampe Bad",
      "area_id": "badezimmer"
    }
  },
  {
    "entity_id": "light.badezimmer_stehlampe",
    "state": "on",
    "attributes": {
      "friendly_name": "Stehlampe",
      "area_id": "badezimmer"
    }
  },
  {
    "entity_id": "light.spiegel_klein",
    "state": "on",
    "attributes": {
      "friendly_name": "Kleine Spiegellampe",
      "area_id": "badezimmer"
    }
  },
  {
    "entity_id": "light.flur",
    "state": "on",
    "attributes": {
      "friendly_name": "Flurlicht",
      "area_id": "flur"
    }
  },
  {
    "entity_id": "switch.bad_spiegelheizung",
    "state": "on",
    "attributes": {
      "friendly_name": "Spiegelheizung",
      "area_id": "badezimmer"
    }
  }
]
```

Wichtig: Die area_id ist hier zur Veranschaulichung direkt in die Daten geschrieben. In einer echten Home-Assistant-Integration muss Python die Bereichszuordnung aus den entsprechenden Registries beziehungsweise einer gepflegten Zuordnung beziehen. /api/states allein liefert nicht zuverlässig die Area-ID.

# 4. Python → KI: Gefundene Geräte übergeben
Python filtert zunächst nach den erlaubten Domains und dem Badezimmer.

Die Spiegelheizung und das Flurlicht werden ausgeschlossen.

Die vier Badezimmerlampen werden der KI übergeben.

Daten an die KI:
```json
{
  "task": "select_entities",
  "original_request": "Schalte im Badezimmer alle Lampen aus, aber lass die kleine Spiegellampe an.",
  "requested_service": "turn_off",
  "candidates": [
    {
      "entity_id": "light.badlicht",
      "name": "Badlicht",
      "state": "on",
      "area": "Badezimmer"
    },
    {
      "entity_id": "light.deckenlampe_bad",
      "name": "Deckenlampe Bad",
      "state": "on",
      "area": "Badezimmer"
    },
    {
      "entity_id": "light.badezimmer_stehlampe",
      "name": "Stehlampe",
      "state": "on",
      "area": "Badezimmer"
    },
    {
      "entity_id": "light.spiegel_klein",
      "name": "Kleine Spiegellampe",
      "state": "on",
      "area": "Badezimmer"
    }
  ]
}
```

# 5. KI → Python: Konkrete Geräte auswählen
Jetzt kommt die eigentliche sprachliche Entscheidung.

Die KI versteht, dass alle Badezimmerlampen ausgeschaltet werden sollen, mit einer Ausnahme.

Antwort der KI:
```json
{
  "selected_entities": [
    "light.badlicht",
    "light.deckenlampe_bad",
    "light.badezimmer_stehlampe"
  ],
  "excluded_entities": [
    "light.spiegel_klein"
  ],
  "service": "turn_off",
  "reason": "Alle Badezimmerlampen ausschalten, außer der kleinen Spiegellampe."
}
```

Die KI hat jetzt drei Geräte ausgewählt.

Aber: Python vertraut dieser Antwort noch nicht.

# 6. Python prüft die Auswahl
Python führt `validate_selection()` aus. Prüfung -> Ergebnis
- Entity existiert in Kandidatenliste? -> Ja
- Domain ist light? -> Ja
- Gehört zum Badezimmer? -> Ja
- Service ist erlaubt? -> Ja
- Ausgeschlossene Lampe ausgewählt?	-> Nein
Damit ist die Auswahl gültig.

Wenn die KI beispielsweise `climate.bad` zurückgegeben hätte, würde Python die gesamte Auswahl ablehnen. Es würde nichts geschaltet.

# 7. Python → Benutzer: Bestätigung
Python zeigt dir die geplanten Aktionen:
Folgende Geräte werden ausgeschaltet:

- Badlicht -> Ausschalten
- Deckenlampe Bad -> Ausschalten
- Stehlampe -> Ausschalten

Nicht betroffen:
- Kleine Spiegellampe -> Bleibt an

Noch wurde keine Schaltaktion ausgeführt.

# 8. Python → Home Assistant: Schalten
Jetzt führt Python drei einzelne Service-Aufrufe aus.

Erster Aufruf:

POST /api/services/light/turn_off

```http
{
  "entity_id": "light.badlicht"
}
```

Python verlangt:
SEND

```http
Zweiter Aufruf:
{
  "entity_id": "light.deckenlampe_bad"
}
```

Wieder:
SEND

```http
Dritter Aufruf:
{
  "entity_id": "light.badezimmer_stehlampe"
}
```

Wieder:
SEND


Damit wurden drei einzelne Aktionen freigegeben. Es gibt keine automatische Statusabfrage im Anschluss.

# 9. Gesamter Datenfluss auf einen Blick
Hier ist die komplette Kommunikation als Architekturdiagramm:

BENUTZER - Sprache: „Schalte im Badezimmer alle Lampen aus, außer der kleinen Spiegellampe.“
Speech 2 Text
KI – parse_intent() - Liefert Domain, Service, Bereich und Ausnahme als JSON.
Intent-JSON
PYTHON – search_entities() - Prüft Suchparameter und fordert SEND für HA-Suche.
GET /api/states
HOME ASSISTANT - Liefert echte Zustände und Entity-Daten.
Gefilterte Kandidaten
KI – select_entities() - Wählt aus den vorgegebenen Geräten aus.
Auswahl-JSON
PYTHON – validate_selection() - Prüft jede Entity und jede Aktion unabhängig.
BENUTZER – request_confirmation() - Bestätigt die konkrete Geräteliste.
SEND je HA-Anfrage
PYTHON – execute_approved_actions() - Sendet ausschließlich die einzeln freigegebenen Aktionen.

# Ein wichtiger Architekturpunkt für die spätere Umsetzung
Ich würde zusätzlich eine eindeutige `request_id` verwenden, die Python selbst erzeugt und über alle Verarbeitungsschritte mitführt. Außerdem sollte Python die Kandidatenliste serverseitig speichern und nicht die von der KI zurückgesendeten Entity-Daten als vertrauenswürdig behandeln.

Beispielsweise:
```json
{
  "request_id": "req_20261223_0001",
  "candidate_ids": [
    "light.badlicht",
    "light.deckenlampe_bad",
    "light.badezimmer_stehlampe",
    "light.spiegel_klein"
  ]
}
```

Die KI darf später nur IDs aus genau dieser Liste zurückgeben.

Damit hast du einen nachvollziehbaren Ablauf, bei dem die KI die sprachliche Intelligenz liefert, aber niemals die technische Kontrolle über Home Assistant erhält.