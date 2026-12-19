# Gehäuse (3D-Druck)

Zwei parametrische Gehäuse, beide zylindrisch: Lautsprecher unten in einer geschlossenen Kammer, strahlt
nach unten auf einen Schallkegel (Rundumklang), darüber der Rechner, oben unter einem Lochgitter die
reSpeaker XVF3800 mit LED-Ring.

| Ordner | Für | Größe | Anleitung |
|---|---|---|---|
| `gehaeuse_cm4/d118/` | **CM4 auf Waveshare CM4-NANO** + XVF3800 + Visaton FRS 5 X, USB-C per FPC-Flachbandkabel | Ø 118 × 87 mm | [gehaeuse_cm4/d118/ANLEITUNG.md](gehaeuse_cm4/d118/ANLEITUNG.md) |
| `gehaeuse_cm4/d131/` | wie oben, erster Entwurf für einen normalen gewinkelten USB-C-Stecker | Ø 131 × 87 mm | [gehaeuse_cm4/d131/ANLEITUNG.md](gehaeuse_cm4/d131/ANLEITUNG.md) |
| `gehaeuse_pi5/` | Raspberry Pi 5 + XVF3800 + Visaton FRS 5 X | Ø 140 × 138 mm | [gehaeuse_pi5/ANLEITUNG.md](gehaeuse_pi5/ANLEITUNG.md) |

Jeder Ordner enthält:

| Datei | Inhalt |
|---|---|
| `stl/` | fünf Druckteile: Fuß, Körper, Trennplatte, Deckel, Klemme (3×); beim CM4-Gehäuse zusätzlich `4_deckel_grosse_loecher.stl` und `4_deckel_sehr_grosse_loecher.stl` als Alternativen zum Deckel |
| `bilder/` | Vorschau: zusammengebaut, Schnitt, Explosion, Druckteile |
| `gehaeuse.py` | Maße oben als Parameter, erzeugt `stl/` |
| `pruefen.py` | prüft jede STL wie ein Slicer: geschlossen, ein Körper, jede 0,2-mm-Schicht gefüllt (= massiv, nicht hohl) |
| `passung.py` | Kollisionsprüfung mit Platzhaltern für Platinen, Stecker, Lautsprecher |
| `render/` | Vorschaubilder (`bilder.py` + kleiner C-Renderer `raster.c`) |

Alle mitgelieferten STLs bestehen `pruefen.py` („ALLE OK“).

## Neu erzeugen

```bash
python3 -m venv .cad && .cad/bin/pip install -r requirements.txt
cd gehaeuse_cm4
../.cad/bin/python gehaeuse.py     # stl/
../.cad/bin/python pruefen.py      # muss "ALLE OK" melden
../.cad/bin/python passung.py
# Bilder (optional):
gcc -O3 -o render/raster render/raster.c -lm && ../.cad/bin/python render/bilder.py
```

**Regel:** Jede geänderte STL vor dem Druck bzw. vor der Weitergabe mit `pruefen.py` prüfen – sie muss im
Slicer als massiver Körper erkannt werden, nicht als Hülle.

## Druck (Kurzfassung)

PETG oder ASA, 0,2 mm, 4 Perimeter, 20 % Gyroid, **ohne Stützmaterial**, Körper mit 5-mm-Brim.
Trennplatte zuerst drucken und die Platine zur Probe auflegen. Details, Kleinteile und Montage in der
jeweiligen `ANLEITUNG.md`.

## Hinweise

- Mit Tascam + USB-Lautsprecher (ohne XVF3800) passen die Gehäuse nicht – sie sind für XVF3800 + Visaton gebaut.
- Einen **Kühlkörper** aufs CM4 einplanen (bis ca. 5 mm Höhe ist im flachen Gehäuse Platz, `STAPEL_H`).
- Maße der CM4-NANO-Löcher und der XVF3800-Buchsen sind nicht offiziell veröffentlicht → vorher nachmessen.
