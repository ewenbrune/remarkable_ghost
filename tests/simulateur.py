"""Tablette simulée : elle reçoit les vrais évènements du stylet et rend de vraies captures."""
import math
from contextlib import contextmanager
import struct
import time
from unittest.mock import patch

from remarkable_ghost.appareil import barre, bulle, calques, documents, doigts, ecran, selection, stylet
from remarkable_ghost.appareil.ecoute import Ecoute
from remarkable_ghost.appareil.stylet import images_trait
from remarkable_ghost.dialogue import Dialogue
from remarkable_ghost.geometrie import HAUTEUR, LARGEUR, RAYON_GOMME


def page_avec(*bandes):
    """Écran blanc, avec des bandes de texte [y0, y1[."""
    g = bytearray(b"\xff") * (LARGEUR * HAUTEUR)
    for y0, y1 in bandes:
        g[y0 * LARGEUR:y1 * LARGEUR] = bytes(LARGEUR * (y1 - y0))
    return bytes(g)


def ecrire(suivi, points, pression=900, heure=0.0):
    for image in images_trait(points, pression=pression):
        for k in range(7):
            suivi.stylet(*struct.unpack_from("<HHi", image, k * 16 + 8), heure)



def toucher(suivi, x, y, duree=0.1, doigts_poses=1, vers=None):
    """L'utilisateur pose un ou plusieurs doigts, puis les lève, éventuellement ailleurs."""
    for k in range(doigts_poses):
        for e in ((3, 47, k), (3, 57, 5 + k), (3, 53, x + 200 * k), (3, 54, HAUTEUR - 1 - y), (0, 0, 0)):
            suivi.doigt(*e, 10.0)
    for k in range(doigts_poses):
        arrivee = [(3, 53, vers[0]), (3, 54, HAUTEUR - 1 - vers[1]), (0, 0, 0)] if vers else []
        for e in [(3, 47, k), *arrivee, (3, 57, -1), (0, 0, 0)]:
            suivi.doigt(*e, 10.0 + duree)



def glisser_a(suivi, doigts_poses, dx, dy, duree=0.5):
    """L'utilisateur glisse plusieurs doigts ensemble, posés et levés l'un après l'autre."""
    def envoyer(k, *evenements):
        for e in ((3, 47, k), *evenements, (0, 0, 0)):
            suivi.doigt(*e, heure)

    heure = 10.0
    for k in range(doigts_poses):
        envoyer(k, (3, 57, 5 + k), (3, 53, 600 + 150 * k), (3, 54, 900))
    for k in range(doigts_poses):
        envoyer(k, (3, 53, 600 + 150 * k + dx), (3, 54, 900 - dy))
    heure += duree
    for k in range(doigts_poses):
        envoyer(k, (3, 57, -1))


