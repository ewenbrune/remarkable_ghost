"""Barre d'outils de la tablette : lue sur la capture d'écran, touchée avec le stylet simulé.

Positions en pixels d'écran, relevées avec la version 3.29, barre à gauche. L'élément choisi est sur
fond noir : chaque appui est contrôlé ainsi, et rien n'est touché si la barre n'est pas reconnue.
"""
import math
import time
from contextlib import contextmanager

from . import LARGEUR, ecran
from .stylet import envoyer, images_appui
from .tablette import ErreurTablette

NOIR = 60
CERCLE = (56, 56)                           # ouvre et ferme la barre
BOUTONS = {"stylo": (56, 168), "stylo 2": (56, 280), "texte": (56, 392), "gomme": (56, 504), "selection": (56, 616)}
ANNULER = (56, 840)
LARGEUR_BARRE = 116
MODES_GOMME = [(200, 584), (312, 584)]      # simple, lasso ; plus bas, « Erase all strokes » : ne jamais y toucher


def _grille(*lignes):
    return [(x, y) for y in lignes for x in (200, 312, 424)]


TYPES = ["bille", "feutre fin", "surligneur", "crayon", "porte-mine", "calligraphie", "marqueur", "ombrage", "pinceau"]
CASES_TYPES = _grille(248, 360, 472)
EPAISSEURS = ["fin", "moyen", "epais"]
CASES_EPAISSEURS = _grille(698)
CASES_COULEURS = _grille(876, 988, 1100)
COULEURS = ["noir", "gris", "blanc", "bleu", "rouge", "vert", "jaune", "cyan", "magenta"]
COULEURS_OMBRAGE = ["gris", "orange", "magenta", "bleu", "rouge", "vert", "jaune", "cyan"]
COULEURS_SURLIGNEUR = ["jaune", "bleu", "rose", "orange", "vert", "gris"]


def couleurs(genre):
    """(noms, cases) des couleurs proposées pour ce type de stylo."""
    if genre == "surligneur":
        return COULEURS_SURLIGNEUR, _grille(650, 762)
    return (COULEURS_OMBRAGE if genre == "ombrage" else COULEURS), CASES_COULEURS


def _noire(gris, case):
    x, y = case
    return sum(gris[(y + d) * LARGEUR + x - 46] < NOIR for d in range(-40, 41)) > 70


def choisie(gris, cases):
    """Indice de la seule case sur fond noir, ou None."""
    noires = [i for i, case in enumerate(cases) if _noire(gris, case)]
    return noires[0] if len(noires) == 1 else None


def actif(gris):
    """Nom du bouton actif, ou None si la barre est fermée."""
    i = choisie(gris, BOUTONS.values())
    return None if i is None else list(BOUTONS)[i]


def recouvre(x, y):
    """Vrai si la barre ouverte, ou la croix qui ferme le document, occupe ce point."""
    return x < LARGEUR_BARRE or (x > 1290 and y < 110)


def _icone_lasso(gris):
    """Le bouton actif « gomme » montre un cadre pointillé en mode lasso."""
    return any(max(gris[y * LARGEUR + 34:y * LARGEUR + 41]) > 128 for y in range(480, 501))


def cercle_present(gris):
    """Le cercle est là où on l'attend : sinon, un appui laisserait un point sur la page."""
    x, y = CERCLE
    vus = sum(any(gris[round(y + r * math.sin(a)) * LARGEUR + round(x + r * math.cos(a))] < NOIR for r in range(14, 24))
              for a in (math.pi * k / 8 for k in range(16)))
    return vus >= 15


def verifier(genre, epaisseur=None, couleur=None):
    """Refuse un choix impossible avant de toucher à la tablette."""
    if genre == "gomme":
        if epaisseur or couleur:
            raise ValueError("la gomme n'a ni épaisseur ni couleur")
        return
    if genre not in TYPES:
        raise ValueError(f"outil inconnu : {genre!r}")
    if epaisseur and (epaisseur not in EPAISSEURS or genre == "surligneur"):
        raise ValueError(f"épaisseur impossible pour « {genre} » : {epaisseur}")
    if couleur and (couleur not in couleurs(genre)[0] or couleur == "blanc"):
        permises = ", ".join(c for c in couleurs(genre)[0] if c != "blanc")
        raise ValueError(f"couleur impossible pour « {genre} » : {couleur} (choix : {permises})")


