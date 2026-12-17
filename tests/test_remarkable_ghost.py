import math
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost import HAUTEUR, LARGEUR, barre, cli, dessin, dialogue, ecoute, ecran, mcp, stylet, tablette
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
            self.assertEqual(ecran.capturer(), b"\x01" * (LARGEUR * HAUTEUR))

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
            with patch.object(d, "_encre_posee", return_value=page_avec()):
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
            with patch.object(d.barre, "revenir_au_stylo", return_value=False), \
                    self.assertRaisesRegex(tablette.ErreurTablette, "stylo"):     # un seul trait d'essai
                d.dessiner(formes + [{"forme": "ligne", "points": [[100, 320], [200, 320]]}])
            essai, = tracer.call_args[0][0]
            self.assertEqual((essai[0], essai[-1]), ((200, 200), (400, 200)))
            with self.assertRaisesRegex(tablette.ErreurTablette, "zone vide"):
                d.dessiner([{"forme": "ligne", "points": [[100, 320], [200, 320]]}])
            tracer.reset_mock()
            d._encre_posee = lambda avant, trait: avant
            self.assertTrue(d.dessiner(formes)[1].startswith(b"\x89PNG"))
            tracer.assert_called_once()


class TabletteSimulee:
    """Page, barre d'outils et annulation, pilotées par les évènements du stylet."""

    def __init__(self, bouton="stylo"):
        self.bouton, self.genre, self.ouverte, self.menu = bouton, 1, False, False
        self.reglages = {i: [1, 0] for i in range(9)}
        self.lasso, self.menu_gomme = True, False
        self.page, self.historique, self.encre = bytearray(b"\xff") * (LARGEUR * HAUTEUR), [], 0

    def carre(self, g, x, y, r, valeur=0):
        for ligne in range(max(0, int(y) - r), min(HAUTEUR, int(y) + r + 1)):
            a, b = max(0, int(x) - r), min(LARGEUR, int(x) + r + 1)
            g[ligne * LARGEUR + a:ligne * LARGEUR + b] = bytes([valeur]) * (b - a)

    def cases(self):
        noms, cases = barre.couleurs(barre.TYPES[self.genre])
        return cases[:len(noms)]

    def capturer(self):
        g = bytearray(self.page)
        for k in range(90):
            self.carre(g, 56 + 19 * math.cos(k / 14), 56 + 19 * math.sin(k / 14), 1)
        if self.ouverte:
            for y in range(112, HAUTEUR):
                g[y * LARGEUR:y * LARGEUR + 112] = b"\xff" * 112
            self.carre(g, *barre.BOUTONS[self.bouton], 55)
            if self.bouton == "gomme" and self.lasso:
                self.carre(g, 38, 486, 2, 255)
            if self.menu_gomme:
                self.carre(g, *barre.MODES_GOMME[self.lasso], 55)
        if self.menu:
            for y in range(112, 1180):
                g[y * LARGEUR + 112:y * LARGEUR + 512] = b"\xff" * 400
            self.carre(g, *barre.CASES_TYPES[self.genre], 55)
            if self.genre != 2:
                self.carre(g, *barre.CASES_EPAISSEURS[self.reglages[self.genre][0]], 55)
            self.carre(g, *self.cases()[self.reglages[self.genre][1]], 55)
        return bytes(g)

    def envoyer(self, images, delai=0):
        etat, trait = {}, []
        for image in images:
            for k in range(7):
                genre, code, valeur = struct.unpack_from("<HHi", image, k * 16 + 8)
                etat[genre, code] = valeur
            if etat[1, 330]:
                trait.append((etat[3, 1] / 15725 * LARGEUR, (1 - etat[3, 0] / 20966) * HAUTEUR))
            elif trait:
                self.geste(trait)
                trait = []

    def geste(self, trait):
        (x, y), appui = trait[0], max(math.dist(trait[0], p) for p in trait) < 5
        pres = lambda case: max(abs(x - case[0]), abs(y - case[1])) < 50
        if appui and pres(barre.CERCLE):
            self.ouverte = not self.ouverte
        elif appui and self.ouverte and x < 112:
            if pres(barre.ANNULER) and self.historique:
                self.page = self.historique.pop()
            for nom, case in barre.BOUTONS.items():
                if pres(case):
                    self.menu = nom == self.bouton == "stylo" and not self.menu
                    self.menu_gomme = nom == self.bouton == "gomme" and not self.menu_gomme
                    self.bouton = nom
        elif appui and self.menu_gomme:
            self.lasso = pres(barre.MODES_GOMME[1])
        elif appui and self.menu:
            for i, case in enumerate(barre.CASES_TYPES):
                if pres(case):
                    self.genre = i
                    return
            for rang, cases in enumerate(([] if self.genre == 2 else barre.CASES_EPAISSEURS, self.cases())):
                for i, case in enumerate(cases):
                    if pres(case):
                        self.reglages[self.genre][rang] = i
        else:
            gomme = self.bouton == "gomme"
            avant = bytearray(self.page)
            if gomme and self.lasso:
                for y in range(HAUTEUR):
                    xs = sorted(a + (y - b) * (c - a) / (d - b) for (a, b), (c, d) in zip(trait, trait[1:] + trait[:1])
                                if (b <= y) != (d <= y))
                    for x0, x1 in zip(xs[::2], xs[1::2]):
                        self.page[y * LARGEUR + int(x0):y * LARGEUR + int(x1)] = b"\xff" * (int(x1) - int(x0))
                trait = []
            for p in trait:
                self.carre(self.page, *p, 20 if gomme else 3, 255 if gomme else self.encre)
            if avant != self.page:
                self.historique.append(avant)


