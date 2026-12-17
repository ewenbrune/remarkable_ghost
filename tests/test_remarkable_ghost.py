import math
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost import HAUTEUR, LARGEUR, cli, dessin, dialogue, ecoute, ecran, mcp, stylet, tablette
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


def ecrire(suivi, points, pression=900, heure=0.0):
    for image in images_trait(points, pression=pression):
        for k in range(7):
            suivi.stylet(*struct.unpack_from("<HHi", image, k * 16 + 8), heure)


def glisser(suivi, y0, y1):
    for e in [(3, 47, 0), (3, 57, 5), (3, 53, 700), (3, 54, y0), (0, 0, 0), (3, 54, y1), (0, 0, 0), (3, 57, -1), (0, 0, 0)]:
        suivi.doigt(*e)


class EcouteDirecte(unittest.TestCase):
    def test_suit_les_traits_et_ignore_les_notres(self):
        s = ecoute.Suivi()
        ecrire(s, [(100, 200), (150, 260)], heure=10)
        ecrire(s, [(100, 900), (150, 900)], pression=stylet.PRESSION, heure=11)
        self.assertAlmostEqual(s.bas, 260, delta=1)
        self.assertFalse(s.message_fini(2, 11))
        self.assertTrue(s.message_fini(2, 12))
        s.nouveau = False
        self.assertFalse(s.message_fini(2, 99))

    def test_defilement(self):
        s = ecoute.Suivi()
        ecrire(s, [(100, 1500), (150, 1500)])
        glisser(s, 900, 920)
        self.assertIsNotNone(s.bas)
        glisser(s, 1200, 300)
        self.assertIsNone(s.bas)
        ecrire(s, [(100, 700), (150, 700)])
        self.assertAlmostEqual(s.bas, 700, delta=1)


def page_avec(*bandes):
    """Écran blanc, avec des bandes de texte [y0, y1[."""
    g = bytearray(b"\xff") * (LARGEUR * HAUTEUR)
    for y0, y1 in bandes:
        g[y0 * LARGEUR:y1 * LARGEUR] = bytes(LARGEUR * (y1 - y0))
    return bytes(g)


class Ecran(unittest.TestCase):
    def test_capture_et_adresse_retrouvee(self):
        octets = LARGEUR * HAUTEUR * 4
        entete = lambda n: struct.pack("<II", 0, n | 2)
        petit = (entete(8192) + bytes(8184))
        image = entete(octets + 4096) + b"\x01\x02\x03\x04" * (LARGEUR * HAUTEUR) + bytes(4088)
        memoire = petit + image
        with patch.object(ecran, "_adresse", None), \
                patch.object(ecran, "executer", return_value=b"10000-20000 rw-s 0 /dev/fb0\n20000-2000000 rw-p 0\n"), \
                patch.object(ecran, "_memoire", lambda a, n: memoire[a - 0x20000:a - 0x20000 + n]):
            self.assertEqual(ecran.capturer(), b"\x02" * (LARGEUR * HAUTEUR))

    def test_reduire_garde_les_traits_fins(self):
        g = bytearray(b"\xff") * (LARGEUR * HAUTEUR)
        g[LARGEUR + 3] = 0
        petit, w, h = ecran.reduire(bytes(g))
        self.assertEqual((len(petit), petit[1], petit[0]), (w * h, 0, 255))


class Conversation(unittest.TestCase):
    def test_place_sous_le_message_sans_toucher_au_texte(self):
        g = page_avec((300, 400), (500, 900))
        lignes, y, corps, _ = dialogue.chercher_place(g, "Oui", bas=400)
        self.assertEqual((lignes, corps), (["Oui"], 45))
        self.assertGreater(y - corps, 900)

    def test_message_mal_situe_repond_sous_tout_le_reste(self):
        y = dialogue.chercher_place(page_avec((300, 400), (700, 800)), "Oui")[1]
        self.assertGreater(y, 800)

    def test_fleche_devant_la_reponse(self):
        g = page_avec((300, 400), (700, 800))
        d = dialogue.Dialogue(ecoute.Ecoute())
        with patch.object(d, "_tracer") as tracer:
            d._signaler(g)
            ys = [y for t in tracer.call_args[0][0] for _, y in t]
            attendu = dialogue.chercher_place(g, "Oui")[1]
            self.assertTrue(attendu - 45 < min(ys) and max(ys) <= attendu)
            d.ecoute.suivi.proche = True
            d._signaler(g)
            tracer.assert_called_once()

    def test_ecrit_plus_petit_ou_ailleurs_si_la_place_manque(self):
        self.assertEqual(dialogue.chercher_place(page_avec((0, 1750)), "Oui", bas=1750)[2], 32)
        self.assertLess(dialogue.chercher_place(page_avec((1000, 1872)), "Oui", bas=1800)[1], 1000)
        self.assertIsNone(dialogue.chercher_place(page_avec((0, 1872)), "Oui"))

    def test_repond_et_attend(self):
        e = ecoute.Ecoute()
        envoyes = []
        with patch.object(e, "demarrer"), patch.object(tablette, "trouver", return_value={"id": "d", "visibleName": "T"}), \
                patch.object(tablette, "exiger_affiche"), patch.object(ecran, "capturer", return_value=page_avec()), \
                patch.object(tablette, "affichage", return_value=tablette.Affichage(False)), \
                patch.object(dialogue, "envoyer", lambda images, delai: envoyes.extend(images)):
            d = dialogue.Dialogue(e)
            ecrire(e.suivi, [(200, 500), (240, 560)])
            self.assertTrue(d.attendre(0, 0).startswith(b"\x89PNG"))
            signe = [struct.unpack_from("<HHi", i, 3 * 16 + 8)[2] / 15725 * LARGEUR for i in envoyes]
            self.assertLess(max(signe), dialogue.GAUCHE - dialogue.MARGE)      # ne gêne pas la réponse
            self.assertIsNone(d.attendre(0, 0))
            with patch.object(d, "_verifier_encre"):
                self.assertEqual(d.repondre("Oui"), ("T", True))
            self.assertGreater(e.suivi.bas, 600)
            self.assertTrue(envoyes)

    def test_coupe_les_lignes(self):
        lignes = dialogue.couper("un mot " * 30 + "\nfin", 45)
        self.assertGreater(len(lignes), 2)
        self.assertEqual(lignes[-1], "fin")


