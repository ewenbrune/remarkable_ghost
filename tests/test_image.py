"""Fichiers .rm, PNG et comparaison de captures."""
import math
import struct
import tempfile
import unittest
from pathlib import Path

from remarkable_ghost.geometrie import HAUTEUR, LARGEUR
from remarkable_ghost.image.encre import page_changee, traits_visibles
from remarkable_ghost.image.page_rm import ENTETE, TAILLE_ENTETE, ecrire_png, lire_calques, lire_traits
from remarkable_ghost.image.png import reduire

from .simulateur import page_avec


def bloc_trait(points, outil=17, efface=False, calque=1, pressions=()):
    corps = b"\x1f\x01" + bytes([calque])                        # champ 1 : calque
    if not efface:
        pts = b"".join(struct.pack("<ffHHBB", x, y, 0, 0, 0, p) for (x, y), p in zip(points, pressions or [0] * len(points)))
        valeur = (b"\x03\x14" + struct.pack("<I", outil) + b"\x24" + struct.pack("<I", 0)
                  + b"\x38" + struct.pack("<d", 2.0) + b"\x44" + struct.pack("<f", 0.0)
                  + b"\x5c" + struct.pack("<I", len(pts)) + pts)
        corps += b"\x6c" + struct.pack("<I", len(valeur)) + valeur
    return struct.pack("<IBBBB", len(corps), 0, 2, 2, 5) + corps


def bloc(genre, corps):
    return struct.pack("<IBBBB", len(corps), 0, 1, 1, genre) + corps


def arbre(noeud, deplace=0, racine=True):
    deplace = b"\x2f" + bytes([bool(deplace), deplace])
    return bloc(1, b"\x1f\x01" + bytes([noeud]) + deplace + b"\x31\x01\x4c\x03\0\0\0\x1f\0" + bytes([racine]))


def groupe(element, gauche, noeud=None):
    corps = b"\x1f\0\x01\x2f\x01" + bytes([element]) + b"\x3f\x01" + bytes([gauche]) + b"\x4f\0\0\x54" + struct.pack("<I", noeud is None)
    return bloc(4, corps + (b"\x6c\x04\0\0\0\x02\x2f\x01" + bytes([noeud]) if noeud else b""))


def visible(noeud, oui=1):
    return bloc(2, b"\x1f\x01" + bytes([noeud]) + b"\x3c\x05\0\0\0\x1f\0\0\x21" + bytes([oui]))


def fichier_rm(*blocs):
    return ENTETE.ljust(TAILLE_ENTETE) + b"".join(blocs)


class Page(unittest.TestCase):
    def test_lit_les_traits_et_ignore_les_effaces(self):
        points = [(-10.0, 20.0), (30.0, 40.0)]
        self.assertEqual(lire_traits(fichier_rm(bloc_trait(points), bloc_trait([], efface=True))),
                         ([(17, points)], 0))

    def test_calques(self):
        ligne = [(float(10 * k), 50.0) for k in range(6)]
        de_nous, humain = [37, 105, 120, 123, 123, 123], [20, 60, 90, 100, 80, 30]
        calques = lire_calques(fichier_rm(
            arbre(1), arbre(2), arbre(3), arbre(4), arbre(5, deplace=3, racine=False),          # 3 : création annulée
            visible(1), visible(2, 0), visible(3), visible(4),
            groupe(11, 0, 1), groupe(12, 11, 2), groupe(13, 12, 3), groupe(14, 13), groupe(15, 11, 4),     # 4 : descendu sous 2
            bloc_trait(ligne, calque=1, pressions=humain), bloc_trait(ligne, calque=2, pressions=de_nous),
            bloc_trait(ligne, calque=4, pressions=de_nous), bloc_trait(ligne, calque=4, pressions=humain)))
        self.assertEqual([(c.visible, len(c.traits), c.de_nous) for c in calques],
                         [(False, 1, True), (True, 2, False), (True, 1, False)])

    def test_reconnait_la_page_a_l_ecran(self):
        g = page_avec((300, 320))
        self.assertTrue(traits_visibles(g, [[(-200.0, 310.0), (100.0, 310.0)]]))
        self.assertFalse(traits_visibles(g, [[(-200.0, 310.0), (100.0, 400.0)]]))
        self.assertFalse(traits_visibles(g, []))
        ecriture = [[(-300.0 + 10 * k, 1510.0 + 2 * k) for k in range(40)]]
        g = bytearray(page_avec())
        for x, y in ecriture[0]:                                # page descendue de 1200
            g[int(y - 1200) * LARGEUR + int(x + 702)] = 0
        self.assertTrue(traits_visibles(g, ecriture))
        self.assertFalse(traits_visibles(g, [[(x, 3000 - y) for x, y in ecriture[0]]]))

    def test_reconnait_la_page_reduite_d_un_pdf(self):
        ecriture = [[(-600.0 + 10 * k, 900.0 + 300 * math.sin(k / 9)) for k in range(120)]]
        g = bytearray(page_avec())
        for x, y in ecriture[0]:
            for d in (-1, 0, 1):                                # un vrai trait a au moins 3 pixels d'épaisseur
                g[(int(y * 0.705) + d) * LARGEUR + int(x * 0.705 + 702)] = 0
        self.assertTrue(traits_visibles(g, ecriture, pdf=True))
        self.assertFalse(traits_visibles(g, ecriture))
        self.assertFalse(traits_visibles(g, [[(-x, y) for x, y in ecriture[0]]], pdf=True))

    def test_refuse_un_autre_format(self):
        with self.assertRaises(ValueError):
            lire_traits(b"%PDF-1.7")

    def test_png_agrandi_si_la_page_depasse(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.png"
            self.assertEqual(ecrire_png(f, [(17, [(0, 0), (0, 3000)])], echelle=0.1), (141, 301))
            self.assertTrue(f.read_bytes().startswith(b"\x89PNG"))


class Capture(unittest.TestCase):
    def test_reduire_garde_les_traits_fins(self):
        g = bytearray(b"\xff") * (LARGEUR * HAUTEUR)
        g[LARGEUR + 3] = 0
        petit, w, h = reduire(bytes(g))
        self.assertEqual((len(petit), petit[1], petit[0]), (w * h, 0, 255))

    def test_page_changee_ignore_les_ajouts(self):
        avant = page_avec((300, 400))
        self.assertFalse(page_changee(avant, page_avec((300, 400), (700, 800))))
        self.assertTrue(page_changee(avant, page_avec((600, 700))))
