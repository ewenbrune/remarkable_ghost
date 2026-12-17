"""Fichiers .rm, PNG et comparaison de captures."""
import struct
import tempfile
import unittest
from pathlib import Path

from remarkable_ghost.geometrie import HAUTEUR, LARGEUR
from remarkable_ghost.image.encre import page_changee
from remarkable_ghost.image.page_rm import ENTETE, TAILLE_ENTETE, ecrire_png, lire_traits
from remarkable_ghost.image.png import reduire

from .simulateur import page_avec


def bloc_trait(points, outil=17, efface=False):
    corps = b"\x1f\x01\x01"                                     # champ 1 : identifiant
    if not efface:
        pts = b"".join(struct.pack("<ffHHBB", x, y, 0, 0, 0, 0) for x, y in points)
        valeur = (b"\x03\x14" + struct.pack("<I", outil) + b"\x24" + struct.pack("<I", 0)
                  + b"\x38" + struct.pack("<d", 2.0) + b"\x44" + struct.pack("<f", 0.0)
                  + b"\x5c" + struct.pack("<I", len(pts)) + pts)
        corps += b"\x6c" + struct.pack("<I", len(valeur)) + valeur
    return struct.pack("<IBBBB", len(corps), 0, 2, 2, 5) + corps


def fichier_rm(*blocs):
    return ENTETE.ljust(TAILLE_ENTETE) + b"".join(blocs)


class Page(unittest.TestCase):
    def test_lit_les_traits_et_ignore_les_effaces(self):
        points = [(-10.0, 20.0), (30.0, 40.0)]
        self.assertEqual(lire_traits(fichier_rm(bloc_trait(points), bloc_trait([], efface=True))),
                         ([(17, points)], 0))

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
