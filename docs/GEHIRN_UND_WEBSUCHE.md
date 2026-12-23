# Gehirn, Websuche und Systemprompt

## Eigener Server (empfohlen), Claude oder OpenAI

Das Gehirn läuft am besten **lokal auf einem eigenen Server im Heimnetz** (`gehirn: lokal`). Claude und OpenAI sind
die Alternativen für den, der Cloud-Dienste nutzen möchte.

| | `gehirn: lokal` (eigener Server) | `gehirn: claude` | `gehirn: openai` |
|---|---|---|---|
| Qualität | hängt vom Modell ab | sehr gut, versteht auch vage Wünsche | gut bis sehr gut, je nach Modell |
| Kosten | Strom | pro Anfrage (API), Websuche extra | pro Anfrage (API) |
| Websuche | eigene: SearXNG (oder DuckDuckGo) | Anthropic-Websuche eingebaut (`claude.websuche`) | eigene: SearXNG (oder DuckDuckGo) |
| Datenschutz | bleibt im Haus (mit lokaler Spracherkennung, siehe [SPRACHSERVER.md](SPRACHSERVER.md), vollständig) | Text geht zu Anthropic | Text geht zu OpenAI |
| Schlüssel | ggf. `LOKAL_API_KEY` | `ANTHROPIC_API_KEY` | `OPENAI_API_KEY` |

**Modell wählen:** Im Webinterface unter Einstellungen → KI-Agent gibt es das Feld „Modell“. Umstellen geht auch in der Handy-App unter Einstellungen → KI-Modell. Beim eigenen Server
gilt der Name wie beim Server (`GET /v1/models`); bei Claude bzw. OpenAI fragt der
Pi die Liste bei Anthropic bzw. OpenAI ab (braucht den Schlüssel; ohne ihn steht eine kurze Standardliste da), unter
„Anderes Modell …“ geht auch ein eigener Name. Ohne eigene Wahl gelten `claude-haiku-5-5` bzw. `gpt-4.1-mini`.

### Eigener Server (OpenAI-kompatibel, empfohlen)

```yaml
gehirn: lokal
lokal:
  url: http://192.168.100.100:8080/v1
  modell: Qwen4-35B-NVFP4          # exakt wie beim Server (GET /v1/models)
  max_tokens: 800
  denken: aus                      # schnell; an = sorgfältiger, langsamer; websuche = nur beim Suchen
```

Anforderungen an den Server: `/v1/chat/completions` mit **Streaming**. Getestet mit Basalt + Qwen4 (MoE,
~3 B aktiv) und auf Unsloth Studio (llama.cpp) mit Nemotron-3.5-Bolt-E4B, Qwen3.5-4B/-2B, Gemma 4 E4B
und Qwen2.5-1.5B. `<think>…</think>` im Text und `reasoning_content` werden herausgefiltert und nie vorgelesen, ebenso übrig
gebliebene Marken wie ein einzelnes `</think>` oder `</tool_call>`.

#### Andere und kleine Modelle

Das Gehirn passt sich selbst an; einstellen muss man meist nichts (Schalter in [KONFIGURATION.md](KONFIGURATION.md)):

- **Werkzeuge als Text** (`werkzeuge: auto`): Einmal beim Start (beim Aufwärmen, bei Basalt rund 2 s) schickt es
  dieselbe kurze Anfrage mit und ohne Werkzeugliste. Rechnet der Server beide Male gleich viele Tokens, gibt er die Werkzeuge gar nicht ans Modell
  (z. B. llama.cpp ohne `--jinja`). Dann probiert es, ob der Server die Werkzeuge über ein Feld der
  **Modellvorlage** annimmt (`chat_template_kwargs`, Feld aus `vorlage_felder`, Standard `xml_tools`): Wird die
  Anfrage damit länger, gehen sie künftig so ans Modell (`werkzeuge: vorlage`) – im
  Wortlaut, auf den das Modell trainiert ist. Sonst stehen sie im Systemprompt. In beiden Fällen werden Aufrufe
  aus dem Text gelesen. Auch sonst erkennt es Aufrufe im Text: `<tool_call>{…}</tool_call>` (auch `< tool_call >`),
  nacktes JSON, JSON hinter fremden Marken (`<tools> {…}`, `<timer_stellen> {…}`), einfache Anführungszeichen und
  `name{schluessel: wert}`. Jeder solche Aufruf wird gegen das Schema des Werkzeugs geprüft (unbekannte Felder weg,
  Typen angeglichen); passt er nicht, wird er nicht ausgeführt. Nichts davon wird vorgelesen, ebenso wenig nachgeplapperte Hinweise
  wie „[Stand jetzt …]“, „Ergebnis von websuche“, eine Zeile nur mit „### Ergebnis“ oder eine Marke `**tool_call**`. Gleiche Aufrufe in einer Antwort laufen nur einmal
  (höchstens 6, `smarthome_steuern` bis 40). Bleiben Aufrufe übrig, gibt es keinen Bestätigungston, und das Modell macht
  weiter; vorher gingen bei „alles Licht aus außer …“ nur 6 von 13 Lampen aus (23.12.2026).
