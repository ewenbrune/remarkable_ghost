"""Alphabet, formes et mise en page."""
import math
import unittest

from remarkable_ghost.appareil.stylet import images_trait
from remarkable_ghost.geometrie import RAYON_GOMME
from remarkable_ghost.trace import bulle, formes, mise_en_page
from remarkable_ghost.trace.alphabet import GLYPHES, annotations, texte

from .simulateur import page_avec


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


class Formes(unittest.TestCase):
    def test_toutes_les_formes(self):
        for genre, n in formes.MINIMUM.items():
            with self.subTest(genre):
                traits = formes.tracer_formes([{"forme": genre, "points": [[100, 200], [300, 260], [350, 400]][:n], "texte": "Oui"}])
                for t in traits:
                    images_trait(t)
                with self.assertRaises(ValueError):
                    formes.tracer_formes([{"forme": genre, "points": []}])

    def test_rectangle_a_l_echelle_de_l_ecran(self):
        points = [p for t in formes.tracer_formes([{"forme": "rectangle", "points": [[100, 200], [300, 260]]}]) for p in t]
        self.assertEqual((min(points), max(points)), ((200, 400), (600, 520)))

    def test_rectangle_d_un_seul_trait_lent_aux_coins(self):
        trait, = formes.tracer_formes([{"forme": "rectangle", "points": [[100, 200], [300, 260]]}])
        for coin in [(600, 400), (600, 520), (200, 520)]:
            k = trait.index(coin)
            self.assertLess(math.dist(trait[k - 1], coin), 1)
            self.assertLess(math.dist(coin, trait[k + 1]), 1)
        self.assertGreater(max(map(math.dist, trait, trait[1:])), 4)

    def test_refuse_hors_ecran_bouton_et_trop_long(self):
        for points in ([[100, 100], [800, 100]], [[10, 10], [200, 200]], [[100, 100], [600, 900]] * 60):
            with self.assertRaises(ValueError):
                formes.tracer_formes([{"forme": "ligne", "points": points}])


class Balayage(unittest.TestCase):
    def test_couvre_toute_la_zone(self):
        for zone in ([[100, 100], [200, 160]], [[200, 130], [100, 100]], [[100, 100], [110, 105]]):
            trait = formes.balayage(zone)
            points = [(a[0] + (b[0] - a[0]) * k / 50, a[1] + (b[1] - a[1]) * k / 50)
                      for a, b in zip(trait, trait[1:]) for k in range(51)]
            (x0, x1), (y0, y1) = (sorted(2 * p[k] for p in zone) for k in (0, 1))
            for x in range(x0, x1 + 1, 5):
                for y in range(y0, y1 + 1, 5):
                    self.assertLess(min(math.dist((x, y), p) for p in points), RAYON_GOMME)

    def test_laisse_les_grandes_zones_et_les_contours_au_lasso(self):
        self.assertIsNone(formes.balayage([[70, 100], [600, 800]]))
        self.assertIsNone(formes.balayage([[100, 100], [200, 100], [100, 200]]))


class MiseEnPage(unittest.TestCase):
    def test_place_sous_le_message_sans_toucher_au_texte(self):
        g = page_avec((300, 400), (500, 900))
        lignes, y, corps, _ = mise_en_page.chercher_place(g, "Oui", bas=400)
        self.assertEqual((lignes, corps), (["Oui"], 45))
        self.assertGreater(y - corps, 900)

    def test_message_mal_situe_repond_sous_tout_le_reste(self):
        y = mise_en_page.chercher_place(page_avec((300, 400), (700, 800)), "Oui")[1]
        self.assertGreater(y, 800)

    def test_ecrit_plus_petit_ou_ailleurs_si_la_place_manque(self):
        self.assertEqual(mise_en_page.chercher_place(page_avec((0, 1750)), "Oui", bas=1750)[2], 32)
        self.assertLess(mise_en_page.chercher_place(page_avec((1000, 1872)), "Oui", bas=1800, partout=True)[1], 1000)
        self.assertIsNone(mise_en_page.chercher_place(page_avec((1000, 1872)), "Oui", bas=1800))
        self.assertIsNone(mise_en_page.chercher_place(page_avec((0, 1872)), "Oui"))

    def test_coupe_les_lignes(self):
        lignes = mise_en_page.couper("un mot " * 30 + "\nfin", 45)
        self.assertGreater(len(lignes), 2)
        self.assertEqual(lignes[-1], "fin")

    def test_fleche_devant_la_reponse(self):
        g = page_avec((300, 400), (700, 800))
        ys = [y for t in mise_en_page.fleche(g) for _, y in t]
        attendu = mise_en_page.chercher_place(g, "Oui").y
        self.assertTrue(attendu - 45 < min(ys) and max(ys) <= attendu)
        self.assertEqual(mise_en_page.fleche(page_avec((0, 1872))), [])


class Bulle(unittest.TestCase):
    def test_tient_dans_son_cadre(self):
        petite, grande = bulle.composer("Oui"), bulle.composer("une phrase assez longue pour prendre " * 3)
        self.assertLess(petite.hauteur, grande.hauteur)
        for b in (petite, grande):
            self.assertEqual(len(b.gris), b.largeur * b.hauteur)
            self.assertLessEqual(b.hauteur, bulle.HAUTEUR_MAX)
            for y in range(bulle.CROIX + bulle.BORD, b.hauteur - bulle.BORD):         # rien ne touche le bord
                ligne = b.gris[y * b.largeur:(y + 1) * b.largeur]
                self.assertEqual(set(ligne[bulle.BORD:12] + ligne[-12:-bulle.BORD]), {255})
        croix = [[b.gris[(y + 1) * b.largeur - bulle.CROIX:(y + 1) * b.largeur] for y in range(bulle.CROIX)] for b in (petite, grande)]
        self.assertEqual(*croix)                                        # le texte ne la touche pas
        with self.assertRaisesRegex(ValueError, "trop long"):
            bulle.composer("une phrase assez longue pour prendre " * 20)

    def test_boutons_d_une_question(self):
        b = bulle.composer("une phrase assez longue pour prendre " * 3, question=True)
        self.assertLessEqual(b.hauteur, bulle.HAUTEUR_MAX)
        oui, non = (bulle.cibles_a_l_ecran(b, (0, 0))[nom] for nom in ("oui", "non"))
        self.assertLess(oui[2], non[0])                                 # jamais les deux à la fois
        dessus = b.gris[(oui[1] - 2) * b.largeur + 8:(oui[1] - 1) * b.largeur - 8]
        self.assertEqual(set(dessus), {255})                            # le texte s'arrête avant
        with self.assertRaisesRegex(ValueError, "5 au plus"):
            bulle.composer("une phrase assez longue pour prendre " * 8, question=True)

    def test_prefere_une_marge_vide_au_texte(self):
        page = page_avec(*((y, y + 20) for y in range(120, 1700, 40)))
        b, (x, y) = bulle.choisir("une phrase assez longue pour prendre " * 3, page, bas=400)
        self.assertEqual(b.largeur, bulle.LARGEURS[1])
        self.assertTrue(1690 <= y and y + b.hauteur <= bulle.BAS, (y, b.hauteur))
        with self.assertRaisesRegex(ValueError, "trop long"):
            bulle.choisir("une phrase assez longue pour prendre " * 40, page)