class TabletteSimulee:
    """Page, barre d'outils et annulation, pilotées par les évènements du stylet."""

    def __init__(self, bouton="stylo", pdf=False):
        self.decalage = barre.SANS_TEXTE if pdf else 0
        self.bouton, self.genre, self.ouverte, self.menu = bouton, 1, False, False
        self.reglages = {i: [1, 0] for i in range(9)}
        self.lasso, self.menu_gomme = True, False
        self.calques, self.actif = [bytearray(b"\xff") * (LARGEUR * HAUTEUR)], 0      # de haut en bas
        self.zoom, self.descente, self.sorties = False, 0, {}
        self.descente_max = 10 * HAUTEUR
        self.gestes_perdus = 0              # la tablette en ignore parfois un
        self.survole = self.reserve = False  # stylet près de l'écran ; caché à l'interface
        self.surimpression, self.bulles_ratees = None, 0         # bulle affichée par-dessus la page
        self.masques, self.menu_calques, self.historique, self.encre = set(), False, [], 0

    @property
    def page(self):
        """Encre du calque actif."""
        return self.calques[self.actif]

    def place(self, case, nom=""):
        """Position d'un élément de la barre ; dans un PDF, tout remonte après les stylos."""
        return case[0], case[1] + (0 if nom.startswith("stylo") else self.decalage)

    def noter(self):
        self.historique.append(([bytearray(c) for c in self.calques], self.actif))

    def carre(self, g, x, y, r, valeur=0):
        for ligne in range(max(0, int(y) - r), min(HAUTEUR, int(y) + r + 1)):
            a, b = max(0, int(x) - r), min(LARGEUR, int(x) + r + 1)
            g[ligne * LARGEUR + a:ligne * LARGEUR + b] = bytes([valeur]) * (b - a)

    def cases(self):
        noms, cases = selection.couleurs(selection.TYPES[self.genre])
        return cases[:len(noms)]

    def capturer(self):
        g, vide = bytearray(page_avec()), b"\xff" * LARGEUR
        for c in (c for k, c in enumerate(self.calques) if k not in self.masques):
            for i in range(0, len(g), LARGEUR):
                if (ligne := c[i:i + LARGEUR]) != vide:
                    g[i:i + LARGEUR] = ligne if g[i:i + LARGEUR] == vide else bytes(map(min, ligne, g[i:i + LARGEUR]))
        for k in range(90):
            self.carre(g, 56 + 19 * math.cos(k / 14), 56 + 19 * math.sin(k / 14), 1)
        if self.zoom:
            self.dessiner_etiquette(g)
        if self.ouverte:
            for y in range(112, HAUTEUR):
                g[y * LARGEUR:y * LARGEUR + 112] = b"\xff" * 112
            self.carre(g, *self.place(barre.BOUTONS[self.bouton], self.bouton), 55)
            self.carre(g, *self.place(barre.CALQUES), 12)
            self.carre(g, *self.place(barre.ANNULER), 7)
            if self.menu_calques:
                self.carre(g, *self.place(barre.CALQUES), 55)
                self.carre(g, *self.place(barre.CALQUES), 12, 255)
            if self.bouton == "gomme" and self.lasso:
                self.carre(g, *self.place((38, 486)), 2, 255)
            if self.menu_gomme:
                self.carre(g, *self.place(barre.MODES_GOMME[self.lasso]), 55)
        if self.menu_calques:
            self.dessiner_menu_calques(g)
        if self.menu:
            for y in range(112, 1180):
                g[y * LARGEUR + 112:y * LARGEUR + 512] = b"\xff" * 400
            self.carre(g, *barre.CASES_TYPES[self.genre], 55)
            if self.genre != 2:
                self.carre(g, *selection.CASES_EPAISSEURS[self.reglages[self.genre][0]], 55)
            self.carre(g, *self.cases()[self.reglages[self.genre][1]], 55)
        if self.surimpression:
            dessin, (x0, y0, x1, y1) = self.surimpression
            for k, y in enumerate(range(y0, y1)):
                g[y * LARGEUR + x0:y * LARGEUR + x1] = dessin.gris[k * dessin.largeur:(k + 1) * dessin.largeur]
        return bytes(g)

    @contextmanager
    def recopie(self, programme, dessin, zone):
        """Comme bulle._recopie ; les premières bulles peuvent rater un bout."""
        yield
        if self.bulles_ratees:
            self.bulles_ratees -= 1
            dessin = dessin._replace(gris=dessin.gris[:len(dessin.gris) // 2] + b"\xff" * (len(dessin.gris) // 2))
        self.surimpression = dessin, zone

    @contextmanager
    def stylet_reserve(self, programme):
        self.reserve = True
        yield
        self.reserve = False

    def noirs_affiches(self, zone, adresse=None):
        g, (x0, y0, x1, y1) = self.capturer(), zone
        return [v < 128 for y in range(y0, y1) for v in g[y * LARGEUR + x0:y * LARGEUR + x1]]

    def toucher(self, images, delai=0):
        """Gestes des doigts : deux pour défiler ou zoomer, un sur l'étiquette pour revenir à 1.0x."""
        if self.survole and not self.reserve:
            return                          # la tablette croit à la paume de la main
        if self.gestes_perdus:
            self.gestes_perdus -= 1
            return
        doigt, trajets, self.surimpression = 0, {}, None         # la page sera redessinée
        for image in images:
            for k in range(0, len(image), 16):
                genre, code, valeur = struct.unpack_from("<HHi", image, k + 8)
                if code == doigts.DOIGT:
                    doigt = valeur
                elif code == doigts.X:
                    x = valeur
                elif code == doigts.Y:
                    trajets.setdefault(doigt, []).append((x, HAUTEUR - 1 - valeur))
        if len(trajets) == 1:
            if self.zoom and max(abs(a - b) for a, b in zip(trajets[0][0], (660, 56))) < 40:
                self.zoom = False
                self.defiler(300 if self.descente else 0)       # la tablette ne revient pas toujours au même endroit
            return
        (a, b), (c, d) = ((t[0], t[-1]) for t in trajets.values())
        if abs(math.dist(a, c) - math.dist(b, d)) > 50:
            self.zoom = True
        else:
            self.defiler(a[1] - b[1])

    def defiler(self, distance):
        """Décale l'encre ; ce qui sort par le haut est gardé pour la remontée."""
        distance = min(max(distance, -self.descente), self.descente_max - self.descente)
        self.descente += distance
        for k, c in enumerate(self.calques):
            haut = self.sorties.get(k, b"") + bytes(c)
            vide = page_avec()[:max(0, self.descente + len(c) // LARGEUR - len(haut) // LARGEUR) * LARGEUR]
            haut, i = haut + vide, self.descente * LARGEUR
            self.sorties[k], self.calques[k] = haut[:i], bytearray(haut[i:i + LARGEUR * HAUTEUR])

    def dessiner_etiquette(self, g):
        for y in range(112):
            g[y * LARGEUR + 600:y * LARGEUR + 800] = b"\xff" * 200
        for x in (647, 685):
            for y in (37, 45, 51, 59, 67):
                self.carre(g, x, y, 1)
        for x in range(654, 680):
            self.carre(g, x, 55, 1)

    def dessiner_menu_calques(self, g):
        n, haut = len(self.calques), calques.HAUT + self.decalage
        for y in range(haut, haut + calques.LIGNE * (n + 2)):
            ligne, d = divmod(y - haut, calques.LIGNE)
            actif, debut = ligne == self.actif, y * LARGEUR
            g[debut + 112:debut + 836] = b"\0\0" + (b"\0" if actif else b"\xff") * 720 + b"\0\0"
            encre = b"\xff" if actif else b"\0"
            if ligne < n and n > 1 and 40 <= d <= 72:
                g[debut + calques.FLECHE] = encre[0]
            if ligne < n and d == 48 and ligne not in self.masques:
                g[debut + 160:debut + 176] = encre * 16

    def envoyer(self, images, delai=0):
        etat, trait = {}, []
        for image in images:
            for k in range(7):
                genre, code, valeur = struct.unpack_from("<HHi", image, k * 16 + 8)
                etat[genre, code] = valeur
                if genre == 1 and code in (stylet.POINTE, stylet.GOMME) and valeur:
                    self.bout = code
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
            if pres(self.place(barre.ANNULER)) and self.historique:
                self.calques, self.actif = self.historique.pop()
            if pres(self.place(barre.CALQUES)):
                self.menu_calques = not self.menu_calques
            for nom, case in barre.BOUTONS.items():
                if pres(self.place(case, nom)) and not (nom == "texte" and self.decalage):
                    self.menu = nom == self.bouton == "stylo" and not self.menu
                    self.menu_gomme = nom == self.bouton == "gomme" and not self.menu_gomme
                    self.bouton = nom
        elif appui and self.menu_calques:
            ligne = int(y - calques.HAUT - self.decalage) // calques.LIGNE
            assert 200 < x < 400, "hors du nom : œil, flèches ou corbeille"
            self.noter()
            if ligne < len(self.calques):
                self.actif = ligne
            else:
                assert ligne == len(self.calques) + 1
                self.calques.insert(0, bytearray(page_avec()))
                self.actif = 0
        elif appui and self.menu_gomme:
            self.lasso = pres(self.place(barre.MODES_GOMME[1]))
        elif appui and self.menu:
            for i, case in enumerate(barre.CASES_TYPES):
                if pres(case):
                    self.genre = i
                    return
            for rang, cases in enumerate(([] if self.genre == 2 else selection.CASES_EPAISSEURS, self.cases())):
                for i, case in enumerate(cases):
                    if pres(case):
                        self.reglages[self.genre][rang] = i
        else:
            bout_gomme = self.bout == stylet.GOMME
            gomme = self.bouton == "gomme" or bout_gomme
            avant = bytearray(self.page)
            self.noter()
            if gomme and self.lasso and not bout_gomme:
                for y in range(HAUTEUR):
                    xs = sorted(a + (y - b) * (c - a) / (d - b) for (a, b), (c, d) in zip(trait, trait[1:] + trait[:1])
                                if (b <= y) != (d <= y))
                    for x0, x1 in zip(xs[::2], xs[1::2]):
                        self.page[y * LARGEUR + int(x0):y * LARGEUR + int(x1)] = b"\xff" * (int(x1) - int(x0))
                trait = []
            for p in trait:
                self.carre(self.page, *p, RAYON_GOMME if gomme else 3, 255 if gomme else self.encre)
            if avant == self.page:
                self.historique.pop()


def brancher(test, bouton="stylo", pdf=False):
    """(tablette simulée, dialogue relié à elle), le temps du test."""
    t, d = TabletteSimulee(bouton, pdf), Dialogue(Ecoute())
    d.assistant = True
    for cible, nom, valeur in [(ecran, "capturer", t.capturer), (stylet, "envoyer", t.envoyer),
                               (doigts, "envoyer", t.toucher), (bulle, "_installer", lambda: "programme"),
                               (bulle, "_recopie", t.recopie), (bulle, "_stylet_reserve", t.stylet_reserve),
                               (bulle, "_trouver_affichage", lambda programme, gris: None),
                               (bulle, "_noirs_affiches", t.noirs_affiches),
                               (documents, "est_un_carnet", lambda doc: not pdf), (time, "sleep", lambda s: None),
                               (d.ecoute, "demarrer", lambda: None),
                               (documents, "trouver", lambda c=None: {"id": "d", "visibleName": "T"}),
                               (documents, "affichage", lambda: documents.Affichage(True, "d")),
                               (documents, "pages_recentes", lambda doc: []),
                               (documents, "exiger_affiche", lambda doc: None)]:
        p = patch.object(cible, nom, valeur)
        p.start()
        test.addCleanup(p.stop)
    return t, d