- **Platzhalter statt Adressen:** Schreibt ein kleines Modell „findest du hier: [verlinke die URL]“ oder „Hier ist der
  Auszug: [auszug vom Rezept]“, setzt `platzhalter_fuellen` am Ende die echte Adresse bzw. den Auszug aus den
  Suchtreffern ein – vom Treffer, dessen Titel am besten zum Satz davor passt. Ohne Treffer fällt der Platzhalter weg.
  App und Webinterface zeigen am Ende diese Fassung (Ereignis `fertig`), auch der Verlauf bekommt sie. Log:
  `Platzhalter in der Antwort ersetzt`.
- **Ein Werkzeug pro Runde** (nur Kompaktmodus): Schreibt ein kleines Modell mehrere Aufrufe in eine Antwort, läuft
  nur der erste (mehrere `smarthome_steuern` laufen zusammen); danach sieht es das Ergebnis und entscheidet neu. Aufrufe, die in dieser Frage schon liefen, werden
  übersprungen; wiederholt es nur noch Altes, wird es einmal gebeten zu antworten, sonst ist Schluss. Ein 3B-Modell schrieb
  bei „Musik aus, such ein Rezept für Apfelkuchen und setz alles auf die Einkaufsliste“ 19 Aufrufe auf einmal – das
  Rezept suchte es nie, die Liste füllte es mit Erfundenem. Mehrstufige Aufgaben bleiben für so kleine Modelle schwer;
  so bekommen sie wenigstens nach jedem Schritt das Ergebnis zu sehen. Große Modelle rufen weiter mehrere Werkzeuge in
  einer Runde auf.
- **Uhrzeiten rechnet das Programm** (`timer_zeit_pruefen`, `timerliste.sekunden_bis`): „Wecker auf 7 Uhr“ geht als
  `uhrzeit` ans Werkzeug. Nemotron E4B rechnete die Sekunden selbst aus und traf 7 Uhr in 12 Versuchen nie; auch
  „Viertelstunde“ (15 statt 900 Sekunden) kommt jetzt aus dem Satz. Sagt das Modell nach dem Timer nichts, wird das
  Ergebnis des Werkzeugs vorgelesen (22.12.2026).
- **Denkphase** (`denken: auto`): Bei kleinen Modellen (Kompaktmodus) aus – `enable_thinking: false` und `/no_think`.
- **Denken nur bei Websuche** (`denken: websuche`): sonst aus, aber an bei Fragen nach Aktuellem („Neues“,
  „Nachrichten“, „Rezept“, „Preis“ …), Suchaufträgen („such mir …“, „im Internet“) und Faktenfragen – und in jedem
  Schritt nach einer Suche, also beim Lesen und Zusammenfassen der Treffer. Log: `Denkphase an (Websuche)`.
  Test am 21.12.2026 (je Modell mit Denken aus/an, 11 Fragen mit Websuche, Ketten, Wetter und Licht): Mit Denken lasen
  Nemotron E4B, Qwen3.5-4B und Gemma 4 E4B Seiten öfter selbst (`webseite_lesen`), trugen echte Mengen statt
  Zutaten aus dem Auszug ein und fassten konkrete Fakten zusammen; Qwen ohne Denken suchte bei „Was gibt es Neues
  von der ESA?“ gar nicht erst. Ohne Bezug zur Suche schadete das Denken: Nemotron und Gemma fragten beim Wetter
  nach dem Standort, statt das Werkzeug aufzurufen, Gemma und Qwen verteidigten beim Einwand erfundene Werte, und
  jede Antwort dauerte 2–5× so lange. Qwen3.5 denkt nur mit `enable_thinking: true`, Nemotron nur ohne `reasoning_effort: none` – beides schickt
  der Assistent je nach `denken` selbst, einstellen muss man nur `denken`.
  Für einen Sprachassistenten kostet das Denken vor allem Zeit.
- **Kompaktmodus** (`kompakt: auto`): Modelle bis 8 Mrd. Parameter (laut Modellname: `Qwen3.5-2B`, `…-E4B`,
  `Qwen2.5-1.5B`) bekommen einen kurzen Systemprompt, aber alle Werkzeuge. Mit dem vollen
  Prompt übernahm ein 3B-Modell Beispielsätze und rief bei „Licht im Büro aus“ 24-mal „Heizung im Flur auf 18 Grad“ auf.
  Eine eigene `systemprompt.txt` gilt im Kompaktmodus nicht, `zusatz_regeln` schon. Die Systemprompt-Karte im
  Webinterface warnt deshalb, wenn das eingestellte Modell im Kompaktmodus läuft.
  Den Minimalprompt für Aufträge (nächster Absatz) ersetzt `systemprompt_klein.txt`, zu bearbeiten unter
  System → Kleiner Prompt (Platzhalter `{name}`, `{ort_text}`, `{persoenlichkeit}`, höchstens 4000 Zeichen).
  **Bei Aufträgen** (zur Frage passen Werkzeuge außer der Websuche, oder ein Pflicht-Auftrag wie „Such im Internet“)
  bekommt das Modell nur einen Minimalprompt – „Du bist ein Sprachassistent im Wohnzimmer. Antworte kurz auf
  Deutsch.“ – und die Frage ohne „[Stand jetzt …]“ (dann gelten auch `zusatz_regeln` nicht). Gemessen mit einem 3B-Modell
  am 19.12.2026, je 3 Versuche mit Licht an/aus, Licht 50 %, Musik und Nachrichtensuche: mit dem Kompakt-Prompt
  2 von 12 sofortigen Werkzeugaufrufen, ohne den Zusatz 7, mit dem Minimalprompt 12 von 12 – und dabei Befehle, die
  Home Assistant versteht („Dimme das Licht im Büro auf 50 Prozent“ statt „Licht im Büro 50%“).