class Barre:
    def __init__(self):
        self.oublier()

    def oublier(self):
        self.origine = self.pose = None     # (bouton, type de stylo) de l'utilisateur, puis les nôtres
        self.reglages = {}                  # type -> (épaisseur, couleur) de l'utilisateur

    def choisir(self, genre, epaisseur=None, couleur=None):
        """Sélectionne un outil en retenant celui de l'utilisateur, à remettre avec `restaurer`."""
        verifier(genre, epaisseur, couleur)
        with _Ouverte() as barre:
            depart = actif(barre.gris)
            if genre == "gomme":
                barre.bouton("gomme")
                self.origine = self.origine or (depart, None)
                self.pose = ("gomme", None)
                return
            barre.bouton("stylo")
            avant = barre.menu()
            if self.origine is None or self.origine[1] is None:
                self.origine = ((self.origine or (depart,))[0], avant)
            self.pose = ("stylo", genre)
            barre.case(CASES_TYPES, TYPES.index(genre))
            noms, cases = couleurs(genre)
            self.reglages.setdefault(genre, (None if genre == "surligneur" else choisie(barre.gris, CASES_EPAISSEURS),
                                             choisie(barre.gris, cases)))
            if epaisseur:
                barre.case(CASES_EPAISSEURS, EPAISSEURS.index(epaisseur))
            if couleur:
                barre.case(cases, noms.index(couleur))

    def restaurer(self):
        """Remet l'outil de l'utilisateur, sauf s'il en a changé lui-même entre-temps."""
        if self.origine is None:
            return
        (bouton, type_origine), pose, reglages = self.origine, self.pose, self.reglages
        with _Ouverte() as barre:
            if actif(barre.gris) == pose[0]:
                if type_origine is not None:
                    barre.bouton("stylo")
                    if pose[1] is None or barre.menu() == pose[1]:
                        barre.menu()
                        for genre, (epaisseur, couleur) in reglages.items():
                            barre.case(CASES_TYPES, TYPES.index(genre))
                            if epaisseur is not None:
                                barre.case(CASES_EPAISSEURS, epaisseur)
                            if couleur is not None:
                                barre.case(couleurs(genre)[1], couleur)
                        barre.case(CASES_TYPES, TYPES.index(type_origine))
                        barre.fermer_menu()
                        barre.bouton(bouton)
                else:
                    barre.bouton(bouton)
        self.oublier()

    def revenir_au_stylo(self):
        """Sélectionne le stylo si un autre outil est actif ; dit si l'outil a changé."""
        with _Ouverte() as barre:
            if actif(barre.gris) in ("stylo", "stylo 2"):
                return False
            barre.bouton("stylo")
        self.oublier()
        return True


class _Ouverte:
    """Ouvre la barre si besoin, puis la laisse comme elle était."""

    def __enter__(self):
        self.gris = ecran.capturer()
        self.fermee = actif(self.gris) is None
        if self.fermee:
            if not cercle_present(self.gris):
                raise ErreurTablette("barre d'outils introuvable en haut à gauche de l'écran : rien n'a été touché")
            self.toucher(CERCLE, lambda g: actif(g) is not None)
        return self

    def __exit__(self, genre_erreur, *_):
        try:
            self.fermer_menu()
            if self.fermee and actif(self.gris) is not None:
                self.toucher(CERCLE, lambda g: actif(g) is None)
        except ErreurTablette:
            if genre_erreur is None:
                raise

    def toucher(self, position, obtenu, essais=5):
        """Un seul appui, car un second pourrait tout défaire, puis contrôle à l'écran."""
        envoyer(images_appui(*position))
        for _ in range(essais):
            time.sleep(0.25)
            self.gris = ecran.capturer()
            if obtenu(self.gris):
                return
        raise ErreurTablette("la barre d'outils n'a pas réagi comme prévu : regarder l'écran avec lire_page")

    def bouton(self, nom):
        if actif(self.gris) != nom:
            self.fermer_menu()
            self.toucher(BOUTONS[nom], lambda g: actif(g) == nom)

    def menu(self):
        """Ouvre le menu du stylo, déjà actif ; renvoie le type choisi."""
        if choisie(self.gris, CASES_TYPES) is None:
            self.toucher(BOUTONS["stylo"], lambda g: choisie(g, CASES_TYPES) is not None)
        return TYPES[choisie(self.gris, CASES_TYPES)]

    def fermer_menu(self):
        if actif(self.gris) == "stylo" and choisie(self.gris, CASES_TYPES) is not None:
            self.toucher(BOUTONS["stylo"], lambda g: choisie(g, CASES_TYPES) is None)

    def case(self, cases, i):
        if choisie(self.gris, cases) != i:
            self.toucher(cases[i], lambda g: choisie(g, cases) == i)

    @contextmanager
    def lasso(self):
        """Prend la gomme en mode lasso, puis remet le mode et l'outil de départ."""
        depart, simple = actif(self.gris), False
        self.bouton("gomme")
        try:
            simple = not _icone_lasso(self.gris)
            if simple:
                self._mode_gomme(1)
            yield
        finally:
            self.gris = ecran.capturer()
            if simple:
                self._mode_gomme(0)
            self.bouton(depart)

    def _mode_gomme(self, mode):
        self.toucher(BOUTONS["gomme"], lambda g: choisie(g, MODES_GOMME) is not None)
        self.case(MODES_GOMME, mode)
        self.toucher(BOUTONS["gomme"], lambda g: choisie(g, MODES_GOMME) is None)

    def annuler(self, fois):
        """Appuie `fois` fois sur « annuler »."""
        envoyer([i for _ in range(fois) for i in images_appui(*ANNULER)])
        time.sleep(0.6)
        self.gris = ecran.capturer()


def ouverte():
    return _Ouverte()
