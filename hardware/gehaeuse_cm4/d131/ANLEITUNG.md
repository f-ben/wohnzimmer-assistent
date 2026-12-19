# Gehäuse Wohnzimmer-Assistent flach – Druck und Montage

Zylinder Ø 131 × 87 mm für **CM4 auf Waveshare CM4-NANO + reSpeaker XVF3800 + Visaton FRS 5 X**.
Gegenüber der Pi-5-Version (Ø 140 × 138 mm) gut 40 % weniger Volumen. Aufbau wie gehabt:
Lautsprecher unten in einer geschlossenen Kammer, strahlt nach unten auf einen Schallkegel,
darüber das CM4, direkt darüber (4 mm Luft) die XVF3800 unter dem Lochgitter.

Die Elektronik liegt jetzt auf Höhe des Lochbands im Deckel – das Band lüftet das CM4 und lässt
Luft an die Mikrofon-Rückseite. Ein eigenes Lüftungsband im Körper gibt es nicht mehr.

Schmaler als Ø 131 geht es nicht: Der 90°-USB-C-Stecker am Rand der XVF3800-Platine (Ø 100)
braucht nach außen gut 12 mm Platz.

## Teile

| Datei | Anzahl | Druckausrichtung | Hinweis |
|---|---|---|---|
| `1_fuss.stl` | 1 | flach, Kegel nach oben | Vertiefungen unten für Gummifüße |
| `2_koerper.stl` | 1 | aufrecht, Schallwand auf dem Bett | 131 × 131 × 51 mm |
| `3_trennplatte.stl` | 1 | flach, Dome nach oben | trägt CM4 + CM4-NANO, **zuerst drucken** |
| `4_deckel.stl` | 1 | Lochgitter nach unten | Passung der XVF3800 prüfen |
| `4_deckel_grosse_loecher.stl` | (1) | Lochgitter nach unten | **Alternative** zu `4_deckel.stl` – nur einen der Deckel drucken. Löcher doppelt so groß (Gitter Ø4,4 statt Ø2,2, Rand Ø4,8 statt Ø2,4, eine Reihe statt zwei), Stege gleich breit; rund 50 % mehr offene Fläche im Gitter. Schraublöcher und Kabelkerbe wie beim Original |
| `4_deckel_sehr_grosse_loecher.stl` | (1) | Lochgitter nach unten | **Alternative** zu `4_deckel.stl`. Löcher nochmal doppelt so groß (4× Original: Gitter Ø8,8 mit 70 Löchern, Rand Ø9,6 mit 36 Löchern), Stege gleich breit; rund doppelt so viel offene Fläche im Gitter, dreimal so viel im Rand. Die großen Randlöcher drucken ohne Stützen, können oben aber leicht durchhängen |
| `5_klemme.stl` | 3 | flach | halten die XVF3800-Platine |

Alle Teile sind ohne Stützmaterial druckbar und als massive, geschlossene Körper geprüft
(Netz geschlossen, jede 0,2-mm-Schicht gefüllt, Volumen aus den Schichten = Volumen des Netzes).

## Druckeinstellungen

- **Material: PETG** (oder ASA)
- Schichthöhe 0,2 mm, Düse 0,4 mm, 4 Perimeter, 20 % Gyroid
- **Stützmaterial AUS** – sonst füllt der Slicer die Löcher im Mantel
- Körper: Brim 5 mm empfohlen

## Kleinteile

- 4× Schraube M3 × 25 (Fuß → Körper)
- 3× Schraube M3 × 6 (Klemmfinger)
- 4× Schraube M2,5 – Länge je nach Abstandshaltern zwischen CM4 und CM4-NANO (durch beide Platinen in die Dome)
- 2× Schraube M3 × 12 + Mutter (Lautsprecherlaschen, optional)
- 4× Gummifüße Ø 12 mm
- Silikon oder Heißkleber zum Abdichten der Lautsprecherkammer
- **USB-Kabel USB-A auf USB-C, beide Enden 90° gewinkelt, ca. 20 cm** (CM4-NANO → XVF3800)
- USB-C-Netzkabel (wird durch die Öffnung hinten eingeführt und innen eingesteckt)
- 2 Litzen ca. 20 cm + JST-Stecker für den Lautsprecher

