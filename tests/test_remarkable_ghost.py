import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost import HAUTEUR, LARGEUR, cli, tablette
from remarkable_ghost.alphabet import GLYPHES, annotations, texte
from remarkable_ghost.page import ENTETE, TAILLE_ENTETE, ecrire_png, lire_traits
from remarkable_ghost.stylet import images_trait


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


class Stylet(unittest.TestCase):
    def test_commence_et_finit_stylet_leve(self):
        images = images_trait([(0, 0), (40, 0)], pas=4)
        etats = [struct.unpack_from("<i", i, 16 + 12)[0] for i in images]   # contact
        self.assertEqual(etats, [0] * 3 + [1] * 11 + [0] * 2)

    def test_refuse_un_point_hors_ecran(self):
        with self.assertRaises(ValueError):
            images_trait([(LARGEUR + 1, 0)])


class Alphabet(unittest.TestCase):
    def test_tous_les_caracteres_se_tracent(self):
        for c in [*GLYPHES, *"éèàêçïôùÉ’−"]:
            with self.subTest(c):
                for trait in texte(c, 100, 200):
                    images_trait(trait)

    def test_caractere_inconnu(self):
        with self.assertRaises(ValueError):
            texte("Ω", 0, 100)

    def test_annotations(self):
        self.assertEqual(annotations([{"souligne": [1, 5, 9]}]), [[(1, 9), (5, 9)]])
        with self.assertRaises(ValueError):
            annotations([{"inconnu": 1}])


class GardeFou(unittest.TestCase):
    DOCS = [{"id": "a", "visibleName": "Autre", "lastOpened": "20"},
            {"id": "b", "visibleName": "Test", "lastOpened": "10"}]

    def test_ne_trace_pas_dans_un_autre_carnet(self):
        with tempfile.TemporaryDirectory() as d:
            notes = Path(d) / "n.json"
            notes.write_text(json.dumps([{"coche": [100, 100]}]), encoding="utf-8")
            with patch.object(tablette, "documents", return_value=self.DOCS), \
                    patch.object(cli, "envoyer") as envoyer:
                with self.assertRaises(SystemExit):
                    cli.main(["tracer", str(notes), "--carnet", "Test"])
                envoyer.assert_not_called()
                cli.main(["tracer", str(notes), "--carnet", "Autre"])
                envoyer.assert_called_once()


if __name__ == "__main__":
    unittest.main()