- **Alle Werkzeuge statt Schlagwortfilter** (`werkzeug_filter: false`): Bis zum 21.12.2026 bekamen kleine Modelle nur
  Werkzeuge, deren Schlagwort in der Frage stand. „Wird es heute regnen“ passte nicht, das Modell konnte nur im Netz
  suchen. Messung am 21.12.2026 mit 50 Fragen und Werkzeug-Attrappen, Anteil mit richtigem ersten Werkzeug:

  | | Nemotron E4B | Qwen3.5-2B | Qwen4-35B |
  |---|---|---|---|
  | Schlagwortfilter, kurzer Prompt | 78 % | 74 % | 72 % |
  | Filter, ohne Treffer alle Werkzeuge | 87 % | 77 % | 90 % |
  | **alle Werkzeuge, kurzer Prompt** | **91 %** | **78 %** | **94 %** |
  | alle Werkzeuge, voller Prompt | 72 % (32 Fragen) | 52 % (32 Fragen) | 94 % |

  Eine gleichbleibende Werkzeugliste kann der Server außerdem zwischenspeichern: Basalt liest sie in 34 s einmal ein,
  danach dauert eine Frage rund 1 s. Die Schlagwörter (`WERKZEUG_GRUPPEN`) dienen nur noch der Absicherung, wenn das
  Modell kein Werkzeug aufruft. Den Filter braucht höchstens ein sehr schwaches Modell wie SmolLM3.
- **Kurze Probeanfragen** beim Start (Werkzeugprüfung, Aufwärmen; 1 Token Antwort) schalten die Denkphase immer ab,
  sonst meldet Basalt „max tokens reached while thinking, no answer“.
- **Denkmodelle**: Kommt eine leere Antwort (alle Tokens fürs Denken verbraucht), fragt es einmal ohne Denkphase
  nach (`chat_template_kwargs: {enable_thinking: false}`, `/no_think`, vierfaches Token-Budget). Hilft das, bleibt
  es für dieses Modell dabei.
- **Aufträge mit Pflicht-Werkzeug**: „… auf die Einkaufsliste“, „Licht … an/aus“, „Such im Internet …“ und in der
  App „Zeig mir ein Bild …“ sind erst erledigt, wenn das passende Werkzeug lief. Bis dahin wird Text
  zurückgehalten. Behauptet das Modell „Steht auf der Liste“, ohne aufzurufen, wird das nicht vorgelesen. Es
  bekommt eine Erinnerung. Klappt es auch dann nicht, macht das Gehirn den Aufruf selbst (Notweg): den Satz an
  Home Assistant Assist, eine Websuche mit dem Thema aus dem Satz, eine Bildersuche, Musik („Spiel The Prodigy“ →
  `musik_abspielen` mit „The Prodigy“, „Spiel Musik“ → Zufall, „nächstes Lied“/„Musik aus“ → `musik_steuern`) oder,
  für die Einkaufsliste, eine zweite Anfrage nur nach einer JSON-Liste der Artikel. Steht im Satz „Link“, „URL“
  oder „Adresse“, kommt der zuletzt genannte Link dazu (auch aus der Frage davor; von Werkzeugen zählt die
  gelesene Seite, erst ohne sie der erste Suchtreffer) – vergisst das Modell ihn in der Liste, hängt das Gehirn ihn an. Ohne Notweg sagt es ehrlich, dass es nicht geklappt hat.
  Rückfragen („Welches Licht?“) gehen sofort durch.