## Montage

1. **Testpassung:** Trennplatte drucken und das CM4-NANO auflegen: Die vier Dome sitzen auf dem
   CM4-Lochbild (48 × 33 mm). Deckel drucken und die XVF3800 einlegen.
2. **Lautsprecher:** Litzen anlöten, Lautsprecher von oben in den Körper setzen (Membran nach unten),
   Laschen in den Langlöchern ausrichten, verschrauben, Rand mit Silikon abdichten.
3. **Trennplatte:** Lautsprecherkabel durch das kleine Loch, Platte auf die Leiste legen, rundum mit Silikon
   abdichten, Kabelloch mit Heißkleber verschließen. Die Kammer muss luftdicht sein.
4. **CM4 + CM4-NANO:** mittig auf die Dome schrauben. Der USB-C-Netzstecker (gerade, bis 28 mm) passt an
   jede Kante. Für USB-A gilt: an den langen Kanten (55 mm) nur ein **gewinkelter** Stecker, an den kurzen
   Kanten passt auch ein gerader.
5. **Netzkabel:** Die Durchführung hinten ist oben offen. Kabel einstecken und von oben in die Kerbe legen.
   Die passende Kerbe im Steckzapfen des Deckels legt fest, wie herum der Deckel aufgesetzt wird.
6. **XVF3800:** Platine so drehen, dass USB-C und Lautsprecherbuchse **zwischen** den drei Domen liegen,
   die Klemmfinger von unten anschrauben.
7. **Kabel:** gewinkeltes USB-Kabel vom CM4-NANO zum XVF3800, Lautsprecher an den XVF3800.
8. **Deckel** aufstecken, **Fuß** anschrauben, Gummifüße aufkleben.

Danach im Assistenten `./install.sh` ohne Variablen ausführen, damit der XVF3800 als Ein- und
Ausgabe eingerichtet wird. Beim CM4-NANO ist USB ab Werk aus – die Zeile `dtoverlay=dwc2,dr_mode=host`
in `/boot/firmware/config.txt` brauchst du (hast du schon, wenn Tascam und Jabra laufen).

## Nicht geprüft / bitte nachmessen

- **CM4-NANO:** Waveshare nennt 55 × 40 mm, aber keine Lochmaße. Die Dome sitzen auf dem Lochbild des
  CM4 (3,5 mm von jeder Kante, M2,5). Deshalb die Trennplatte zuerst drucken (kleines Teil) und prüfen.
- **Höhe:** Über der CM4-NANO-Platine sind 14 mm eingeplant (CM4, flacher Kühlkörper bis etwa 5 mm,
  Stiftleiste), darüber 4 mm Luft bis zur XVF3800. Miss deinen Stapel nach: Ist er höher, `STAPEL_H` in
  `gehaeuse.py` erhöhen – der Körper wird dann automatisch höher. Ein Lüfter passt nicht.
- **Unterseite der XVF3800:** Bauteile in der Mitte dürfen höchstens 4 mm hoch sein; Buchsen am Rand
  liegen neben dem CM4-Stapel und stören nicht.
- **XVF3800 und Visaton** wie bei der ersten Version: Buchsenlage am XVF3800 und Lautsprechertiefe sind
  nicht veröffentlicht; die Kammer ist 36 mm hoch (Lautsprecher bis 32 mm Tiefe).

Alle Maße stehen oben in `gehaeuse.py`. Neu erzeugen und prüfen:

```bash
pip install manifold3d trimesh numpy scipy networkx
python gehaeuse.py      # schreibt stl/
python pruefen.py       # prüft jede STL auf geschlossen/massiv, schneidet in 0,2-mm-Schichten
python passung.py       # Kollisionsprüfung mit Platzhaltern für alle Bauteile
```
