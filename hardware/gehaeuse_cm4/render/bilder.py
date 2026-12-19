"""Vorschaubilder: zusammengebaut, Schnitt, Explosionszeichnung, Druckteile.

Aufruf:  python render/bilder.py [d118|d131]   (Standard d118) → Bilder in <ordner>/bilder/
"""
import math
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib

HIER = Path(__file__).resolve().parent
ORDNER = HIER.parent / (sys.argv[1] if len(sys.argv) > 1 else "d118")
sys.path.insert(0, str(ORDNER))
import gehaeuse as G  # noqa: E402
from manifold3d import Manifold  # noqa: E402

AUS = ORDNER / "bilder"
AUS.mkdir(exist_ok=True)
FONT = str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf")
FONT_B = str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans-Bold.ttf")

GEHAEUSE = (0.93, 0.92, 0.89)
DECKEL = (0.80, 0.80, 0.78)
FUSS = (0.36, 0.37, 0.39)
PI_GRUEN = (0.16, 0.48, 0.30)
DUNKEL = (0.15, 0.15, 0.17)
SILBER = (0.72, 0.73, 0.75)
XVF_BLAU = (0.12, 0.22, 0.42)
AKZENT = (0.85, 0.45, 0.20)


def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def dummies():
    z_k = G.FUSS_DICKE + G.FUSS_SPALT
    z_pi = z_k + G.SCHALLWAND + G.KAMMER_H + G.TRENN_DICKE + G.PI_DOM_H
    px0, py0 = G.PI_MITTE[0] - G.PI_L / 2, G.PI_MITTE[1] - G.PI_B / 2
    # CM4-NANO (55 × 40) mit aufgestecktem CM4 und Kühlkörper – Lage der Buchsen nur angedeutet
    pi = [(box(px0, py0, z_pi, px0 + 55, py0 + 40, z_pi + 1.6), PI_GRUEN),
          (box(px0, py0, z_pi + 4.6, px0 + 55, py0 + 40, z_pi + 6.2), PI_GRUEN),
          (box(px0 + 14, py0 + 8, z_pi + 6.2, px0 + 44, py0 + 32, z_pi + 14), SILBER),
          (box(px0 + 41, py0 - 1, z_pi + 1.6, px0 + 55, py0 + 5.5, z_pi + 4.4), SILBER)]
    zs = z_k + G.SCHALLWAND
    ls = [(box(-26.25, -26.25, zs, 26.25, 26.25, zs + 4) - Manifold.cylinder(5, 22, 22, 96).translate((0, 0, zs - 0.5)), DUNKEL),
          (Manifold.cylinder(16, 23, 8, 96).translate((0, 0, zs + 2)), (0.25, 0.25, 0.27)),
          (Manifold.cylinder(12, 15, 15, 96).translate((0, 0, zs + 16)), SILBER)]
    zx = z_k + G.KOERPER_H + G.DECKEL_H - G.DECKEL_PLATTE - G.XVF_LUFT - G.XVF_DICKE
    xvf = [(Manifold.cylinder(G.XVF_DICKE, 49.5, 49.5, 128).translate((0, 0, zx)), XVF_BLAU)]
    for sx in (-33, 33):
        for sy in (-33, 33):
            xvf.append((Manifold.cylinder(0.8, 2, 2, 24).translate((sx, sy, zx + G.XVF_DICKE)), SILBER))
    return {"pi": pi, "ls": ls, "xvf": xvf}


def dreiecke(m: Manifold, farbe):
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3].astype(np.float32)
    f = np.asarray(mesh.tri_verts)
    t = v[f].reshape(-1, 9)
    c = np.tile(np.array(farbe, dtype=np.float32), (len(t), 1))
    return np.hstack([t, c])


def rendern(objekte, eye, target, datei, w=1400, h=1400, fov=30.0, labels=(), titel=None):
    daten = np.vstack([dreiecke(m, c) for m, c in objekte]).astype(np.float32)
    ss = 2
    kopf = struct.pack("ii", w * ss, h * ss) + struct.pack("9f", *eye, *target, 0, 0, 1) + struct.pack("f", fov)
    kopf += struct.pack("i", len(daten))
    out = subprocess.run([str(HIER / "raster")], input=kopf + daten.tobytes(), capture_output=True, check=True).stdout
    img = Image.frombytes("RGB", (w * ss, h * ss), out).resize((w, h), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    if titel:
        d.text((40, 32), titel, fill=(40, 40, 40), font=ImageFont.truetype(FONT_B, 34))
    if labels:
        f = ImageFont.truetype(FONT, 24)
        # 3D → 2D für Beschriftungen
        e, tg = np.array(eye), np.array(target)
        fw = (tg - e) / np.linalg.norm(tg - e)
        r = np.cross(fw, [0, 0, 1]); r /= np.linalg.norm(r)
        u = np.cross(r, fw)
        sc = (h / 2) / math.tan(math.radians(fov / 2))
        for text, p3, (dx, dy) in labels:
            dv = np.array(p3) - e
            zc = dv @ fw
            x, y = w / 2 + sc * (dv @ r) / zc, h / 2 - sc * (dv @ u) / zc
            tx, ty = x + dx, y + dy
            d.line([(x, y), (tx, ty)], fill=(90, 90, 90), width=2)
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(90, 90, 90))
            bb = d.textbbox((0, 0), text, font=f)
            ax = tx - (bb[2] - bb[0]) - 8 if dx < 0 else tx + 8
            d.text((ax, ty - (bb[3] - bb[1]) / 2 - 4), text, fill=(30, 30, 30), font=f)
    img.save(datei)
    print("gespeichert", datei.name)


