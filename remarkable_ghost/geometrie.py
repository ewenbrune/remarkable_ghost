"""Dimensions et zones de l'écran, en pixels, origine en haut à gauche. Seule source de ces valeurs."""

LARGEUR, HAUTEUR = 1404, 1872
ECHELLE = 2             # les images montrées à Claude sont réduites d'autant
PAS = 5                 # entre deux positions du stylet, à la vitesse d'écriture
RAYON_GOMME = 29        # bande effacée de chaque côté du bout gomme, mesurée

LARGEUR_BARRE = 116     # barre d'outils, à gauche quand elle est ouverte
COIN = 90               # carré du bouton rond qui ouvre la barre, en haut à gauche
CROIX = (1290, 110)     # barre ouverte, la croix qui ferme le document est à droite et au-dessus de ce point


def sous_la_barre(trait) -> bool:
    """Vrai si un point du trait tombe sur la barre ouverte ou sur la croix."""
    return any(x < LARGEUR_BARRE or (x > CROIX[0] and y < CROIX[1]) for x, y in trait)
