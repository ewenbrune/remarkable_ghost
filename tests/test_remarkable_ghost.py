import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost import LARGEUR, cli, dialogue, mcp, tablette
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
                    patch.object(tablette, "affichage", return_value=tablette.Affichage(False)), \
                    patch.object(cli, "envoyer") as envoyer:
                with self.assertRaises(SystemExit):
                    cli.main(["tracer", str(notes), "--carnet", "Test"])
                envoyer.assert_not_called()
                cli.main(["tracer", str(notes), "--carnet", "Autre"])
                envoyer.assert_called_once()

    def test_suit_le_carnet_affiche(self):
        for etat, attendu in [(tablette.Affichage(True, "b"), "b"), (tablette.Affichage(True), "a"),
                              (tablette.Affichage(False), "a")]:
            with patch.object(tablette, "documents", return_value=self.DOCS), \
                    patch.object(tablette, "affichage", return_value=etat):
                self.assertEqual(tablette.trouver()["id"], attendu)

    def test_refuse_si_rien_n_est_ouvert(self):
        with patch.object(tablette, "documents", return_value=self.DOCS), \
                patch.object(tablette, "affichage", return_value=tablette.Affichage(True)), \
                self.assertRaises(tablette.ErreurTablette):
            tablette.exiger_affiche(self.DOCS[0])

    def test_journal(self):
        a, b, p, q = (c * 8 + "-0000-0000-0000-" + c * 12 for c in "abcd")
        ouvre = "{} rm xochitl[1]: rm.documentlockmanager Opening document in unlocked mode: {} (x)"
        ferme = "{} rm xochitl[1]: rm.docworker  -> worker on {} now exiting (x)"
        page = "{} rm xochitl[1]: rm.docworker loaded pageId={}, version=6 (x)"
        lignes = [ouvre.format("10.5", a), page.format("10.6", p), page.format("10.7", q)]
        lire = lambda l: tablette.analyser_journal("\n".join(l))
        self.assertEqual(lire([]), (False, None, 0, None))
        self.assertEqual(lire(lignes), (True, a, 10.5, p))
        self.assertEqual(lire(lignes + [ouvre.format("20", b), ferme.format("21", a)]).ident, b)
        self.assertEqual(lire(lignes + [ferme.format("21", a)]), (True, None, 0, None))


class TabletteSimulee:
    """Page défilée de 1500 px : ce qui est tracé à l'écran arrive 1500 px plus bas."""
    DY = 1500

    def __init__(self, traits, affichee=True):
        self.traits, self.affichee, self.date = list(traits), affichee, 0

    def envoyer(self, images):
        if not self.affichee:
            return
        points, gomme = [], False
        for i in images:
            v = [struct.unpack_from("<HHi", i, k * 16 + 8) for k in range(7)]
            gomme = v[0][1] == 321
            if v[1][2]:
                points.append((v[3][2] / 15725 * 1404 - 702, (1 - v[2][2] / 20966) * 1872 + self.DY))
            elif points:
                if gomme:
                    self.traits = [(o, t) for o, t in self.traits if not any(
                        abs(x - a) < 10 and abs(y - b) < 10 for x, y in t for a, b in points)]
                else:
                    self.traits.append((17, points))
                points = []
        self.date += 1


class Conversation(unittest.TestCase):
    DOC = {"id": "d", "visibleName": "Test", "lastOpened": "1"}

    def simuler(self, sim):
        for cible, nom, valeur in [
                (tablette, "trouver", lambda c=None: self.DOC), (tablette, "exiger_affiche", lambda d: None),
                (tablette, "affichage", lambda: tablette.Affichage(False)),
                (tablette, "page_recente", lambda d: ("d/p.rm", sim.date, 99)), (tablette, "contenu", lambda c: b""),
                (dialogue, "lire_traits", lambda b: (list(sim.traits), 0)), (dialogue, "envoyer", sim.envoyer),
                (dialogue.time, "sleep", lambda s: None)]:
            p = patch.object(cible, nom, valeur)
            p.start()
            self.addCleanup(p.stop)

    def test_ecrit_sous_le_dernier_trait_et_efface_les_reperes(self):
        texte_utilisateur = (17, [(-500.0, 1700.0), (300.0, 1750.0)])
        sim = TabletteSimulee([texte_utilisateur])
        self.simuler(sim)
        dialogue.Dialogue().repondre("Oui")
        self.assertIn(texte_utilisateur, sim.traits)
        reponse = [y for t in sim.traits if t != texte_utilisateur for _, y in t[1]]
        self.assertGreater(min(reponse), 1750)
        self.assertLess(max(reponse), 1900)

    def test_ancien_repere_au_meme_endroit(self):
        sim = TabletteSimulee([(17, [(0.0, 1600.0), (50.0, 1600.0)])])
        self.simuler(sim)
        sim.envoyer(dialogue.images_trait([dialogue.REPERES[0], (1387, 700)]))
        dialogue.Dialogue().repondre("Oui")
        self.assertFalse([t for _, t in sim.traits if t[0][0] > 600])

    def test_manque_de_place(self):
        sim = TabletteSimulee([(17, [(0.0, 3300.0), (50.0, 3300.0)])])
        self.simuler(sim)
        with self.assertRaisesRegex(tablette.ErreurTablette, "place"):
            dialogue.Dialogue().repondre("Oui")
        self.assertEqual(len(sim.traits), 1)

    def test_page_non_affichee(self):
        sim = TabletteSimulee([], affichee=False)
        self.simuler(sim)
        with patch.object(dialogue.time, "monotonic", side_effect=range(0, 10000, 5)), \
                self.assertRaisesRegex(tablette.ErreurTablette, "repères"):
            dialogue.Dialogue().repondre("Oui")

    def test_attend_un_nouveau_message(self):
        sim = TabletteSimulee([(17, [(0.0, 10.0), (5.0, 10.0)])])
        self.simuler(sim)
        d = dialogue.Dialogue()
        self.assertIsNone(d.attendre(delai=0)[1])
        sim.traits.append((17, [(0.0, 500.0), (50.0, 500.0)]))
        sim.date += 1
        self.assertTrue(d.attendre(delai=0)[1].startswith(b"\x89PNG"))
        self.assertIsNone(d.attendre(delai=0)[1])

    def test_coupe_les_lignes(self):
        lignes = dialogue.couper("un mot " * 30 + "\nfin")
        self.assertGreater(len(lignes), 2)
        self.assertEqual(lignes[-1], "fin")


class Mcp(unittest.TestCase):
    def demander(self, methode, **params):
        sortie = io.StringIO()
        fil = mcp.Serveur(sortie).traiter({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})
        if fil:
            fil.join(5)
        return json.loads(sortie.getvalue())

    def test_poignee_de_main_et_outils(self):
        r = self.demander("initialize", protocolVersion="2025-03-26")
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        noms = [o["name"] for o in self.demander("tools/list")["result"]["tools"]]
        self.assertEqual(noms, ["lire_page", "attendre_message", "repondre"])
        self.assertIn("error", self.demander("inconnue"))

    def test_resultat_et_erreur(self):
        with patch.object(dialogue.Dialogue, "lire", return_value=("Test", b"png")):
            types = [c["type"] for c in self.demander("tools/call", name="lire_page")["result"]["content"]]
            self.assertEqual(types, ["text", "image"])
        with patch.object(dialogue.Dialogue, "lire", side_effect=tablette.ErreurTablette("non")):
            self.assertTrue(self.demander("tools/call", name="lire_page")["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