def main():
    bg = G.baugruppe()
    dm = dummies()
    farben = {"fuss": FUSS, "koerper": GEHAEUSE, "trennplatte": AKZENT, "deckel": DECKEL}
    auge = (255, -330, 215)
    ziel = (0, 0, 66)

    # 1) Zusammengebaut
    rendern([(bg[k], farben[k]) for k in bg], (270, -370, 240), (0, 0, 44), AUS / "1_zusammengebaut.png", fov=26,
            titel="Wohnzimmer-Assistent flach  ·  Ø 131 × 87 mm")

    # 2) Schnitt: vordere Hälfte entfernt
    def halb(m):
        return m.trim_by_plane((0, 1, 0), 0.0)
    obj = [(halb(bg[k]), farben[k]) for k in bg]
    for teil in dm.values():
        obj += [(halb(m), c) for m, c in teil]
    z_k = G.FUSS_DICKE + G.FUSS_SPALT
    labels = [
        ("reSpeaker XVF3800 unter dem Lochgitter", (-20, 0, z_k + G.KOERPER_H + 15.5), (40, -150)),
        ("Lochband: Lüftung + Mikrofone", (64, 0, z_k + G.KOERPER_H + 10), (60, -90)),
        ("CM4 auf CM4-NANO", (-27, 0, z_k + 50), (-140, -60)),
        ("Trennplatte, abgedichtet", (50, 0, z_k + 40.5), (110, 20)),
        ("geschlossene Lautsprecherkammer 0,45 l", (40, 0, z_k + 22), (120, 40)),
        ("Visaton FRS 5 X strahlt nach unten", (0, 0, z_k + 10), (-130, 120)),
        ("Schallkegel: 360° Abstrahlung", (20, 0, 9), (160, 90)),
    ]
    rendern(obj, (0, -330, 85), (0, 0, 46), AUS / "2_schnitt.png", w=2000, h=1400, fov=28, labels=labels,
            titel="Schnitt durch die Mitte")

    # 3) Explosionszeichnung (Montagereihenfolge von unten nach oben)
    abst = {"fuss": 0, "koerper": 30, "trennplatte": 140, "deckel": 200}
    LS, PI, XVF = 105, abst["trennplatte"] + 20, abst["deckel"] - 24
    obj = [(bg[k].translate((0, 0, abst[k])), farben[k]) for k in bg]
    obj += [(m.translate((0, 0, LS)), c) for m, c in dm["ls"]]
    obj += [(m.translate((0, 0, PI)), c) for m, c in dm["pi"]]
    obj += [(m.translate((0, 0, XVF)), c) for m, c in dm["xvf"]]
    z_k = G.FUSS_DICKE + G.FUSS_SPALT
    labels = [
        ("5  Deckel mit Lochgitter", (70, 0, abst["deckel"] + z_k + G.KOERPER_H + 10), (70, 0)),
        ("4  XVF3800 + 3 Klemmfinger", (49, 0, XVF + z_k + G.KOERPER_H + 15), (100, 10)),
        ("3  CM4 + CM4-NANO", (27, 0, PI + z_k + 48), (130, 0)),
        ("2  Trennplatte (abdichten)", (63, 0, abst["trennplatte"] + z_k + 40.5), (80, 10)),
        ("1  Lautsprecher, von oben eingesetzt", (26, 0, LS + z_k + 5), (110, 10)),
        ("Körper", (65.5, 0, abst["koerper"] + z_k + 20), (70, 0)),
        ("Fuß mit Schallkegel", (60, 0, 10), (80, 10)),
    ]
    rendern(obj, (320, -600, 300), (0, 0, 150), AUS / "3_explosion.png", w=1500, h=2000, fov=36,
            titel="Explosionszeichnung", labels=labels)

    # 4) Druckteile in Druckausrichtung
    teile = [(G.fuss(), FUSS, (-160, 80)), (G.koerper(), GEHAEUSE, (0, 80)), (G.trennplatte(), AKZENT, (160, 80)),
             (G.deckel(), DECKEL, (-80, -90)), ]
    obj = [(m.translate((x, y, 0)), c) for m, c, (x, y) in teile]
    for i in range(3):
        obj.append((G.klemme().translate((60 + i * 22, -100, 0)), AKZENT))
    rendern(obj, (120, -520, 420), (0, 0, 20), AUS / "4_druckteile.png", w=1600, h=1100, fov=34,
            titel="Druckteile in Druckausrichtung (ohne Stützmaterial)")


if __name__ == "__main__":
    main()
