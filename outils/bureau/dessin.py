"""Dessine le bureau de la cellule en pixel art et prépare les images de l'onglet « Le bureau ».

Le bureau (murs, sol, 3 tables de 6 chaises, bureau de l'orchestratrice) est dessiné ici à 640x360
puis agrandi x3 sans lissage. Les personnages sont découpés dans personnages.png (8 personnages sur
fond transparent). Le juge et le contrôleur humain sont deux variantes recolorées.

Les images produites sont déjà dans web/bureau/ : ce script ne sert qu'à les refaire.
    python3 outils/bureau/dessin.py
Il faut Pillow, numpy et scipy (pas nécessaires pour faire tourner l'app).
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ICI = Path(__file__).resolve().parent
SORTIE = ICI.parent.parent / "web" / "bureau"
W, H, K = 640, 360, 3
HAUTEUR_PERSO = 124          # taille d'un personnage dans l'image 1920x1080
GRAS = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"


def hexa(c, a=255):
    c = c.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), a)


P = {k: hexa(v) for k, v in dict(
    mur="#5a6069", mur_haut="#4a4f57", mur_bas="#646a73", plinthe="#3e4249", cote="#4e535b", cote_bord="#3f444b",
    sol_a="#a3a9b0", sol_b="#9ca2aa", sol_joint="#939aa2", ombre="#8a9098",
    cadre="#3b4047", vitre_h="#c6d2dc", vitre_b="#a9b8c6", reflet="#e1e8ee", ville="#8e9cab",
    tableau_cadre="#c3c8ce", tableau="#eef1f3", teal="#2bb3b1", jaune="#e9c46a", corail="#e07a5f", bleu="#6c9bd2",
    pot="#6c727b", pot_bord="#80868f", feuille="#4e8a5a", feuille_c="#6fae79", feuille_f="#3d6e47",
    table="#858b94", table_c="#969ca5", table_f="#5d636c", table_fl="#4c5158",
    chaise="#3b4047", chaise_c="#545a62", assise="#454a52", roue="#2c3035",
    portable="#9aa0a7", portable_c="#b3b8be", papier="#f4f5f6", trait="#c9ced3", tasse="#e9eaeb",
    bureau="#6e747d", bureau_c="#7d838c", bureau_f="#50555d", ecran="#2a2e34",
    porte="#6d737c", porte_c="#7b818a", poignee="#c9ced3", armoire="#737982", armoire_l="#5d636b",
    fontaine="#dfe4e8", bonbonne="#9ccfe0", horloge="#f2f4f5", aiguille="#2a2e34",
).items()}

# ── Plan du bureau (unités du dessin 640x360) ───────────────────────────
TABLES = [108, 182, 256]          # haut du plateau de chaque table
TX0, TX1, PROF, FACE = 150, 450, 24, 7
PLACES = [200, 300, 400]          # 3 chaises de chaque côté : 6 par table
PORTE = (182, 218)
BUREAU = (495, 595, 196)          # bureau de l'orchestratrice : x0, x1, haut du plateau
TABLEAU = (239, 30, 401, 65)      # surface blanche du tableau

# Qui est assis où : (table, place). Les places de devant restent libres : la cellule peut grandir.
SIEGES = {"f01": (0, 0), "f02": (0, 1), "f03": (0, 2), "f04": (1, 0), "f05": (1, 1), "juge": (1, 2),
          "f06": (2, 0), "f07": (2, 1), "humain": (2, 2)}
NOMS = {"orch": "Orchestratrice", "f01": "01 Lecture", "f02": "02 Référentiel", "f03": "03 Rapprochement",
        "f04": "04 Cohérence", "f05": "05 Analyse", "juge": "Juge", "f06": "06 Validation", "f07": "07 Traçabilité",
        "humain": "Contrôleur humain"}
# Numéro du personnage dans personnages.png, lu en lignes de gauche à droite
PLANCHE = {"orch": 0, "f01": 1, "f02": 2, "f03": 3, "f04": 4, "f05": 5, "f06": 6, "f07": 7}
# Variantes : (personnage d'origine, teinte HSV de la veste, part du haut gardée telle quelle)
VARIANTES = {"juge": ("f06", 0.95, 0.0), "humain": ("f01", 0.44, 0.36)}


def rect(d, x0, y0, x1, y1, c):
    d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=c)


def plante(d, x, y):
    rect(d, x - 6, y - 10, x + 6, y, P["pot"])
    rect(d, x - 7, y - 11, x + 7, y - 9, P["pot_bord"])
    for dx, dy, c in ((-6, -18, "feuille_f"), (5, -19, "feuille_f"), (-3, -24, "feuille"), (3, -25, "feuille"),
                      (0, -30, "feuille_c"), (-8, -14, "feuille"), (8, -15, "feuille"), (-1, -20, "feuille_c")):
        rect(d, x + dx - 3, y + dy, x + dx + 3, y + dy + 7, P[c])


def decor():
    """Le fond fixe : murs, sol, fenêtres, porte, tableau blanc, horloge, armoire, fontaine, plantes."""
    im = Image.new("RGBA", (W, H), P["sol_a"])
    d = ImageDraw.Draw(im)
    for y in range(78, H, 20):                                   # dalles de moquette grise
        for x in range(22, 618, 20):
            if ((x - 22) // 20 + (y - 78) // 20) % 2:
                rect(d, x, y, x + 20, y + 20, P["sol_b"])
    for y in range(78, H, 20):
        d.line([22, y, 617, y], fill=P["sol_joint"])
    for x in range(22, 618, 20):
        d.line([x, 78, x, H], fill=P["sol_joint"])
    rect(d, 0, 0, W, 6, P["mur_haut"]); rect(d, 0, 6, W, 72, P["mur"]); rect(d, 0, 50, W, 72, P["mur_bas"])
    rect(d, 0, 72, W, 78, P["plinthe"])
    rect(d, 0, 0, 22, H, P["cote"]); rect(d, 618, 0, W, H, P["cote"])
    d.line([22, 78, 22, H], fill=P["cote_bord"], width=2); d.line([617, 78, 617, H], fill=P["cote_bord"], width=2)
    for x0 in (36, 110, 470, 544):                                # fenêtres
        rect(d, x0, 12, x0 + 60, 62, P["cadre"])
        for y in range(15, 59):
            t = (y - 15) / 44
            c = tuple(int(P["vitre_h"][i] * (1 - t) + P["vitre_b"][i] * t) for i in range(3)) + (255,)
            d.line([x0 + 3, y, x0 + 56, y], fill=c)
        for bx, bh in ((4, 14), (12, 22), (20, 10), (28, 26), (38, 16), (46, 20)):   # silhouette de ville
            rect(d, x0 + 3 + bx, 59 - bh, x0 + 3 + bx + 7, 59, P["ville"])
        rect(d, x0 + 29, 12, x0 + 31, 62, P["cadre"]); rect(d, x0, 36, x0 + 60, 38, P["cadre"])
        d.line([x0 + 6, 18, x0 + 14, 18], fill=P["reflet"]); d.line([x0 + 6, 20, x0 + 10, 20], fill=P["reflet"])
    rect(d, PORTE[0], 20, PORTE[1], 78, P["cadre"]); rect(d, PORTE[0] + 3, 23, PORTE[1] - 3, 78, P["porte"])
    rect(d, PORTE[0] + 6, 27, PORTE[1] - 6, 46, P["porte_c"]); rect(d, PORTE[1] - 9, 50, PORTE[1] - 6, 53, P["poignee"])
    rect(d, 236, 4, 404, 24, (47, 52, 59, 255))                    # plaque (texte posé en grand)
    rect(d, 236, 27, 404, 68, P["tableau_cadre"]); rect(d, *TABLEAU, P["tableau"])
    notes = [(246, 34, "teal"), (262, 34, "jaune"), (278, 36, "corail"), (246, 48, "jaune"), (262, 49, "bleu"),
             (300, 33, "teal"), (316, 35, "teal"), (332, 34, "jaune"), (300, 48, "corail"), (318, 49, "bleu"),
             (352, 34, "jaune"), (368, 35, "teal"), (384, 34, "bleu"), (354, 49, "teal"), (372, 48, "corail")]
    for x, y, c in notes:                                          # post-it : remplacés par les dossiers dès qu'il y en a
        rect(d, x, y, x + 11, y + 10, P[c])
    for x in (292, 344):
        d.line([x, 32, x, 63], fill=P["trait"])
    d.ellipse([433, 13, 449, 29], fill=P["horloge"], outline=P["cadre"])   # horloge
    d.line([441, 21, 441, 15], fill=P["aiguille"]); d.line([441, 21, 446, 21], fill=P["aiguille"])
    rect(d, 590, 92, 614, 146, P["armoire"])                        # armoire et fontaine
    for y in (104, 118, 132):
        d.line([592, y, 612, y], fill=P["armoire_l"]); rect(d, 600, y - 6, 604, y - 5, P["poignee"])
    rect(d, 30, 98, 46, 132, P["fontaine"]); rect(d, 32, 84, 44, 99, P["bonbonne"]); rect(d, 35, 112, 41, 115, P["bleu"])
    for x, y in ((30, 76), (608, 76), (34, 352), (604, 352)):
        plante(d, x, y)
    return im


def table_et_chaises(k):
    """Calques d'une table : chaises du fond, plateau et face, chaises de devant (fond transparent)."""
    haut = TABLES[k]
    fond, table, devant = (Image.new("RGBA", (W, H), (0, 0, 0, 0)) for _ in range(3))
    d = ImageDraw.Draw(fond)
    for x in PLACES:                                                # chaises du fond, vues de face
        rect(d, x - 9, haut - 15, x + 9, haut - 2, P["chaise"]); rect(d, x - 8, haut - 14, x + 8, haut - 12, P["chaise_c"])
    d = ImageDraw.Draw(table)
    rect(d, TX0 + 2, haut + PROF + FACE, TX1 + 2, haut + PROF + FACE + 4, P["ombre"])
    rect(d, TX0, haut, TX1, haut + PROF, P["table"]); rect(d, TX0, haut, TX1, haut + 2, P["table_c"])
    rect(d, TX0, haut + PROF, TX1, haut + PROF + FACE, P["table_f"])
    rect(d, TX0, haut + PROF + FACE - 1, TX1, haut + PROF + FACE, P["table_fl"])
    occupees = {i for kk, i in SIEGES.values() if kk == k}
    for i, x in enumerate(PLACES):
        if i in occupees:                                           # dos d'un portable, papier, tasse
            rect(d, x - 8, haut + 3, x + 8, haut + 12, P["portable"]); rect(d, x - 8, haut + 3, x + 8, haut + 4, P["portable_c"])
            rect(d, x - 1, haut + 7, x + 2, haut + 9, P["teal"]); rect(d, x - 9, haut + 12, x + 9, haut + 15, P["portable_c"])
            rect(d, x + 13, haut + 8, x + 24, haut + 18, P["papier"])
            for yy in (haut + 11, haut + 14):
                d.line([x + 15, yy, x + 22, yy], fill=P["trait"])
            if (k + i) % 2 == 0:
                rect(d, x - 22, haut + 9, x - 16, haut + 16, P["tasse"]); rect(d, x - 22, haut + 11, x - 16, haut + 12, P["teal"])
        else:
            rect(d, x - 6, haut + 9, x + 6, haut + 17, P["papier"])
    d = ImageDraw.Draw(devant)
    b = haut + PROF + FACE
    for x in PLACES:                                                # chaises de devant, vues de dos
        rect(d, x - 8, b + 1, x + 8, b + 5, P["assise"]); rect(d, x - 9, b + 5, x + 9, b + 17, P["chaise"])
        rect(d, x - 8, b + 6, x + 8, b + 8, P["chaise_c"])
        for dx in (-7, 0, 7):
            rect(d, x + dx - 1, b + 18, x + dx + 2, b + 20, P["roue"])
    return fond, table, devant