- **Allgemeine Werkzeugwahl** (nur Kompaktmodus): Antwortet das Modell ohne Werkzeugaufruf, obwohl zur Frage passende
  Werkzeuge gehören (Gruppen wie beim Kompaktmodus, die Websuche zählt nicht), wird der Text zurückgehalten und das
  Modell einmal nur nach JSON gefragt: `{"werkzeug": …, "argumente": {…}}` oder `{"werkzeug": null}`. Das Ergebnis
  wird gegen die echten Werkzeuge geprüft: Erfundene Namen oder Argumente (z. B. `licht_befehl` mit
  `{"büro": "50"}`) und fehlende Pflichtfelder werden verworfen, Typen angeglichen. Passt es, wird das Werkzeug
  ausgeführt; war keins nötig, geht die Antwort durch; war es unbrauchbar, sagt der Assistent ehrlich, dass es nicht
  geklappt hat. Die Frage enthält nur den ersten Satz jeder Beschreibung ohne Beispiele; ein Text-Argument,
  das wörtlich in der Beschreibung steht und nicht zum Gesagten passt, gilt als abgeschrieben und wird verworfen
  (ein 3B-Modell machte aus „licht büro 50%“ sonst „Schalte das Licht im Wohnzimmer aus“). Dasselbe dient als Notweg
  für Aufträge ohne eigenen Notweg (z. B. Musik). So braucht es keine
  Satzmuster für einzelne Modelle.
  **Grenzen:** Die Werkzeugwahl rät aus einem einzelnen Satz, ohne den Verlauf. Deshalb wählt sie nie etwas
  Löschendes (`NICHT_ERZWINGEN`: Einkaufsliste entfernen/leeren, Timer und Notizen löschen, Bluetooth trennen). Bei
  einem Einwand oder einer Wieso-Frage („wieso …“, „aber du hast …“, „das ist falsch“) gibt es gar keine Wahl, die
  Antwort des Modells geht durch; bei einer echten Frage („Was steht auf der Liste?“) nur nachschauende Werkzeuge,
  nichts aus `AKTIONEN`. Höfliche Aufträge („Kannst du …?“) gelten nicht als Frage. Anlass (20.12.2026): aus
  „im Rezept steht 100g Zucker, aber du hast nur 90g auf die Liste gesetzt“ wurde `einkaufsliste_entfernen`, der
  Zucker war weg. Log: `Kompaktmodus: Einwand oder Wieso-Frage – keine erzwungene Werkzeugwahl`.
- **Richtungsprüfung**: Schickt das Modell bei „Licht im Büro aus“ den Befehl „… an“ (einmal bei einem
  Testmodell passiert), geht der gesagte Satz an Home Assistant. Gilt nur für Sätze mit einer einzigen Aktion.
- **Prüfung vor jedem Werkzeugaufruf** (alle Modelle, auch Claude und native Aufrufe, `_aufruf_pruefen`):
  - *Abgeschriebene Beispiele* werden nicht ausgeführt (dieselbe Regel wie bei der Werkzeugwahl). Ein 3B-Modell schickte
    bei „Licht im Büro auf 50 %“ das Beispiel „Dimme das Licht in der Küche auf 30 Prozent“ – die Küche ging an.
    Das Modell bekommt stattdessen den Hinweis, Raum und Werte aus dem gesagten Satz zu nehmen.
  - *Link-Platzhalter auf der Einkaufsliste* („Link zum Rezept“, „[Link …]“, „Rezeptlink“, „URL“, „Adresse“ ohne
    echte Adresse) werden durch den zuletzt genannten echten Link ersetzt: gelesene Seite, sonst der erste Treffer
    der letzten Websuche. Ist keiner bekannt, fällt der Platzhalter weg; bleibt nichts übrig, bekommt das Modell
    einen Fehler statt eines erfundenen Eintrags.

Prüfstand mit echten Modellen (Dezember 2026) – einfache Frage, Websuche mit Zusammenfassung, Licht an/aus,
„Rezept für Apfelkuchen suchen und Zutaten auf die Einkaufsliste“, Bilder in der App:

| Modell | Ergebnis |
|---|---|
| Qwen4-35B (Basalt) | alles ohne Erinnerung oder Notweg; Werkzeuge nativ, voller Prompt, erstes Wort nach rund 1 s |
| Nemotron-3.5-Bolt-E4B | alles; Werkzeuge nativ, Kompaktmodus |
| Qwen2.5-1.5B | alles, Suche und Einkaufsliste aber meist erst über den Notweg; in der App erfindet es Bild-Links und verwechselt mal das Tier im Text (die Bilder selbst stimmen) |

### Modellvergleich kleiner Modelle (20.12.2026)

Fünf Modelle auf Unsloth Studio (llama.cpp), über die App-Schnittstelle (Bilder, Antwort in Worten), Kompaktmodus,
14 Fragen je Modell: die Prüfstand-Fragen oben, „Licht im Büro auf 50 Prozent“, die Kette „Suche ein Rezept für
Erdbeerboden, setze die Zutaten auf die Einkaufsliste und schreib mir den Link hier hin“ und ein Gespräch mit Verlauf
(Rezept suchen → „verlink mir das erste rezept“ → Zutaten auf die Liste → Einwand „im Rezept steht 100g Zucker, aber
du hast nur 90g auf die Liste gesetzt“ → „wieso“ → „zeig mir ein Bild davon“).
✅ gut · ⚠️ teilweise · ❌ falsch

