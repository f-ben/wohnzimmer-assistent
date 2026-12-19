"""Prüft jede STL wie ein Slicer.

1. Netz-Prüfung (wie admesh/PrusaSlicer): geschlossen, jede Kante genau 2 Dreiecke, Normalen einheitlich
   nach außen, genau ein Körper, positives Volumen.
2. Die STL wird neu eingelesen und als Manifold-Volumenkörper aufgebaut (schlägt bei offenen/kaputten Netzen fehl).
3. Schichtweise schneiden (0,2 mm, Schichtmitte wie im Slicer) mit zwei unabhängigen Verfahren
   (Manifold und trimesh): jede Schicht muss eine gefüllte Fläche > 0 haben, beide Verfahren müssen
   übereinstimmen, und Fläche × Schichthöhe muss das Volumen ergeben → das Teil ist massiv, nicht hohl.
"""
from pathlib import Path

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh

SCHICHT = 0.2
ordner = Path(__file__).resolve().parent / "stl"
alles_ok = True

for datei in sorted(ordner.glob("*.stl")):
    t = trimesh.load_mesh(datei, process=True)
    _, anzahl = np.unique(t.edges_sorted, axis=0, return_counts=True)
    offene_kanten, mehrfach = int((anzahl == 1).sum()), int((anzahl > 2).sum())
    koerper = len(t.split(only_watertight=False))

    m = Manifold(Mesh(vert_properties=np.asarray(t.vertices, dtype=np.float32),
                      tri_verts=np.asarray(t.faces, dtype=np.uint32)))
    status = m.status().name

    z0, z1 = t.bounds[0][2], t.bounds[1][2]
    n = int(round((z1 - z0) / SCHICHT))
    hoehen = z0 + SCHICHT * (np.arange(n) + 0.5)
    schnitte = t.section_multiplane([0, 0, 0], [0, 0, 1], hoehen - 0)
    leer, abweichend = 0, 0
    flaechen = []
    for h, s in zip(hoehen, schnitte):
        a_m = m.slice(h).area()
        a_t = sum(p.area for p in s.polygons_full) if s is not None else 0.0
        leer += a_m <= 0
        abweichend += abs(a_m - a_t) > 0.01 * max(a_m, 1.0)
        flaechen.append(a_m)
    vol_schichten = sum(flaechen) * (z1 - z0) / n

    ok = (t.is_watertight and t.is_winding_consistent and t.is_volume and t.volume > 0 and status == "NoError"
          and offene_kanten == 0 and mehrfach == 0 and koerper == 1 and leer == 0 and abweichend == 0
          and abs(vol_schichten - t.volume) / t.volume < 0.02)
    alles_ok &= ok
    print(f"{datei.name:18s} {'OK    ' if ok else 'FEHLER'} geschlossen={t.is_watertight} "
          f"Normalen_einheitlich={t.is_winding_consistent} Volumenkörper={t.is_volume} Körper={koerper} "
          f"offene_Kanten={offene_kanten} Mehrfachkanten={mehrfach} Manifold={status} "
          f"Schichten={n} (leer={leer}, Verfahren_uneinig={abweichend}) "
          f"Volumen={t.volume / 1000:.1f} cm³ / aus Schichten={vol_schichten / 1000:.1f} cm³")

print("ALLE OK" if alles_ok else "ES GIBT FEHLER")
