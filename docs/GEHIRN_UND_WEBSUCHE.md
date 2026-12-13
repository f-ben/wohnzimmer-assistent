# Gehirn, Websuche und Systemprompt

## Claude oder eigener Server

| | `gehirn: claude` | `gehirn: lokal` |
|---|---|---|
| Qualität | sehr gut, versteht auch vage Wünsche | hängt vom Modell ab |
| Kosten | pro Anfrage (API), Websuche extra | Strom |
| Websuche | Anthropic-Websuche eingebaut (`claude.websuche`) | eigene: DuckDuckGo oder SearXNG |
| Datenschutz | Text geht zu Anthropic | bleibt im Haus (STT trotzdem bei Groq, falls nicht lokal) |
| Schlüssel | `ANTHROPIC_API_KEY` | ggf. `LOKAL_API_KEY` |

### Eigener Server (OpenAI-kompatibel)

```yaml
gehirn: lokal
lokal:
  url: http://192.168.100.100:8080/v1
  modell: Qwen4-35B-NVFP4          # exakt wie beim Server (GET /v1/models)
  max_tokens: 800
  extra:
    reasoning_effort: none           # schnell; "low" = sorgfältiger, 1–2 s langsamer
```

Anforderungen an den Server: `/v1/chat/completions` mit **Streaming** und **Tool-Calling** (`tools`,
`tool_calls`). Getestet mit Basalt + Qwen (MoE, ~3 B aktiv). `<think>…</think>` im Text und `reasoning_content`
werden herausgefiltert und nie vorgelesen.

Im Log pro Anfrage: `Lokal (2.8s, erstes Wort nach 2.6s, stop, 0 Werkzeugaufrufe)`.
„Erstes Wort“ ≈ Gesamtzeit heißt: das Modell hat erst still nachgedacht (reasoning) oder der Server puffert.

**Server im LAN absichern:** Lauscht er auf `0.0.0.0`, entweder einen API-Key verlangen (dann `LOKAL_API_KEY`)
oder per Firewall nur den Pi zulassen.

## Websuche (nur lokales Gehirn)

- `duckduckgo` über das Paket `ddgs`: ohne Schlüssel, probiert mehrere Backends nacheinander
  (auto → brave, mojeek, yahoo, startpage, duckduckgo). Wird gelegentlich gedrosselt („No results found“).
- `searxng`: eigene Metasuchmaschine, zuverlässiger. **Auf dem Server, nicht auf dem Pi** (RAM).
- Reserve-Kette: `anbieter: "searxng, duckduckgo"`.
- `webseite_lesen` holt eine Seite als Text (max. `seite_max_zeichen`), **blockiert LAN-Adressen**.

### SearXNG einrichten (Docker auf dem Server)

```bash
mkdir -p ~/searxng && cd ~/searxng
docker run -d --name searxng --restart unless-stopped -p 8888:8080 \
  -v "$PWD:/etc/searxng" searxng/searxng
# in ~/searxng/settings.yml unter search: → formats: [html, json]  eintragen, dann
docker restart searxng
curl "http://localhost:8888/search?q=test&format=json" | head -c 300
```

Dann in `config.yaml`: `websuche.anbieter: "searxng, duckduckgo"`, `searxng_url: http://<server>:8888`.
Ein Treffer kommt typischerweise in 1–2 s.

### Vorab-Suche

`websuche.vorab: true` (Standard): Fakten-Fragen werden erkannt (`gehirn.faktenfrage`, Regex `_FAKT_JA` /
`_FAKT_NEIN`) und **vor** dem Modellaufruf gesucht. Die Treffer werden an die Frage gehängt, aber nicht im
Verlauf gespeichert. Ohne Treffer bekommt das Modell den Hinweis, aus dem Wissen zu antworten und das zu sagen.
Fragen, die durchrutschen oder fälschlich suchen: Regex in `assistent/gehirn.py` erweitern + Test in
`tests/test_lokal.py`.

## Systemprompt

Der fertige Prompt besteht aus einer Vorlage (`SYSTEM_VORLAGE` in `gehirn.py`) mit Platzhaltern
`{name} {ort_text} {persoenlichkeit} {websuche} {smarthome} {notizen}`, den Notizen und `zusatz_regeln`.
Dazu kommt pro Anfrage ein Kontext (Datum/Uhrzeit, Lautstärke, laufende Timer).

| Ziel | Weg |
|---|---|
| Ein paar eigene Regeln | `assistent.zusatz_regeln` in `config.yaml` (mit `|` für mehrere Zeilen) |
| Ganzen Text selbst schreiben | `.venv/bin/python -m assistent --systemprompt-anlegen` → `systemprompt.txt` bearbeiten |
| Ansehen, was ankommt | `… --systemprompt` oder Webinterface → Einstellungen → Systemprompt |

Achtung: Eine eigene `systemprompt.txt` bekommt Verbesserungen an der eingebauten Vorlage **nicht** mit
(z. B. „Zahlen als Ziffern schreiben“). Nach Updates vergleichen oder Datei löschen und neu anlegen.

Wichtige Regeln, die bereits drin stehen: kurz antworten, kein Markdown, **Zahlen/Uhrzeiten/Daten als Ziffern**
(der Pi spricht sie richtig aus), **keine Anglizismen** (die deutsche Stimme spricht sie falsch), Fakten nachschauen
statt raten, nach ausgeführten Aktionen keine Anschlussfrage.

## Aussprache korrigieren

```yaml
tts:
  aussprache:
    Showbiz: Showgeschäft     # Wort ersetzen
    Toyota: Tojota            # Aussprache per Lautschrift erzwingen
```

Ganze Wörter, Groß/klein egal, längere Einträge zuerst.