| Platz | Modell | Quantisierung | Größe | Licht an/aus | Licht 50 % | Websuche | Rezept → Liste | Kette | Gespräch | Einwand / „wieso“ | Bild | Notweg nötig | Zeit je Frage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF` | UD-Q3_K_XL | 5,6 GB | ✅ | ✅ | ✅ kurz | ✅ liest die Seite | ✅ alles, echter Link | ✅, nennt die Adresse aber nicht von selbst | ✅ | ✅ | nie | 0,6–2,7 s |
| 2 | `Ornith-1.5-9B-GGUF` | Q4_K_M | 6,4 GB | ⚠️ ruft erst `aktion_planen` auf, Antwort 3× wiederholt | ✅ | ✅ liest die Seite, konkrete Fakten | ✅ liest die Seite, echte Mengen | ✅ liest die Seite, echte Mengen | ⚠️ Websuche lieferte nichts – sagt das ehrlich, kein Link | ⚠️ korrigiert wirklich, beantwortet „wieso“ aber mit der Uhrzeit | ✅ | nie | 0,4–7,6 s |
| 3 | `Qwen3.5-4B-GGUF` | UD-Q4_K_XL | 3,6 GB | ✅ | ✅ | ✅ liest die Seite | ✅ | ⚠️ Zutaten nur aus dem Auszug | ✅ | ⚠️ entfernt und trägt neu ein, wirre Erklärung | ✅ | 1× Erinnerung | 0,7–3,8 s |
| 4 | `gemma-4-E4B-it-GGUF` | UD-Q4_K_XL | 6,2 GB | ✅ | ✅ | ✅ | ⚠️ fragt zurück | ⚠️ fragt zurück | ✅, nennt die Adresse nicht | ❌ behauptet eine Korrektur, ohne sie zu machen | ✅ | nie | 0,5–1,9 s |
| 5 | `Qwen3.5-2B-GGUF` | UD-Q4_K_XL | 2,0 GB | ✅ | ✅ | ⚠️ nutzt die Treffer, erfindet aber Details | ✅ aus dem Auszug | ⚠️ Link passt nicht ganz zu den Zutaten | ✅ nennt die echte Adresse | ❌ beharrt auf 90 g, widerspricht sich | ✅ | 1× Erinnerung | 0,4–5 s |

Anmerkungen:
- Qwen3.5-2B wurde am 21.12.2026 nachgetestet (mit der Link-Regel für App und Web-Chat). Bei reinem Wissen patzt
  es („Eine Spinne hat sechs Beine“). Qwen3.5-0.8B ist für den Assistenten unbrauchbar: erfundene Rezepte, Licht
  nicht geschaltet, und es leerte von sich aus die Einkaufsliste.
- Ornith-1.5-9B (auf Qwen3.5 aufgebaut) wurde am 20.12.2026 abends nachgetestet und läuft ohne Kompaktmodus
  (9 B liegt über `kompakt_bis_b`). Es erzählt seine Schritte mit („Moment, ich schau nach … Fertig.“). Ein zweiter
  Lauf mit `denken: websuche` nannte den Rezeptlink von selbst, fand im Gespräch das Rezept und erklärte den
  Einwand richtig (auf der Liste standen 110 g aus einem früheren Rezept).
- Beim Einwand stand bei Nemotron und Qwen tatsächlich 100 g auf der Liste (Seite gelesen) – „kein Fehler“ war
  dort richtig.

Selbst prüfen (nimmt `config.yaml`/`.env`; schaltet wirklich, Einkaufsliste wird danach aufgeräumt):

```bash
python -m assistent.pruefstand --licht light.buro                 # einfach, suche, an, aus, rezept
python -m assistent.pruefstand --app bild "Wie sieht ein Pangolin aus?"
python -m assistent.pruefstand --url http://192.168.100.100:1337/v1 --modell unsloth/Qwen3.5-4B-GGUF
```

Für `--url` mit Schlüssel: `LOKAL_API_KEY` in der `.env` bzw. als Umgebungsvariable setzen.

Im Log pro Anfrage: `Lokal (2.8s, erstes Wort nach 2.6s, stop, 0 Werkzeugaufrufe)`.
„Erstes Wort“ ≈ Gesamtzeit heißt: das Modell hat erst still nachgedacht (reasoning) oder der Server puffert.

**Server im LAN absichern:** Lauscht er auf `0.0.0.0`, entweder einen API-Key verlangen (dann `LOKAL_API_KEY`)
oder per Firewall nur den Pi zulassen.

### OpenAI (Cloud, Alternative)

```yaml
gehirn: openai
openai:
  modell: gpt-4.1-mini
  max_tokens: 800
```

Der Pi spricht die offizielle Schnittstelle `https://api.openai.com/v1/chat/completions` (Streaming und
Werkzeuge wie beim eigenen Server). Unterschiede: Die Antwortlänge geht als `max_completion_tokens` raus (Denkmodelle
lehnen `max_tokens` ab), und es wird nicht vorab aufgewärmt. **Für Sprache ein schnelles Modell ohne Denkphase
nehmen:** Denkmodelle (o-Reihe, gpt-5 …) überlegen erst still, das dauert; ihr Nachdenken zählt zudem in `max_tokens`
mit, bei zu kleinem Wert kommt keine Antwort. Mit `openai.extra: {reasoning_effort: minimal}` lässt sich das
abmildern (nicht jedes Modell nimmt das Feld an).

