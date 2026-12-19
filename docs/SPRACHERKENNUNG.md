# Spracherkennung ohne Groq

## Auf dem Pi: Vosk

Webinterface → Einstellungen → Spracherkennung → „Vosk (auf dem Pi)“ → Übernehmen. Lädt einmal das kleine deutsche
Modell (`vosk-model-small-de-0.15`, ca. 45 MB, Apache 2.0) nach `modelle/vosk-de/`, braucht laut Hersteller rund
300 MB RAM und prüft es mit einem Testsatz. Gut für kurze Befehle, bei freien Fragen und Namen deutlich ungenauer.
Ohne Satzzeichen und Großschreibung – das stört den KI-Agenten in der Regel nicht.

# Auf dem eigenen PC

Der Pi schickt die Aufnahme dann an `stt_server/server.py` auf deinem PC statt in die Cloud. Die Aufnahmen
werden dort weder gespeichert noch protokolliert. Ist der PC aus, versteht der Assistent nichts – er weicht
bewusst nicht heimlich auf die Cloud aus.

Auf einem Debian-Server (z. B. Proxmox-Container) als Dienst, mit Parakeet oder Vosk: [SPRACHSERVER.md](SPRACHSERVER.md).

## Auf dem PC (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File stt_server\\starten.ps1
```

- Standard ist **Parakeet v3** (int8, Prozessor, ca. 670 MB, braucht etwa 2 GB RAM). Erkennt die Sprache selbst.
- `--motor whisper` nimmt Whisper large-v3-turbo mit fest eingestelltem Deutsch.
- `--motor vosk` nimmt das kleine Vosk-Modell wie auf dem Pi (braucht `pip install vosk`, lädt das Modell selbst).
- Port 8090. Beim ersten Start fragt die Windows-Firewall: im privaten Netz zulassen.
- Soll er einen Schlüssel verlangen: vorher die Umgebungsvariable `STT_API_KEY` setzen.

## Auf dem Pi

Webinterface → Einstellungen → Spracherkennung → „Eigener Server“ → `http://<PC>:8090/v1` → Testen und übernehmen.
