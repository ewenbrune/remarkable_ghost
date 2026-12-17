"""Nos dernières actions sur la page, pour pouvoir les annuler sans toucher aux gestes de l'utilisateur."""
from dataclasses import dataclass
from typing import Any, Sequence

from .appareil.barre import BarreOuverte
from .appareil.calques import Menu, defaire_changement
from .image.encre import ECART, assombri, identiques

GARDEES = 5


@dataclass
class Action:
    nom: str
    avant: bytes                        # captures avant et après
    apres: bytes
    traits: int                         # annulations nécessaires, au plus
    gestes: Any                         # ecoute.gestes() au moment de l'action
    bas: float | None                   # ecoute.bas avant l'action
    premier: list | None = None         # premier trait, tracé dans le vide ; None pour un effacement
    effaces: Sequence[int] = ()         # pixels dont l'encre est partie
    calque: Menu | None = None          # état des calques avant de passer sur le nôtre, sinon None

    def defaite(self, gris) -> bool:
        """Vrai si la page est revenue à son état d'avant."""
        if self.premier is None:
            return sum(gris[i] - self.avant[i] <= ECART for i in self.effaces) > 0.8 * len(self.effaces)
        return identiques(self.avant, gris) or not assombri(self.avant, gris, self.premier)

    def annuler(self) -> None:
        """Annule par la barre d'outils.

        Un changement de calque compte aussi pour une annulation : le retour, puis, à la fin, l'arrivée.
        """
        with BarreOuverte() as barre:
            if self.calque:
                barre.annuler(1)
            self._annuler_traits(barre)
        if self.calque:
            defaire_changement(self.calque)

    def _annuler_traits(self, barre):
        """Annule du plus récent au plus ancien : tant que notre premier trait est là, la prochaine est à nous.

        Moitié par moitié, au cas où la tablette aurait compté moins de traits que nous.
        """
        reste = self.traits
        while reste and (self.premier is None or not self.defaite(barre.gris)):
            fois = 1 if self.premier is None else max(1, reste // 2)
            barre.annuler(fois)
            reste -= fois


class Historique:
    def __init__(self):
        self.actions: list[Action] = []

    def ajouter(self, action: Action) -> None:
        """Oublie les actions que l'utilisateur a recouvertes d'un geste."""
        self.actions = [a for a in self.actions if a.gestes == action.gestes][1 - GARDEES:] + [action]

    def derniere(self, gestes) -> Action | None:
        """Dernière action annulable ; None si l'utilisateur a fait un geste depuis."""
        if self.actions and self.actions[-1].gestes != gestes:
            self.actions.clear()
        return self.actions[-1] if self.actions else None

    def retirer(self) -> None:
        self.actions.pop()