## Websuche (eigener Server und OpenAI)

Am besten läuft sie über **SearXNG im Heimnetz**: keine Cloud, keine Drosselung, Anfragen bleiben im Haus.

- `searxng` (empfohlen): eigene Metasuchmaschine im Heimnetz, zuverlässiger. **Auf dem Server, nicht auf dem Pi** (RAM).
- `duckduckgo` über das Paket `ddgs`: ohne Schlüssel, probiert mehrere Backends nacheinander
  (auto → brave, mojeek, yahoo, startpage, duckduckgo). Wird gelegentlich gedrosselt („No results found“).
  Treffer ohne vollständige Adresse werden verworfen: Im Modus `auto` lieferte ddgs 9.16 Links wie `/go/v1/…`
  ohne Host (20.12.2026). Kommt von einem Backend nur so etwas, fragt der Assistent die nächsten (Log: `… keiner mit
  vollständiger Adresse`). Dasselbe gilt für SearXNG-Treffer.
- Reserve-Kette: `anbieter: "searxng, duckduckgo"` – zuerst die eigene Suchmaschine, nur bei Ausfall DuckDuckGo.
- Im Log steht nach jeder Suche, wer geliefert hat, z. B.
  `Websuche: 5 Treffer von searxng (duckduckgo; google cse)` oder
  `Websuche: 5 Treffer von duckduckgo (ddgs-Backend auto)`.
- `webseite_lesen` holt eine Seite als Text (max. `seite_max_zeichen`), **blockiert LAN-Adressen**.
  Rezeptseiten beginnen bei den Zutaten: zuerst die Liste, die viele Seiten für Suchmaschinen mitliefern
  (schema.org `recipeIngredient`), dann der sichtbare Text ab „Zutaten“ (`assistent/rezept.py`).
- **Rezept gesucht** („Rezept“ oder „Zutaten“ in Frage oder Suchbegriff, nicht „ein paar Rezepte“): `websuche` öffnet
  gleich die ersten Treffer (höchstens 3, keine Videos) und gibt das erste lesbare Rezept im Feld `rezept` mit. Die
  Zutaten wählt und trägt weiter das Modell ein. Log: `Rezept gleich mitgegeben: …`. Messung am 22.12.2026 mit 16
  gespeicherten Rezeptseiten (8 mit, 8 ohne mitgelieferte Liste), je zweimal „Rezept für … suchen und alle Zutaten auf
  die Einkaufsliste“; richtig = mindestens 85 % der Zutaten, nichts erfunden, keine falsche Menge:

  | Modell | vorher | Sperre „öffne zuerst das Rezept“ | Rezept gleich mitgeben |
  |---|---|---|---|
  | Qwen3.5-2B | 3/32 | 12/32 | 24/32 |
  | Qwen3.5-4B | 22/32 | 29/32 | 31/32 |
  | Nemotron E4B | 17/32 | 18/32 | 31/32 |

  Die Sperre ist deshalb nicht eingebaut: Nemotron und das 2B gaben danach auf und behaupteten oft trotzdem, alles
  stehe auf der Liste.
- **Bilder (nur Handy-App):** Das Gehirn der App bekommt zusätzlich `bild_suchen` – auch mit Claude, solange
  `websuche.anbieter` nicht `aus` ist. Gesucht wird mit denselben Anbietern (SearXNG `categories=images`,
  `safesearch=1`, sonst `ddgs` Bildsuche, `safesearch=moderate`), Bild-Proxy-Adressen von SearXNG werden absolut.
  Die Bilder gehen als Ereignis `bilder` an die App; das Modell bekommt nur Anzahl und Titel, keine Adressen.
  Log: `Bildersuche: 8 Bilder von searxng für 'Hund'`.
  Sind Bilder zu sehen und war die Bildersuche der einzige Aufruf, ist die Antwort damit fertig: **nur die Bilder,
  kein Text** (das Modell wird nicht noch einmal gefragt; Log `Bilder gezeigt: Antwort ohne Text`). Im Verlauf steht
  dafür „Hier sind Bilder von …“, damit Rückfragen wissen, was zu sehen war. Findet die Suche nichts, antwortet das
  Modell wie gewohnt.
