"""Choix du stylo, de son épaisseur et de sa couleur dans la barre d'outils."""
from .barre import CASES_TYPES, BarreOuverte, actif, choisie, grille

TYPES = ["bille", "feutre fin", "surligneur", "crayon", "porte-mine", "calligraphie", "marqueur", "ombrage", "pinceau"]
EPAISSEURS = ["fin", "moyen", "epais"]
CASES_EPAISSEURS = grille(698)
CASES_COULEURS = grille(876, 988, 1100)
COULEURS = ["noir", "gris", "blanc", "bleu", "rouge", "vert", "jaune", "cyan", "magenta"]
COULEURS_OMBRAGE = ["gris", "orange", "magenta", "bleu", "rouge", "vert", "jaune", "cyan"]
COULEURS_SURLIGNEUR = ["jaune", "bleu", "rose", "orange", "vert", "gris"]
# Pas de blanc : le contrôle à l'écran ne verrait pas le trait.
COULEURS_PERMISES = sorted({*COULEURS, *COULEURS_OMBRAGE, *COULEURS_SURLIGNEUR} - {"blanc"})


def couleurs(genre):
    """(noms, cases) des couleurs proposées pour ce type de stylo."""
    if genre == "surligneur":
        return COULEURS_SURLIGNEUR, grille(650, 762)
    return (COULEURS_OMBRAGE if genre == "ombrage" else COULEURS), CASES_COULEURS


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


class Selection:
    """Change d'outil en se souvenant de celui de l'utilisateur, pour le lui rendre."""

    def __init__(self):
        self.oublier()

    def oublier(self):
        self.origine = self.pose = None     # (bouton, type de stylo) de l'utilisateur, puis les nôtres
        self.reglages = {}                  # type -> (épaisseur, couleur) de l'utilisateur

    def choisir(self, genre, epaisseur=None, couleur=None):
        """Sélectionne un outil en retenant celui de l'utilisateur, à remettre avec `restaurer`."""
        verifier(genre, epaisseur, couleur)
        with BarreOuverte() as barre:
            depart = actif(barre.gris)
            if genre == "gomme":
                barre.bouton("gomme")
                self.origine = self.origine or (depart, None)
                self.pose = ("gomme", None)
                return
            barre.bouton("stylo")
            avant = TYPES[barre.menu()]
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
        bouton, genre = self.origine
        with BarreOuverte() as barre:
            if self._intacte(barre):
                if genre is not None:
                    self._remettre_stylo(barre, genre)
                barre.bouton(bouton)
        self.oublier()

    def _intacte(self, barre):
        """Vrai si l'outil choisi est encore celui que nous avons posé."""
        bouton, genre = self.pose
        return actif(barre.gris) == bouton and (genre is None or TYPES[barre.menu()] == genre)

    def _remettre_stylo(self, barre, genre):
        barre.bouton("stylo")
        barre.menu()
        for modifie, (epaisseur, couleur) in self.reglages.items():
            barre.case(CASES_TYPES, TYPES.index(modifie))
            if epaisseur is not None:
                barre.case(CASES_EPAISSEURS, epaisseur)
            if couleur is not None:
                barre.case(couleurs(modifie)[1], couleur)
        barre.case(CASES_TYPES, TYPES.index(genre))

    def revenir_au_stylo(self):
        """Sélectionne le stylo si un autre outil est actif ; dit si l'outil a changé."""
        with BarreOuverte() as barre:
            if actif(barre.gris) in ("stylo", "stylo 2"):
                return False
            barre.bouton("stylo")
        self.oublier()
        return True