class Outils(unittest.TestCase):
    def preparer(self, bouton="stylo"):
        t, d = TabletteSimulee(bouton), dialogue.Dialogue(ecoute.Ecoute())
        for cible, nom, valeur in [(ecran, "capturer", t.capturer), (barre, "envoyer", t.envoyer), (dialogue, "envoyer", t.envoyer),
                                   (dialogue.time, "sleep", lambda s: None), (d.ecoute, "demarrer", lambda: None),
                                   (tablette, "trouver", lambda c=None: {"id": "d", "visibleName": "T"}),
                                   (tablette, "exiger_affiche", lambda doc: None)]:
            p = patch.object(cible, nom, valeur)
            p.start()
            self.addCleanup(p.stop)
        return t, d

    def test_change_d_outil_puis_remet_celui_de_l_utilisateur(self):
        t, d = self.preparer("gomme")
        d.choisir_outil("marqueur", "epais", "rouge")
        self.assertEqual((t.bouton, t.genre, t.reglages[6], t.ouverte, t.menu), ("stylo", 6, [2, 4], False, False))
        d.choisir_outil("surligneur", couleur="vert")
        self.assertEqual((t.genre, t.reglages[2][1]), (2, 4))
        d._rendre_outil()
        self.assertEqual((t.bouton, t.genre, t.ouverte, t.menu), ("gomme", 1, False, False))
        self.assertEqual(t.reglages, {i: [1, 0] for i in range(9)})
        self.assertIsNone(d.barre.origine)

    def test_ne_remet_rien_si_l_utilisateur_a_choisi_entre_temps(self):
        t, d = self.preparer()
        d.choisir_outil("marqueur")
        t.bouton = "texte"
        d._rendre_outil()
        self.assertEqual((t.bouton, t.genre, t.ouverte), ("texte", 6, False))

    def test_refuse_un_choix_impossible(self):
        for choix in (("plume",), ("surligneur", "fin"), ("bille", None, "rose"), ("bille", None, "blanc"), ("gomme", "fin")):
            with self.assertRaises(ValueError):
                barre.verifier(*choix)

    def test_ne_touche_a_rien_sans_la_barre(self):
        with patch.object(ecran, "capturer", return_value=page_avec((600, 700))), \
                patch.object(barre, "envoyer") as envoyer, self.assertRaises(tablette.ErreurTablette):
            barre.Barre().choisir("bille")
        envoyer.assert_not_called()

    def test_repasse_au_stylo_et_ecrit(self):
        t, d = self.preparer("gomme")
        d.repondre("Oui")
        self.assertEqual((t.bouton, t.ouverte), ("stylo", False))
        self.assertIn(0, t.page)

    def test_gomme_seulement_la_zone_et_annule(self):
        t, d = self.preparer()
        d.lire()
        d.dessiner([{"forme": "ligne", "points": [[100, 300], [600, 300]]}, {"forme": "ligne", "points": [[100, 500], [600, 500]]}])
        dessin = bytes(t.page)
        d.gommer([[[200, 280], [400, 320]], [[300, 700], [400, 800]]])
        self.assertEqual((t.bouton, t.ouverte), ("stylo", False))
        self.assertEqual([t.page[600 * LARGEUR + x] for x in (300, 600, 1000)], [0, 255, 0])
        self.assertEqual(t.page[1000 * LARGEUR + 600], 0)
        self.assertEqual(d.annuler()[:2], ("effacement", True))
        self.assertEqual(t.page, dessin)
        self.assertEqual(d.annuler()[:2], ("dessin", True))
        self.assertNotIn(0, t.page)
        with self.assertRaisesRegex(tablette.ErreurTablette, "aucune action"):
            d.annuler()

    def test_annule_la_reponse_mais_jamais_l_utilisateur(self):
        t, d = self.preparer()
        t.envoyer(images_trait([(300, 300), (500, 300)]))
        utilisateur = bytes(t.page)
        d.repondre("Une réponse de\nplusieurs traits")
        self.assertEqual(d.annuler()[:2], ("réponse", True))
        self.assertEqual(t.page, utilisateur)
        d.repondre("Oui")
        ecrire(d.ecoute.suivi, [(300, 900), (500, 900)])
        with self.assertRaisesRegex(tablette.ErreurTablette, "a écrit depuis"):
            d.annuler()
        self.assertFalse(t.ouverte)

    def test_encre_claire(self):
        t, d = self.preparer()
        t.encre = 230
        d.lire()
        d.dessiner([{"forme": "ligne", "points": [[100, 300], [600, 300]]}])
        d.gommer([[[200, 280], [400, 320]]])
        self.assertEqual([d.annuler()[:2], d.annuler()[:2]], [("effacement", True), ("dessin", True)])
        self.assertEqual(set(t.page), {255})

    def test_gommer_dans_le_vide(self):
        _, d = self.preparer()
        d.lire()
        with self.assertRaisesRegex(tablette.ErreurTablette, "rien n'a été effacé"):
            d.gommer([[[200, 280], [400, 320]]])
        self.assertEqual(d.actions, [])

    def test_lasso_de_forme_libre_et_mode_de_gomme_remis(self):
        t, d = self.preparer("gomme")
        t.lasso = False
        for x in (400, 1000):
            t.carre(t.page, x, 1000, 30)
        d.lire()
        d.gommer([[[150, 450], [300, 450], [150, 600]]])        # triangle autour du premier carré
        self.assertEqual([t.page[1000 * LARGEUR + x] for x in (400, 1000)], [255, 0])
        self.assertEqual((t.bouton, t.lasso, t.ouverte, t.menu_gomme), ("gomme", False, False, False))
        self.assertEqual(d.annuler()[:2], ("effacement", True))
        self.assertEqual(t.page[1000 * LARGEUR + 400], 0)

    def test_zones_refusees(self):
        _, d = self.preparer()
        for zone in ([[200, 200]], [[200, 200], [200, 300]], [[20, 200], [200, 300]], [[600, 20], [690, 60]], [[100, 100], [800, 200]]):
            with self.assertRaises(ValueError):
                d.gommer([zone])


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
        self.assertEqual(noms, ["lire_page", "attendre_message", "repondre", "dessiner", "gommer", "annuler", "choisir_outil"])
        self.assertIn("error", self.demander("inconnue"))

    def test_resultat_et_erreur(self):
        with patch.object(dialogue.Dialogue, "lire", return_value=("Test", b"png")):
            types = [c["type"] for c in self.demander("tools/call", name="lire_page")["result"]["content"]]
            self.assertEqual(types, ["text", "image"])
        with patch.object(dialogue.Dialogue, "lire", side_effect=tablette.ErreurTablette("non")):
            self.assertTrue(self.demander("tools/call", name="lire_page")["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
