"""Conversation complète sur la tablette simulée."""
import unittest
from functools import partial
from unittest.mock import patch

from remarkable_ghost import outils
from remarkable_ghost.appareil import bulle, calques, documents, stylet
from remarkable_ghost.appareil.connexion import ErreurTablette
from remarkable_ghost.appareil.stylet import images_trait
from remarkable_ghost.geometrie import LARGEUR
from remarkable_ghost.image.encre import aplat_efface
from remarkable_ghost.image.page_rm import Calque
from remarkable_ghost.trace import mise_en_page

from . import simulateur
from .simulateur import brancher, ecrire, glisser_a, toucher


class Conversation(unittest.TestCase):
    def test_attend_signale_et_repond_dessous(self):
        t, d = brancher(self)
        ecrire(d.ecoute.suivi, [(200, 500), (240, 560)])
        self.assertTrue(d.attendre(0, 0).startswith(b"\x89PNG"))
        encre = [i % LARGEUR for i, v in enumerate(t.page) if v == 0]
        self.assertTrue(encre and max(encre) < mise_en_page.GAUCHE - mise_en_page.MARGE)    # la flèche ne gêne pas la réponse
        self.assertIsNone(d.attendre(0, 0))
        self.assertEqual(d.repondre("Oui"), ("T", "dessous"))
        self.assertGreater(d.ecoute.bas, 600)

    def test_pas_de_fleche_si_le_stylet_est_proche(self):
        t, d = brancher(self)
        d.ecoute.suivi.proche = True
        d._signaler(t.capturer())
        self.assertNotIn(0, t.page)

    def test_refuse_de_dessiner_si_la_page_a_bouge(self):
        t, d = brancher(self)
        formes = [{"forme": "ligne", "points": [[100, 100], [200, 100]]}]
        with self.assertRaisesRegex(ErreurTablette, "lire_page"):
            d.dessiner(formes)                                  # aucune image vue
        t.carre(t.page, 700, 700, 60)
        d.lire()
        t.page[:] = b"\xff" * len(t.page)
        with self.assertRaisesRegex(ErreurTablette, "lire_page"):
            d.dessiner(formes)
        self.assertNotIn(0, t.page)

    def test_essaie_un_seul_trait_avant_de_dessiner(self):
        t, d = brancher(self)
        t.carre(t.page, 300, 640, 60)
        d.lire()
        sur_le_texte = {"forme": "ligne", "points": [[130, 320], [160, 320]]}
        with self.assertRaisesRegex(ErreurTablette, "zone vide"):
            d.dessiner([sur_le_texte])
        with patch.object(stylet, "tracer") as tracer, patch.object(d.selection, "revenir_au_stylo", return_value=False), \
                self.assertRaisesRegex(ErreurTablette, "stylo"):
            d.dessiner([sur_le_texte, {"forme": "ligne", "points": [[100, 100], [200, 100]]}])
        essai, = tracer.call_args[0][0]
        self.assertEqual((essai[0], essai[-1]), ((200, 200), (400, 200)))