- **Videos (Handy-App und Web-Chat):** Werkzeug `video_zeigen` mit `url` (eine Video-Adresse aus den Suchtreffern –
  geht auch ohne eigene Suchanbieter) oder `anfrage` (Videosuche: SearXNG `categories=videos`, sonst `ddgs` Videos).
  `assistent/videos.py` erkennt YouTube (alle Formen, abgespielt über `youtube-nocookie.com`), Vimeo, Dailymotion und
  Mediatheken (ARD, ZDF, arte, 3sat, BR, WDR, NDR, tagesschau, KiKA, TED). Titel und Vorschaubild kommen bei Bedarf
  aus der Seite (`og:title`/`og:image`, YouTube über oEmbed). Eine YouTube-Kennung, die YouTube nicht kennt (kleine
  Modelle erfinden gern welche), ergibt keine Karte; ist Einbetten gesperrt, öffnet die Karte YouTube.
  **Nur passende Treffer:** SearXNG mischt den ersten Treffer jedes Suchdienstes nach vorn, auch wenn er nichts mit der
  Frage zu tun hat. `videos.passende` vergleicht deshalb die Titel mit den Suchwörtern und zeigt lieber weniger Videos
  als falsche (Log: `Videosuche: 41 von 60 Treffern passen nicht zu …`). Passt kein Titel wörtlich, bleiben die Treffer
  der besseren Suchdienste (ohne Bing, Dailymotion, SepiaSearch, Wikimedia Commons).
  **Erfundene Adressen:** Eine `url` gilt nur, wenn sie in der Unterhaltung vorkam (Suchtreffer, gelesene Seite, vom
  Nutzer) und zum Wunsch passt; sonst wird mit `anfrage` bzw. dem Thema der Frage gesucht (`video_adresse_pruefen`).
  Qwen3.5-4B erfand zu „wie man Brot backt“ eine Adresse, unter der „lofi hip hop radio“ läuft.
  **Adresse einer Suchseite statt Suchbegriff** (`youtube.com/results?search_query=…`, macht Qwen3.5-2B): wird zur
  Videosuche nach diesem Begriff, bei Video-Wünschen auch, wenn das Modell sie mit `webseite_lesen` öffnen will.
  **Liest das Modell eine Video-Seite mit `webseite_lesen`** („öffne doch mal so einen Link“), kommt das Video von
  selbst als Karte dazu, und das Werkzeug-Ergebnis sagt dem Modell, dass es zu sehen ist (Log vom 21.12.2026: vorher
  fasste es nur den Text der ARD-Mediathek-Seite zusammen). Log: `Video-Seite gelesen: Karte gezeigt (ARD Mediathek)`.
  Wie bei Bildern: Nur `video_zeigen` aufgerufen → nur die Karten, kein Text, im Verlauf „Hier ist das Video „…“.“
  **Video-Wunsch + Websuche:** Klingt die Frage nach Video („Video“, „Doku“, „Dokumentation“, „Reportage“,
  „Tutorial“, „YouTube“, „Mediathek“ …) und liefert `websuche` Video-Adressen, kommen die ersten 3 von selbst als
  Karten dazu; das Ergebnis sagt dem Modell, dass sie zu sehen sind (Log: `Websuche: 2 Videos gezeigt`). Ein Video-Auftrag
  gilt damit als erledigt. Ausgelassen werden Videos, die zum Teil vor dem Video-Wunsch gehören („Rezept für
  Apfelkuchen … und danach ein Video von The Offspring“: kein Apfelkuchen-Video).
  **Kleine Modelle (Kompaktmodus):** „Such mir eine Doku …“, „poste das Video hier rein / in den Chat“ sind Aufträge
  für `video_zeigen`. Ruft das Modell nichts auf, nimmt der Notweg zuerst ein Video aus dem Verlauf (Suchtreffer und
  gelesene Seiten): das mit den meisten gemeinsamen Wörtern im Titel („von dem Airbus A350“), bei Rückbezug („das
  Video“, „hier rein“, „vorhin“) sonst das neueste; erst ohne Treffer im Verlauf wird gesucht. In der App sagen
  Minimal- und Kompakt-Prompt, dass Bilder und Videos gezeigt werden können („Sag nie, dass das nicht geht“) – nur,
  wenn das Werkzeug in dieser Runde angeboten wird, und ohne Werkzeugnamen (mit „Bilder (bild_suchen)“ schrieb das
  Modell `<bild_suchen>Flugzeugbau</bild_suchen>` bzw. `bild_suchen(query="heutiges wetter")` in den Text). Solche Zeilen führt das Gehirn
  aus, wenn das Werkzeug angeboten ist, sonst verwirft es sie (Log `Unbekannter Aufruf im Text verworfen`). Sonst
  antwortete Nemotron E4B „Ich kann Videos nicht einbetten, da ich ein Textassistent bin“ (21.12.2026). Der Lautsprecher
  bekommt diesen Satz und das Werkzeug nie: Er hat keinen Bildschirm.

### SearXNG einrichten (Docker auf dem Server)

```bash
mkdir -p ~/searxng && cd ~/searxng
docker run -d --name searxng --restart unless-stopped -p 8888:8080 \
  -v "$PWD:/etc/searxng" searxng/searxng
# in ~/searxng/settings.yml unter search: → formats: [html, json]  eintragen, dann
docker restart searxng
curl "http://localhost:8888/search?q=test&format=json" | head -c 300
```

Dann in `config.yaml`: `websuche.anbieter: "searxng, duckduckgo"`, `searxng_url: http://<server>:8888` – oder im
Webinterface unter Einstellungen → Websuche (Suchmaschine und SearXNG-Adresse).
Ein Treffer kommt typischerweise in 1–2 s.

### Vorab-Suche