class Dessin(unittest.TestCase):
    def test_toutes_les_formes(self):
        for genre, n in dessin.MINIMUM.items():
            with self.subTest(genre):
                traits = dessin.tracer_formes([{"forme": genre, "points": [[100, 200], [300, 260], [350, 400]][:n], "texte": "Oui"}])
                for t in traits:
                    images_trait(t)
                with self.assertRaises(ValueError):
                    dessin.tracer_formes([{"forme": genre, "points": []}])

    def test_rectangle_a_l_echelle_de_l_ecran(self):
        points = [p for t in dessin.tracer_formes([{"forme": "rectangle", "points": [[100, 200], [300, 260]]}]) for p in t]
        self.assertEqual((min(points), max(points)), ((200, 400), (600, 520)))

    def test_rectangle_d_un_seul_trait_lent_aux_coins(self):
        trait, = dessin.tracer_formes([{"forme": "rectangle", "points": [[100, 200], [300, 260]]}])
        for coin in [(600, 400), (600, 520), (200, 520)]:
            k = trait.index(coin)
            self.assertLess(math.dist(trait[k - 1], coin), 1)
            self.assertLess(math.dist(coin, trait[k + 1]), 1)
        self.assertGreater(max(map(math.dist, trait, trait[1:])), 4)

    def test_refuse_hors_ecran_bouton_et_trop_long(self):
        for points in ([[100, 100], [800, 100]], [[10, 10], [200, 200]], [[100, 100], [600, 900]] * 60):
            with self.assertRaises(ValueError):
                dessin.tracer_formes([{"forme": "ligne", "points": points}])

    def test_refuse_si_la_page_a_bouge(self):
        avant = page_avec((300, 400))
        self.assertFalse(dialogue.page_changee(avant, page_avec((300, 400), (700, 800))))
        d = dialogue.Dialogue(ecoute.Ecoute())
        formes = [{"forme": "ligne", "points": [[100, 100], [200, 100]]}]
        with patch.object(d, "_preparer", return_value={"visibleName": "T"}), patch.object(d, "_tracer") as tracer, \
                patch.object(dialogue.time, "sleep"), patch.object(ecran, "capturer", return_value=page_avec((600, 700))):
            for vu in (None, avant):
                d.vu = vu
                with self.assertRaisesRegex(tablette.ErreurTablette, "lire_page"):
                    d.dessiner(formes)
            tracer.assert_not_called()
            d.vu = page_avec((600, 700))
            with self.assertRaisesRegex(tablette.ErreurTablette, "stylo"):        # gomme : un seul trait d'essai
                d.dessiner(formes + [{"forme": "ligne", "points": [[100, 320], [200, 320]]}])
            essai, = tracer.call_args[0][0]
            self.assertEqual((essai[0], essai[-1]), ((200, 200), (400, 200)))
            with self.assertRaisesRegex(tablette.ErreurTablette, "zone vide"):
                d.dessiner([{"forme": "ligne", "points": [[100, 320], [200, 320]]}])
            tracer.reset_mock()
            d._verifier_encre = lambda trait: None
            self.assertTrue(d.dessiner(formes)[1].startswith(b"\x89PNG"))
            tracer.assert_called_once()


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
        self.assertEqual(noms, ["lire_page", "attendre_message", "repondre", "dessiner"])
        self.assertIn("error", self.demander("inconnue"))

    def test_resultat_et_erreur(self):
        with patch.object(dialogue.Dialogue, "lire", return_value=("Test", b"png")):
            types = [c["type"] for c in self.demander("tools/call", name="lire_page")["result"]["content"]]
            self.assertEqual(types, ["text", "image"])
        with patch.object(dialogue.Dialogue, "lire", side_effect=tablette.ErreurTablette("non")):
            self.assertTrue(self.demander("tools/call", name="lire_page")["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
