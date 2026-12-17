"""Travailler sur notre propre calque, sans jamais laisser l'utilisateur ailleurs que sur le sien.

Notre calque est celui qui ne contient que nos traits : y gommer ne peut pas toucher l'écriture de
l'utilisateur. On le retrouve dans le fichier de la page ; s'il n'existe pas, on le crée.

Chaque ligne du menu a une corbeille à droite : on ne touche que les noms.
"""
import time
from contextlib import contextmanager
from typing import NamedTuple

from ..geometrie import LARGEUR
from ..image.encre import NOIR, traits_visibles
from ..image.page_rm import lire_calques
from . import documents
from .barre import CALQUES, BarreOuverte, decalage
from .connexion import ErreurTablette

HAUT, LIGNE = 672, 112                      # haut du menu dans un carnet, hauteur d'une ligne
BORDS = (113, 834)                          # traits verticaux du cadre
NOM, FOND, FLECHE = 260, 128, 492           # colonnes : nom du calque, fond de la ligne, flèche « monter »
OEIL = range(140, 200)
ENREGISTREMENT = 20                         # secondes, au plus, avant que la page soit dans son fichier


class Menu(NamedTuple):
    """Calques de haut en bas, comme à l'écran."""
    nombre: int
    actif: int
    masques: frozenset
    nouveau: int                            # ordonnée de « New layer »


def lire_menu(gris) -> Menu | None:
    """Menu des calques lu sur une capture ; None s'il est fermé ou s'il n'a pas la forme attendue."""
    bas = haut = HAUT + decalage(gris)
    while all(gris[bas * LARGEUR + x] < NOIR for x in BORDS):
        bas += 1
    lignes, reste = divmod(bas - haut, LIGNE)
    if reste or lignes < 2:
        return None
    milieux = [haut + LIGNE // 2 + k * LIGNE for k in range(lignes - 1)]
    noir = [gris[y * LARGEUR + FOND] < NOIR for y in milieux]
    # La flèche « monter » n'est là qu'à partir de deux calques ; le modèle de page n'en a jamais.
    fleches = [all((gris[(y + d) * LARGEUR + FLECHE] < NOIR) != n for d in (-6, 0, 6)) for y, n in zip(milieux, noir)]
    nombre = max(1, sum(fleches))
    if sum(noir) != 1 or noir.index(True) >= nombre or not all(fleches[:nombre]) and nombre > 1:
        return None
    ouverts = [any((gris[(y - 8) * LARGEUR + x] < NOIR) != n for x in OEIL) for y, n in zip(milieux, noir)]
    return Menu(nombre, noir.index(True), frozenset(k for k in range(nombre) if not ouverts[k]), bas - LIGNE // 2)


@contextmanager
def menu_ouvert():
    """(barre, menu des calques), le temps du bloc."""
    with BarreOuverte() as barre:
        bouton = CALQUES[0], CALQUES[1] + decalage(barre.gris)
        if lire_menu(barre.gris) is None:
            barre.toucher(bouton, lambda g: lire_menu(g) is not None)
        try:
            yield barre, lire_menu(barre.gris)
        finally:
            barre.toucher(bouton, lambda g: lire_menu(g) is None)


def _activer(barre, ligne):
    if lire_menu(barre.gris).actif != ligne:
        barre.toucher((NOM, HAUT + decalage(barre.gris) + LIGNE // 2 + ligne * LIGNE), lambda g: (m := lire_menu(g)) and m.actif == ligne)


def defaire_changement(depart: Menu) -> None:
    """Annule l'arrivée sur notre calque, sauf si c'est déjà fait : l'annulation suivante serait à l'utilisateur."""
    with menu_ouvert() as (_, menu):
        fait = (menu.nombre, menu.actif) == (depart.nombre, depart.actif)
    if not fait:
        with BarreOuverte() as barre:
            barre.annuler(1)
        with menu_ouvert() as (barre, menu):
            if menu.nombre == depart.nombre:
                _activer(barre, depart.actif)


class Calques:
    def __init__(self):
        self.oublier()

    def oublier(self):
        self.recent = None                  # (document, nombre de calques, notre ligne, heure)

    @contextmanager
    def le_notre(self, doc, gris, creer=True):
        """Passe sur notre calque le temps du bloc ; donne l'état du menu avant d'y aller.

        `gris` est une capture de la page, barre fermée, pour reconnaître son fichier.
        """
        connus = self._dans_le_fichier(doc, gris) + self._recent(doc)
        retour = None
        try:
            with menu_ouvert() as (barre, depart):
                ligne = next((k for n, k in connus if n == depart.nombre and k != depart.actif), None)
                if ligne in depart.masques:
                    raise ErreurTablette("ton calque est masqué sur cette page : demander à l'utilisateur de rouvrir "
                                         "son œil dans le menu des calques. Rien n'a été fait")
                if ligne is None and not creer:
                    raise ErreurTablette("tu n'as pas de calque sur cette page. Rien n'a été fait")
                if ligne is None:
                    # Le nouveau calque devient actif aussitôt ; il décale ceux qui sont dessous.
                    barre.toucher((NOM, depart.nouveau),
                                  lambda g: (m := lire_menu(g)) and m.nombre == depart.nombre + 1)
                    ligne = lire_menu(barre.gris).actif
                    retour = depart.actif + (ligne <= depart.actif)
                else:
                    retour = depart.actif
                    _activer(barre, ligne)
                nombre = lire_menu(barre.gris).nombre
            yield depart
            self.recent = (doc["id"], nombre, ligne, time.monotonic())
        finally:
            if retour is not None:
                self._revenir(retour)

    @staticmethod
    def _revenir(ligne):
        try:
            with menu_ouvert() as (barre, _):
                _activer(barre, ligne)
        except ErreurTablette as e:
            raise ErreurTablette("impossible de revenir au calque de l'utilisateur : lui demander de le choisir dans "
                                 f"le menu des calques, ligne {ligne + 1}, avant d'écrire ({e})") from e

    def _recent(self, doc):
        """Notre dernier calque, tant que la page peut ne pas être encore enregistrée."""
        if self.recent and self.recent[0] == doc["id"] and time.monotonic() - self.recent[3] < ENREGISTREMENT:
            return [self.recent[1:3]]
        return []

    @staticmethod
    def _dans_le_fichier(doc, gris):
        """[(nombre de calques, ligne)] de nos calques, d'après le fichier de la page affichée."""
        pdf = not documents.est_un_carnet(doc)
        for contenu in documents.pages_recentes(doc):
            calques = lire_calques(contenu)
            if traits_visibles(gris, [t for c in calques if c.visible for t in c.traits], pdf):
                return [(len(calques), k) for k, c in enumerate(calques) if c.de_nous]
        return []