`websuche.vorab: true` (Standard): Fakten-Fragen werden erkannt (`gehirn.faktenfrage`, Regex `_FAKT_JA` /
`_FAKT_NEIN`) und **vor** dem Modellaufruf gesucht. Die Treffer werden an die Frage gehängt, aber nicht im
Verlauf gespeichert. Ohne Treffer bekommt das Modell den Hinweis, aus dem Wissen zu antworten und das zu sagen.
Fragen, die durchrutschen oder fälschlich suchen: Regex in `assistent/gehirn.py` erweitern + Test in
`tests/test_lokal.py`.

### Währungsfragen

Erkennt `waehrung.erkennen` eine Umrechnung („Wie viel Euro sind 60 Dollar?“, „Wie steht der Franken?“), holt
der Assistent den Kurs **vor** dem Modellaufruf bei der Europäischen Zentralbank und hängt ihn samt Ergebnis an
die Frage. Dazu steht der Auftrag, kein Werkzeug mehr aufzurufen und nur das Ergebnis zu nennen. So reicht ein
Modellaufruf. Ruft das Modell im Log trotzdem `wechselkurs` auf, befolgt es den Auftrag nicht.

Die Zentralbank veröffentlicht an Werktagen gegen 16 Uhr neue Kurse, am Wochenende gilt der vom Freitag. Im Log:
`Wechselkurs (0.3s): …`. Ist der Kurs nicht abrufbar, läuft die Frage wie bisher über die Websuche.

## Systemprompt

Der fertige Prompt besteht aus einer Vorlage (`SYSTEM_VORLAGE` in `gehirn.py`) mit Platzhaltern
`{name} {ort_text} {persoenlichkeit} {websuche} {smarthome} {notizen}`, den Notizen und `zusatz_regeln`.
**Je Weg verschieden:** Für die Handy-App fällt die Zeile „Du hast keinen Bildschirm …“ (`OHNE_BILDSCHIRM`) weg,
dafür kommen `APP_HINWEIS` (gelesen statt gehört), `APP_BILDER_HINWEIS` (Bilder mit `bild_suchen` zeigen) und
`APP_VIDEO_HINWEIS` (Videos mit `video_zeigen`, keine Links „öffnen“ anbieten) dazu.
Eine eigene `systemprompt.txt` behält diese Zeile am besten wörtlich, dann wird sie in der App ebenso entfernt.
Dazu kommt pro Anfrage ein Kontext (Datum/Uhrzeit, Lautstärke, laufende Timer). Das lokale Gehirn hängt ihn an
die Frage, nicht an die Systemnachricht: Die bleibt so von Frage zu Frage gleich, und der Server kann sie aus dem
Zwischenspeicher nehmen. Ob das hilft, zeigt im Log `erstes Wort nach`. Im Verlauf bleibt nur die Frage stehen, der
Kontext hängt immer nur an der aktuellen.

Warum der Kontext nötig ist: Das Modell kennt weder Datum noch Uhrzeit („morgen“, „heute Abend“, Timer, Termine,
Erinnerungen). Die **Lautstärke** kommt nur mit, wenn die Frage danach klingt („lauter“, „leiser“, „Lautstärke“) –
für „etwas lauter“ muss das Modell den jetzigen Wert kennen. Der Zusatz ist als `[Stand jetzt – nur Hintergrund …
nie erwähnen: …]` markiert (`STAND_JETZT`). Vorher stand die Lautstärke an jeder Frage, und unter einem Rezept schrieb
das Modell „Bitte beachte, dass die Uhrzeit und die Lautstärke keinen Einfluss auf die Zubereitung haben.“

| Ziel | Weg |
|---|---|
| Ein paar eigene Regeln | `assistent.zusatz_regeln` in `config.yaml` (mit `|` für mehrere Zeilen) |
| Ganzen Text selbst schreiben | Webinterface → System → Systemprompt: Vorlage bearbeiten, unten „Speichern“ (gilt ab der nächsten Frage, ohne Neustart; vorige Fassung als `systemprompt.txt.vorher`). „Eingebaute Vorlage“ + Speichern stellt zurück. Oder per Hand: `.venv/bin/python -m assistent --systemprompt-anlegen` → `systemprompt.txt` bearbeiten |
| Kurzen Prompt kleiner Modelle ändern | Webinterface → System → Kleiner Prompt, unten „Speichern“ (`systemprompt_klein.txt`, gilt ab der nächsten Frage). Kurz halten und danach Licht, Timer und Wetter ausprobieren |
| Ansehen, was ankommt | `… --systemprompt` oder Webinterface → System → Systemprompt → „Fertigen Systemprompt anzeigen“ |

Achtung: Eine eigene `systemprompt.txt` bekommt Verbesserungen an der eingebauten Vorlage **nicht** mit
(z. B. „Zahlen als Ziffern schreiben“). Nach Updates vergleichen oder Datei löschen und neu anlegen.

Wichtige Regeln, die bereits drin stehen: **mit dem Ergebnis in einem ganz kurzen Satz beginnen** (die
Sprachausgabe startet erst, wenn der erste Satz fertig ist), kurz antworten, kein Markdown, **Zahlen/Uhrzeiten/Daten als Ziffern**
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