def bureau_orch():
    x0, x1, haut = BUREAU
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    rect(d, x0 + 2, haut + 28, x1 + 2, haut + 32, P["ombre"])
    rect(d, x0, haut, x1, haut + 20, P["bureau"]); rect(d, x0, haut, x1, haut + 2, P["bureau_c"])
    rect(d, x0, haut + 20, x1, haut + 28, P["bureau_f"])
    rect(d, x0 + 6, haut - 14, x0 + 30, haut + 4, P["ecran"]); rect(d, x0 + 16, haut + 4, x0 + 20, haut + 8, P["ecran"])
    rect(d, x1 - 26, haut + 4, x1 - 8, haut + 14, P["papier"]); rect(d, x1 - 24, haut + 2, x1 - 10, haut + 12, P["papier"])
    rect(d, x1 - 24, haut + 5, x1 - 10, haut + 6, P["teal"])
    return im


def agrandir(im):
    return im.resize((W * K, H * K), Image.NEAREST)


# ── Personnages ──────────────────────────────────────────────────────────
def decouper_planche():
    """Les 8 personnages de la planche, bords nets, dans l'ordre de lecture."""
    a = np.array(Image.open(ICI / "personnages.png").convert("RGBA"))
    alpha = a[..., 3]
    lab, n = ndimage.label(alpha > 128)
    tailles = ndimage.sum(np.ones_like(alpha), lab, range(1, n + 1))
    objets = ndimage.find_objects(lab)
    grands = [i for i in range(n) if tailles[i] > 1500]
    grands.sort(key=lambda i: (objets[i][0].start // 300, objets[i][1].start))
    assert len(grands) == 8, f"8 personnages attendus dans personnages.png, {len(grands)} trouvés"
    sortie = []
    for i in grands:
        sl = objets[i]
        masque = ndimage.binary_dilation(lab == i + 1, iterations=2)
        b = a.copy()
        b[..., 3] = np.where(masque & (alpha > 128), 255, 0)
        y0, y1, x0, x1 = sl[0].start - 3, sl[0].stop + 3, sl[1].start - 3, sl[1].stop + 3
        sortie.append(Image.fromarray(b[y0:y1, x0:x1]))
    return sortie


def recolorer(im, teinte, haut_garde):
    """Change la couleur de la veste bleu marine (et des objets bleus) et retourne le personnage."""
    a = np.array(im)
    hsv = np.array(im.convert("RGB").convert("HSV")).astype(float) / 255
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    lignes = np.arange(a.shape[0])[:, None] >= haut_garde * a.shape[0]
    m = (h > 0.52) & (h < 0.72) & (s > 0.28) & (v < 0.88) & (a[..., 3] > 0) & lignes
    h2 = np.where(m, teinte, h)
    s2 = np.where(m, np.clip(s * 0.92, 0, 1), s)
    v2 = np.where(m, np.clip(v * 1.07, 0, 1), v)
    rgb = np.array(Image.fromarray((np.stack([h2, s2, v2], -1) * 255).astype(np.uint8), "HSV").convert("RGB"))
    return Image.fromarray(np.dstack([rgb, a[..., 3]]).astype(np.uint8), "RGBA").transpose(Image.FLIP_LEFT_RIGHT)


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    fond = agrandir(decor())
    d = ImageDraw.Draw(fond)
    try:
        police = ImageFont.truetype(GRAS, 30)
    except OSError:
        police = ImageFont.load_default(30)
    d.text((960, 42), "CELLULE D’AGENTS MÉTIERS", font=police, fill=hexa("#e9eef2"), anchor="mm")
    fond.convert("RGB").save(SORTIE / "fond.png", optimize=True)

    calques = []
    for k in range(3):
        for nom, im, z in zip(("chaises-fond", "table", "chaises-devant"), table_et_chaises(k),
                              (TABLES[k] - 1, TABLES[k] + PROF + FACE, TABLES[k] + PROF + FACE + 20)):
            calques.append((f"table{k + 1}-{nom}.png", agrandir(im), z))
    calques.append(("bureau-orchestratrice.png", agrandir(bureau_orch()), BUREAU[2] + 28))
    manifeste_calques = []
    for nom, im, z in calques:
        x0, y0, x1, y1 = im.getbbox()
        im.crop((x0, y0, x1, y1)).save(SORTIE / nom, optimize=True)
        manifeste_calques.append({"image": nom, "x": x0, "y": y0, "z": z})

    planche = decouper_planche()
    echelle = HAUTEUR_PERSO / max(im.height for im in planche[1:])
    images = {nom: planche[i] for nom, i in PLANCHE.items()}
    for nom, (origine, teinte, haut_garde) in VARIANTES.items():
        images[nom] = recolorer(images[origine], teinte, haut_garde)
    personnages = {}
    for nom, im in images.items():
        petit = im.resize((round(im.width * echelle), round(im.height * echelle)), Image.LANCZOS)
        petit.save(SORTIE / f"{nom}.png", optimize=True)
        if nom == "orch":
            place = [545, BUREAU[2] + 10]
            plaque = [(BUREAU[0] + BUREAU[1]) / 2 * K, (BUREAU[2] + 24) * K]
        else:
            k, i = SIEGES[nom]
            place = [PLACES[i], TABLES[k] + 10]
            plaque = [PLACES[i] * K, (TABLES[k] + PROF + 3.5) * K]
        personnages[nom] = {"image": f"{nom}.png", "l": petit.width, "h": petit.height, "nom": NOMS[nom],
                            "place": place, "plaque": plaque}

    manifeste = {
        "echelle": K, "largeur": W * K, "hauteur": H * K, "fond": "fond.png", "calques": manifeste_calques,
        "personnages": personnages,
        "tableau": [c * K for c in TABLEAU],
        "harness": [590 * K, 92 * K, 614 * K, 146 * K],   # l'armoire devient le host harness pendant un run workflows
        "porte": [(PORTE[0] + PORTE[1]) / 2, 74],
        "allees": [124, 470],          # couloirs libres à gauche et à droite des tables
        "devant": 334,                 # rangée où l'équipe se réunit
        "bilan": [560, 304],           # où l'orchestratrice présente le bilan du lot
        "sortie_bureau": [476, BUREAU[2] + 10],
    }
    (SORTIE / "bureau.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(calques) + len(personnages) + 1} images et bureau.json écrits dans {SORTIE}")


if __name__ == "__main__":
    main()
