"""Conversation à l'écran : attendre un message, répondre dans une zone vide.

Le stylet est écouté en direct pour savoir quand l'utilisateur a fini d'écrire ; une capture
montre alors l'écran tel qu'il est, texte imprimé compris.
"""
import time

from . import HAUTEUR, LARGEUR, ecran, tablette
from .alphabet import largeur, texte
from .ecoute import Ecoute
from .page import png_gris
from .stylet import envoyer, images_trait, survol

GAUCHE, DROITE, HAUT, BAS = 180, 1340, 60, 1845
TAILLES = [(45, 95), (32, 64)]              # (hauteur des majuscules, interligne), en pixels
MARGE = 22                                  # vide exigé autour du texte
NOIR = 60                                   # en dessous : encre ou texte ; le quadrillage est plus clair
PAS, DELAI = 5, 0.002                       # vitesse d'écriture


class Dialogue:
    def __init__(self, ecoute=None):
        self.ecoute = ecoute or Ecoute()

    def lire(self):
        """Renvoie (nom du document ouvert, image PNG de l'écran)."""
        self.ecoute.demarrer()
        return self._nom(), png_gris(*ecran.reduire(ecran.capturer()))

    @staticmethod
    def _nom():
        etat = tablette.affichage()
        return tablette.trouver()["visibleName"] if etat.ident or not etat.connu else None

    def attendre(self, delai=120, silence=2.5):
        """Attend que l'utilisateur écrive puis s'arrête ; renvoie l'image de l'écran, ou None."""
        fin = time.monotonic() + delai
        while True:
            self.ecoute.demarrer()
            with self.ecoute.verrou:
                fini = self.ecoute.suivi.message_fini(silence, time.monotonic())
                if fini:
                    self.ecoute.suivi.nouveau = False
            if fini:
                etat = tablette.affichage()
                if not etat.connu or etat.ident:        # sinon : appuis dans la liste des documents
                    return png_gris(*ecran.reduire(ecran.capturer()))
            if time.monotonic() >= fin:
                return None
            time.sleep(0.2)

    def repondre(self, message, carnet=None):
        """Écrit `message` dans une zone vide, de préférence sous le dernier message.

        Renvoie (nom du document, traits sous le dernier message ou non).
        """
        couper(message, TAILLES[0][0])      # refuse un caractère inconnu avant de toucher à la page
        self.ecoute.demarrer()
        doc = tablette.trouver(carnet)
        tablette.exiger_affiche(doc)
        self._attendre_stylet_leve()
        with self.ecoute.verrou:
            bas = self.ecoute.suivi.bas
        place = chercher_place(ecran.capturer(), message, bas)
        if place is None:
            raise tablette.ErreurTablette(
                "pas assez de place vide à l'écran : raccourcir le message, ou demander à l'utilisateur "
                "d'aller sur une page plus vide. Rien n'a été écrit")
        lignes, y, corps, interligne = place
        sortie = [t for i, ligne in enumerate(lignes) for t in texte(ligne, GAUCHE, y + i * interligne, corps)]
        envoyer(survol(*sortie[0][0]) + [i for t in sortie for i in images_trait(t, PAS)], DELAI)
        with self.ecoute.verrou:
            self.ecoute.suivi.bas = y + (len(lignes) - 1) * interligne + corps * 0.3
        return doc["visibleName"], bas is None or y > bas

    def _attendre_stylet_leve(self, limite=15):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            with self.ecoute.verrou:
                if not self.ecoute.suivi.proche:
                    return
            time.sleep(0.2)
        raise tablette.ErreurTablette("le stylet est toujours près de l'écran : demander de le lever")


def chercher_place(gris, message, bas=None):
    """(lignes, ligne de base de la première, hauteur, interligne), ou None si rien ne convient.

    Sous le dernier message d'abord, quitte à écrire plus petit ; sinon la première zone vide.
    """
    for depart in ([bas] if bas is not None else []) + [HAUT]:
        for corps, interligne in TAILLES:
            lignes = couper(message, corps)
            x1 = min(LARGEUR, int(GAUCHE + max(largeur(ligne, corps) for ligne in lignes)) + MARGE)
            hauteur = int(corps + (len(lignes) - 1) * interligne + corps * 0.3) + 2 * MARGE
            vides = 0
            for y in range(max(0, int(depart)), min(BAS, HAUTEUR)):
                occupe = min(gris[y * LARGEUR + GAUCHE - MARGE:y * LARGEUR + x1]) < NOIR
                vides = 0 if occupe else vides + 1
                if vides == hauteur:
                    return lignes, y - hauteur + 1 + MARGE + corps, corps, interligne
    return None


def couper(message, corps):
    """Découpe en lignes qui tiennent dans la largeur de l'écran."""
    lignes = []
    for paragraphe in message.strip().splitlines():
        ligne = ""
        for mot in paragraphe.split():
            essai = f"{ligne} {mot}".strip()
            if ligne and largeur(essai, corps) > DROITE - GAUCHE:
                lignes.append(ligne)
                essai = mot
            if largeur(essai, corps) > DROITE - GAUCHE:
                raise ValueError(f"mot trop long pour une ligne : {mot}")
            ligne = essai
        if ligne:
            lignes.append(ligne)
    if not lignes:
        raise ValueError("message vide")
    return lignes