class Outils(unittest.TestCase):
    def test_change_d_outil_puis_remet_celui_de_l_utilisateur(self):
        t, d = brancher(self, "gomme")
        d.choisir_outil("marqueur", "epais", "rouge")
        self.assertEqual((t.bouton, t.genre, t.reglages[6], t.ouverte, t.menu), ("stylo", 6, [2, 4], False, False))
        d.choisir_outil("surligneur", couleur="vert")
        self.assertEqual((t.genre, t.reglages[2][1]), (2, 4))
        d.rendre_outil()
        self.assertEqual((t.bouton, t.genre, t.ouverte, t.menu), ("gomme", 1, False, False))
        self.assertEqual(t.reglages, {i: [1, 0] for i in range(9)})
        self.assertIsNone(d.selection.origine)

    def test_ne_remet_rien_si_l_utilisateur_a_choisi_entre_temps(self):
        t, d = brancher(self)
        d.choisir_outil("marqueur")
        t.bouton = "texte"
        d.rendre_outil()
        self.assertEqual((t.bouton, t.genre, t.ouverte), ("texte", 6, False))

    def test_repasse_au_stylo_et_ecrit(self):
        t, d = brancher(self, "gomme")
        d.repondre("Oui")
        self.assertEqual((t.bouton, t.ouverte), ("stylo", False))
        self.assertIn(0, t.page)

    def test_gomme_seulement_la_zone_et_annule(self):
        t, d = brancher(self)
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
        with self.assertRaisesRegex(ErreurTablette, "aucune action"):
            d.annuler()

    def test_annule_la_reponse_mais_jamais_l_utilisateur(self):
        t, d = brancher(self)
        t.envoyer(images_trait([(300, 300), (500, 300)]))
        utilisateur = bytes(t.page)
        d.repondre("Une réponse de\nplusieurs traits")
        self.assertEqual(d.annuler()[:2], ("réponse", True))
        self.assertEqual(t.page, utilisateur)
        d.repondre("Oui")
        ecrire(d.ecoute.suivi, [(300, 900), (500, 900)])
        with self.assertRaisesRegex(ErreurTablette, "aucune action"):
            d.annuler()
        self.assertFalse(t.ouverte)

    def test_encre_claire(self):
        t, d = brancher(self)
        t.encre = 230
        d.lire()
        d.dessiner([{"forme": "ligne", "points": [[100, 300], [600, 300]]}])
        d.gommer([[[200, 280], [400, 320]]])
        self.assertEqual([d.annuler()[:2], d.annuler()[:2]], [("effacement", True), ("dessin", True)])
        self.assertEqual(set(t.page), {255})

    def test_petite_zone_isolee_au_bout_gomme(self):
        t, d = brancher(self)
        for x in (400, 1000):
            t.carre(t.page, x, 1000, 30)
        d.lire()
        with patch.object(stylet, "appuyer") as appuyer:
            d.gommer([[[180, 480], [220, 520]]])
        appuyer.assert_not_called()                             # barre d'outils jamais ouverte
        self.assertEqual([t.page[1000 * LARGEUR + x] for x in (370, 400, 430, 1000)], [255, 255, 255, 0])
        self.assertEqual(d.annuler()[:2], ("effacement", True))
        self.assertEqual(t.page[1000 * LARGEUR + 400], 0)

    def test_lasso_si_de_l_encre_est_trop_pres(self):
        for encre in (0, 200):                                  # foncée : vue avant ; claire : vue après, puis annulée
            with self.subTest(encre):
                t, d = brancher(self)
                t.carre(t.page, 400, 1000, 30)
                t.carre(t.page, 400, 1048, 3, encre)
                d.lire()
                d.gommer([[[180, 480], [220, 520]]])
                self.assertEqual([t.page[y * LARGEUR + 400] for y in (1000, 1048)], [255, encre])
                self.assertEqual(len(d.historique.actions), 1)

    def test_lasso_si_un_trait_large_est_mordu_de_loin(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        t.carre(t.page, 400, 1075, 3, 200)                      # hors de la bande regardée avant d'effacer
        d.lire()
        with patch.object(simulateur, "RAYON_GOMME", 60):
            d.gommer([[[180, 480], [220, 520]]])
        self.assertEqual([t.page[y * LARGEUR + 400] for y in (1000, 1075)], [255, 200])

    def test_signale_une_annulation_incomplete(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        t.carre(t.page, 400, 1048, 3, 200)
        d.lire()
        with patch("remarkable_ghost.historique.Action.annuler"), self.assertRaisesRegex(ErreurTablette, "débordé"):
            d.gommer([[[180, 480], [220, 520]]])

    def test_gommer_dans_le_vide(self):
        _, d = brancher(self)
        d.lire()
        with self.assertRaisesRegex(ErreurTablette, "rien n'a été effacé"):
            d.gommer([[[200, 280], [400, 320]]])
        self.assertEqual(d.historique.actions, [])

    def test_lasso_de_forme_libre_et_mode_de_gomme_remis(self):
        t, d = brancher(self, "gomme")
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
        _, d = brancher(self)
        for zone in ([[200, 200]], [[200, 200], [200, 300]], [[20, 200], [200, 300]], [[600, 20], [690, 60]], [[100, 100], [800, 200]]):
            with self.assertRaises(ValueError):
                d.gommer([zone])


class SurNotreCalque(unittest.TestCase):
    LIGNE = [{"forme": "ligne", "points": [[300, 300], [400, 300]]}]

    def preparer(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)                          # écriture de l'utilisateur
        d.lire()
        return t, d

    def encres(self, t, x, y):
        return [c[y * LARGEUR + x] for c in t.calques]

    def test_dessine_sur_un_nouveau_calque_puis_le_reprend(self):
        t, d = self.preparer()
        d.dessiner(self.LIGNE, mon_calque=True)
        self.assertEqual((self.encres(t, 700, 600), t.actif), ([0, 255], 1))
        d.dessiner([{"forme": "ligne", "points": [[300, 350], [400, 350]]}], mon_calque=True)
        self.assertEqual((self.encres(t, 700, 700), t.actif), ([0, 255], 1))
        self.assertFalse(t.ouverte or t.menu_calques)

    def test_gommer_notre_calque_epargne_l_utilisateur(self):
        t, d = self.preparer()
        with self.assertRaisesRegex(ErreurTablette, "pas de calque"):
            d.gommer([[[180, 480], [220, 520]]], mon_calque=True)
        self.assertEqual(len(t.calques), 1)
        d.dessiner([{"forme": "ligne", "points": [[150, 500], [250, 500]]}, *self.LIGNE], mon_calque=True)
        d.gommer([[[140, 480], [260, 520]]], mon_calque=True)
        self.assertEqual((self.encres(t, 400, 1000), self.encres(t, 700, 600), t.actif), ([255, 0], [0, 255], 1))

    def test_annuler_rend_aussi_les_calques(self):
        t, d = self.preparer()
        depart = bytes(t.page)
        d.repondre("Oui", mon_calque=True)
        d.lire()
        d.dessiner(self.LIGNE, mon_calque=True)
        self.assertEqual(d.annuler()[:2], ("dessin", True))
        self.assertEqual((len(t.calques), t.actif), (2, 1))
        self.assertEqual(d.annuler()[:2], ("réponse", True))
        self.assertEqual((t.calques, t.actif, t.historique), ([depart], 0, []))

    def test_retrouve_notre_calque_dans_le_fichier(self):
        t, d = self.preparer()
        t.calques.insert(0, bytearray(b"\xff" * len(t.page)))
        t.calques.insert(0, bytearray(b"\xff" * len(t.page)))
        t.actif = 2
        trait = [(-327.0 + k, 1000.0) for k in range(50)]
        lus = [Calque(True, [], False), Calque(True, [trait], True), Calque(True, [trait], False)]
        with patch.object(documents, "pages_recentes", lambda doc: [b""]), patch.object(calques, "lire_calques", lambda b: lus):
            d.dessiner(self.LIGNE, mon_calque=True)
            self.assertEqual((self.encres(t, 700, 600), t.actif), ([255, 0, 255], 2))
            t.masques = {1}
            d.lire()
            with self.assertRaisesRegex(ErreurTablette, "masqué"):
                d.dessiner(self.LIGNE, mon_calque=True)
        self.assertEqual((len(t.calques), t.actif, t.menu_calques), (3, 2, False))

    def test_revient_meme_apres_une_erreur(self):
        t, d = self.preparer()
        with patch.object(d, "_ecrire", side_effect=ErreurTablette("panne")), self.assertRaisesRegex(ErreurTablette, "panne"):
            d.dessiner(self.LIGNE, mon_calque=True)
        self.assertEqual((len(t.calques), t.actif, d.historique.actions), (2, 1, []))


class DansUnPdf:
    """Sans bouton « texte », tout remonte dans la barre : viser les calques au même endroit toucherait « annuler »."""

    def setUp(self):
        p = patch.dict(globals(), brancher=partial(brancher, pdf=True))
        p.start()
        self.addCleanup(p.stop)


class OutilsPdf(DansUnPdf, Outils):
    pass


class SurNotreCalquePdf(DansUnPdf, SurNotreCalque):
    pass


class Vue(unittest.TestCase):
    def page_pleine(self):
        t, d = brancher(self)
        for y in range(100, 1860, 60):
            t.carre(t.page, 700, y, 15)
            t.page[y * LARGEUR + 150:y * LARGEUR + 1300] = bytes(1150)
        return t, d

    def test_descend_quand_la_page_est_pleine(self):
        t, d = self.page_pleine()
        self.assertEqual(d.repondre("Oui"), ("T", "plus bas"))
        self.assertGreater(t.descente, 1000)
        self.assertGreater(d.ecoute.bas, mise_en_page.RAPPEL)
        d.lire()
        self.assertEqual(d.annuler()[:2], ("réponse", True))

    def test_descend_plutot_que_d_ecrire_au_dessus(self):
        for carnet, attendu in ((True, "plus bas"), (False, "dessus")):
            t, d = brancher(self)
            t.page[1500 * LARGEUR:1860 * LARGEUR] = bytes(360 * LARGEUR)
            with patch.object(documents, "est_un_carnet", lambda doc: carnet):
                self.assertEqual(d.repondre("Oui"), ("T", attendu))

    def test_ne_descend_pas_dans_un_pdf(self):
        t, d = self.page_pleine()
        with patch.object(documents, "est_un_carnet", lambda doc: False), self.assertRaisesRegex(ErreurTablette, "pas assez"):
            d.repondre("Oui")
        self.assertEqual(t.descente, 0)

    def test_remet_la_page_si_descendre_ne_suffit_pas(self):
        t, d = self.page_pleine()
        avant = bytes(t.page)
        with patch.object(mise_en_page, "chercher_place", lambda *a, **k: None), self.assertRaisesRegex(ErreurTablette, "pas assez"):
            d.repondre("Oui")
        self.assertEqual((t.descente, bytes(t.page)), (0, avant))

    def test_zoom_rendu_avant_d_attendre(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        with self.assertRaises(ValueError):
            d.deplacer_vue("zoomer")
        d.lire()
        d.deplacer_vue("zoomer", centre=[200, 500])
        self.assertTrue(t.zoom)
        ligne = lambda y: [{"forme": "ligne", "points": [[300, y], [400, y]]}]
        with self.assertRaisesRegex(ErreurTablette, "étiquette"):
            d.dessiner(ligne(30))
        with self.assertRaisesRegex(ErreurTablette, "zoomée"):
            d.dessiner(ligne(300), mon_calque=True)
        d.attendre(0, 0)
        self.assertFalse(t.zoom or d.avant_zoom)

    def test_retrouve_sa_place_apres_un_zoom(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        d.deplacer_vue("descendre", 100)
        d.ecoute.bas = 830
        d.deplacer_vue("zoomer", centre=[200, 400])
        d.rendre_vue()
        self.assertEqual((t.descente, t.zoom, d.ecoute.bas), (200, False, 830))

    def test_vue_normale_remonte_en_haut(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        d.deplacer_vue("descendre", 300)
        d.deplacer_vue("zoomer", centre=[200, 200])
        self.assertEqual(t.descente, 600)
        d.deplacer_vue("normale")
        self.assertEqual((t.descente, t.zoom, t.page[1000 * LARGEUR + 400]), (0, False, 0))


class BulleParDessus(unittest.TestCase):
    def test_s_affiche_sans_rien_ecrire_puis_s_efface(self):
        for pdf in (False, True):
            t, d = brancher(self, pdf=pdf)
            d.lire()
            page = t.capturer()
            d.montrer_bulle("Bonjour !")
            self.assertEqual((d.bulle[:2], t.historique, t.ouverte), (t.surimpression, [], False))
            self.assertNotEqual(t.capturer(), page)
            d.dessiner([{"forme": "ligne", "points": [[300, 800], [400, 800]]}])     # la bulle est rangée avant
            self.assertIsNone(t.surimpression or d.bulle)
            self.assertEqual(len(t.historique), 1)

    def test_recommence_s_il_manque_un_bout(self):
        t, d = brancher(self)
        t.bulles_ratees = 2
        d.montrer_bulle("Bonjour !")
        self.assertEqual(t.surimpression, d.bulle[:2])
        t.bulles_ratees = 9
        with self.assertRaisesRegex(ErreurTablette, "repondre"):
            d.montrer_bulle("Bonsoir !")
        self.assertIsNone(t.surimpression or d.bulle)

    def test_se_place_sans_rien_cacher_et_remplace_la_precedente(self):
        t, d = brancher(self)
        t.page[100 * LARGEUR:900 * LARGEUR] = bytes(800 * LARGEUR)
        d.montrer_bulle("Bonjour !")
        x, y = t.surimpression[1][:2]
        self.assertTrue(900 <= y < 925, y)
        d.montrer_bulle("Encore !")
        self.assertEqual(t.surimpression[1][:2], (x, y))                # la précédente ne compte pas comme de l'encre
        d.montrer_bulle("Ici !", centre=[690, 930])
        self.assertEqual(t.surimpression[1][2:], (1330, 1860))     # ramenée dans l'écran

    def test_n_efface_rien_si_l_utilisateur_a_tourne_la_page(self):
        t, d = brancher(self)
        d.montrer_bulle("Bonjour !")
        t.surimpression = None
        d.repondre("Oui")
        self.assertIsNone(d.bulle)

    def test_dit_a_la_tablette_quelle_bulle_est_remplacee(self):
        t, d = brancher(self)
        d.montrer_bulle("Bonjour !")
        zone, appels = d.bulle[1], []
        with patch.object(bulle, "_redessiner", lambda *a: appels.append(a[1:2] + a[4:]) or t.redessiner(*a)):
            d.montrer_bulle("Encore !")
        self.assertEqual(appels, [("afficher", zone)])

    def test_la_croix_ferme_la_bulle(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1000, 30)
        page = t.capturer()
        d.montrer_bulle("Bonjour !")
        x, y = t.surimpression[1][2] - 30, t.surimpression[1][1] + 30
        toucher(d.ecoute.suivi, x - 300, y)
        d.fermer_si_demande()
        self.assertIsNotNone(t.surimpression)
        toucher(d.ecoute.suivi, x, y)
        with patch.object(d.ecoute, "prendre_message", lambda silence: d.bulle is None):
            self.assertTrue(d.attendre(5))
        self.assertEqual((t.capturer(), t.historique, d.ecoute.suivi.cibles), (page, [], {}))      # ni bulle, ni flèche

    def test_question_renvoie_le_bouton_touche(self):
        for bouton in ("oui", "non"):
            t, d = brancher(self)
            t.carre(t.page, 400, 1000, 30)
            page, montrer = t.capturer(), d.montrer_bulle

            def repondre(*args, **options):
                r = montrer(*args, **options)
                x0, y0, x1, y1 = d.ecoute.suivi.cibles[bouton]
                toucher(d.ecoute.suivi, (x0 + x1) // 2, (y0 + y1) // 2)
                return r

            with patch.object(d, "montrer_bulle", repondre):
                self.assertEqual(d.demander("On continue ?"), ("T", bouton, None))
            self.assertEqual((t.capturer(), t.historique, d.bulle), (page, [], None))

    def test_mode_assistant(self):
        t, d = brancher(self)
        d.assistant = False
        questions = []

        def demander(question, delai):
            questions.append(question)
            return "T", reponse, None

        with patch.object(d, "demander", demander):
            ecrire(d.ecoute.suivi, [(200, 500), (240, 560)])
            self.assertIsNone(d.attendre(0, 0))                         # en veille
            for reponse, actif in (("non", False), (None, False), ("oui", True)):
                glisser_a(d.ecoute.suivi, 3, 0, -400)
                self.assertIsNone(d.attendre(0, 0))                     # écrit avant l'activation
                self.assertEqual(d.assistant, actif)
            ecrire(d.ecoute.suivi, [(200, 700), (240, 760)])
            self.assertIsNotNone(d.attendre(0, 0))
            glisser_a(d.ecoute.suivi, 3, 0, -400)
            d.attendre(0, 0)
            ecrire(d.ecoute.suivi, [(200, 900), (240, 960)])
            self.assertIsNone(d.attendre(0, 0))
        self.assertFalse(d.assistant)
        self.assertEqual(questions, ["Activer l'assistant ?"] * 3 + ["Arrêter l'assistant ?"])

    def test_question_sans_bouton(self):
        t, d = brancher(self)
        ecrire(d.ecoute.suivi, [(200, 500), (240, 560)])                            # avant la question
        self.assertEqual(d.demander("On continue ?", 0.5), ("T", None, None))       # délai passé
        self.assertIsNone(t.surimpression)
        with patch.object(d.ecoute, "gestes", side_effect=range(999)):              # il écrit après la question
            _, reponse, image = d.demander("On continue ?", 5)
        self.assertEqual((reponse, image[:4], t.surimpression), ("message", b"\x89PNG", None))
        with patch("remarkable_ghost.dialogue.CONTROLE", 0), patch.object(bulle, "presente", lambda *a: False):
            self.assertEqual(d.demander("On continue ?", 5)[1], "partie")

    def test_pas_de_fleche_apres_une_bulle(self):
        t, d = brancher(self)
        d.montrer_bulle("Oui ou non ?")
        with patch.object(d.ecoute, "prendre_message", lambda silence: True):
            self.assertTrue(d.attendre(5))
        self.assertEqual(t.historique, [])


class FeuilleDeQuestions(unittest.TestCase):
    def ouvrir(self):
        t, d = brancher(self)
        d.assistant = False                                     # marche aussi en veille
        t.carre(t.page, 700, 900, 60)
        page = t.capturer()
        glisser_a(d.ecoute.suivi, 3, 0, 400)
        self.assertIsNone(d.attendre(0, 0))
        self.assertEqual((len(t.calques), t.actif), (2, 0))
        self.assertLess(t.capturer()[500 * LARGEUR:1800 * LARGEUR].count(0), 20000)      # la page est couverte
        ecrire(d.ecoute.suivi, [(400, 700), (600, 800)])
        t.carre(t.page, 500, 750, 20)
        return t, d, page

    def toucher(self, d, nom):
        x0, y0, x1, y1 = d.ecoute.suivi.cibles[nom]
        toucher(d.ecoute.suivi, (x0 + x1) // 2, (y0 + y1) // 2)

    def test_envoie_la_question_sans_rien_laisser(self):
        t, d, page = self.ouvrir()
        self.assertIsNone(d.attendre(0, 0))                     # il n'a pas encore touché V
        with self.assertRaisesRegex(ErreurTablette, "feuille de questions"):
            d.repondre("Oui")
        self.toucher(d, "oui")
        texte, image = outils.attendre_message(d, 5)
        self.assertEqual((texte, image[:4]), (outils.QUESTION, b"\x89PNG"))
        self.assertEqual((t.capturer(), len(t.calques), d.feuille, d.bulle), (page, 1, None, None))
        self.assertIn("veille", outils.attendre_message(d, 0)[0])       # une seule fois

    def test_abandonne(self):
        t, d, page = self.ouvrir()
        self.toucher(d, "non")
        self.assertIsNone(d.attendre(0, 0))
        self.assertIsNone(d.prendre_question())
        self.assertEqual((t.capturer(), len(t.calques)), (page, 1))

    def test_ne_supprime_rien_si_la_page_a_bouge(self):
        t, d, _ = self.ouvrir()
        t.surimpression = None
        with patch("remarkable_ghost.dialogue.time.monotonic", lambda: d._controle + 1):
            d.fermer_si_demande()
        self.assertEqual((len(t.calques), d.feuille, d.prendre_question()[1]), (2, None, True))

    def test_ne_jette_que_le_calque_temporaire(self):
        t, d, _ = self.ouvrir()
        t.actif = 1                                             # l'utilisateur a changé de calque
        self.toucher(d, "oui")
        with self.assertRaisesRegex(ErreurTablette, "pas été supprimé"):
            d.fermer_si_demande()
        self.assertEqual(len(t.calques), 2)

    def test_rend_le_calque_si_la_page_n_est_plus_la_meme(self):
        t, d, _ = self.ouvrir()
        t.calques[1][:] = b"\xff" * len(t.page)
        self.toucher(d, "oui")
        with self.assertRaisesRegex(ErreurTablette, "annulée"):
            d.fermer_si_demande()
        self.assertEqual(len(t.calques), 2)

    def test_revient_au_calque_de_l_utilisateur(self):
        t, d = brancher(self)
        t.calques.append(bytearray(b"\xff" * len(t.page)))
        t.actif = 1
        d.ouvrir_feuille()
        d.fermer_feuille(envoyer=False)
        self.assertEqual((len(t.calques), t.actif), (2, 1))

    def test_jette_le_calque_si_la_feuille_ne_s_affiche_pas(self):
        t, d = brancher(self)
        with patch.object(bulle, "montrer", side_effect=ErreurTablette("non")):
            d.ouvrir_feuille()
        self.assertEqual((len(t.calques), d.feuille, d.bulle), (1, None, None))


class AnnulerAuLasso(unittest.TestCase):
    def test_quadrillage_redessine_n_est_pas_de_l_encre(self):
        avant, apres = bytearray(b"\xff" * LARGEUR * 200), bytes(b"\xff" * LARGEUR * 200)
        for y in (20, 72, 124):
            avant[y * LARGEUR:(y + 1) * LARGEUR] = b"\xb0" * LARGEUR
        zone = (100, 0, 1300, 200)
        self.assertFalse(aplat_efface(avant, apres, zone))
        for y in range(40, 48):
            avant[y * LARGEUR + 300:y * LARGEUR + 340] = b"\x80" * 40
        self.assertTrue(aplat_efface(avant, apres, zone))

    def test_longue_reponse_effacee_d_un_coup(self):
        t, d = brancher(self)
        t.carre(t.page, 400, 1500, 30)
        depart = bytes(t.page)
        d.repondre("Bonjour")
        d.lire()
        d.repondre("Une assez longue phrase")
        n = len(t.historique)
        self.assertEqual(d.annuler()[:2], ("réponse", True))
        self.assertEqual(len(t.historique), n + 1)              # un seul geste, aucun retour en arrière
        self.assertEqual(d.annuler()[:2], ("réponse", True))    # la précédente n'est plus en haut de la pile : lasso aussi
        self.assertEqual((bytes(t.page), t.bouton), (depart, "stylo"))

    def test_revient_en_arriere_si_de_l_encre_etait_dessous(self):
        for encre in (0, 200):                                  # foncée : vue avant ; claire : vue après
            with self.subTest(encre):
                t, d = brancher(self)
                t.carre(t.page, 460, 560, 20, encre)
                depart = bytes(t.page)
                d.lire()
                d.dessiner([{"forme": "texte", "points": [[150, 290]], "texte": "par dessus tout"}])
                self.assertEqual(d.annuler()[:2], ("dessin", True))
                self.assertEqual(bytes(t.page), depart)
