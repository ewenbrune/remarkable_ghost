"""Conversation à l'écran : attendre un message, répondre dans une zone vide.

Le stylet est écouté en direct pour savoir quand l'utilisateur a fini d'écrire ; une capture
montre alors l'écran tel qu'il est, texte imprimé compris.
"""
import time

from . import HAUTEUR, LARGEUR, ecran, tablette
from .alphabet import largeur, texte
from .dessin import tracer_formes
from .ecoute import Ecoute
from .page import png_gris
from .stylet import envoyer, images_trait, survol

GAUCHE, DROITE, HAUT, BAS = 180, 1340, 60, 1845
TAILLES = [(45, 95), (32, 64)]              # (hauteur des majuscules, interligne), en pixels
SIGNE, GAUCHE_SIGNE = "→", 112            # « message lu », dans la marge, devant la future réponse
REPONSE_TYPE = "une réponse de longueur moyenne"
MARGE = 22                                  # vide exigé autour du texte
NOIR = 60                                   # en dessous : encre ou texte ; le quadrillage est plus clair
PAS, DELAI = 5, 0.002                       # vitesse d'écriture


class Dialogue:
    def __init__(self, ecoute=None):
        self.ecoute = ecoute or Ecoute()
        self.vu = None                      # dernier écran montré à Claude

    def _montrer(self, gris):
        self.vu = gris
        return png_gris(*ecran.reduire(gris))

    def lire(self):
        """Renvoie (nom du document ouvert, image PNG de l'écran)."""
        self.ecoute.demarrer()
        return self._nom(), self._montrer(ecran.capturer())

    @staticmethod
    def _nom():
        etat = tablette.affichage()
        return tablette.trouver()["visibleName"] if etat.ident or not etat.connu else None

    def attendre(self, delai=120, silence=2.5):
        """Attend que l'utilisateur écrive puis s'arrête ; renvoie l'image de l'écran, ou None.

        Une flèche dans la marge lui montre aussitôt que son message est lu.
        """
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
                    gris = ecran.capturer()
                    self._signaler(gris)
                    return self._montrer(gris)
            if time.monotonic() >= fin:
                return None
            time.sleep(0.2)

    def _signaler(self, gris):
        """Trace la flèche devant l'endroit où la réponse commencera, si la marge y est libre."""
        with self.ecoute.verrou:
            bas, proche = self.ecoute.suivi.bas, self.ecoute.suivi.proche
        place = None if proche else chercher_place(gris, REPONSE_TYPE, bas)
        if place:
            _, y, corps, _ = place
            if not any(_occupe(gris, ligne, GAUCHE_SIGNE - 10, GAUCHE - MARGE) for ligne in range(y - corps, y)):
                self._tracer(texte(SIGNE, GAUCHE_SIGNE, y, corps))

    @staticmethod
    def _tracer(traits):
        envoyer(survol(*traits[0][0]) + [i for t in traits for i in images_trait(t, PAS)], DELAI)

    def repondre(self, message, carnet=None):
        """Écrit `message` dans une zone vide, de préférence sous le dernier message.

        Renvoie (nom du document, traits sous le dernier message ou non).
        """
        couper(message, TAILLES[0][0])      # refuse un caractère inconnu avant de toucher à la page
        doc = self._preparer(carnet)
        with self.ecoute.verrou:
            bas = self.ecoute.suivi.bas
        place = chercher_place(ecran.capturer(), message, bas)      # zone vide : rien à y gommer
        if place is None:
            raise tablette.ErreurTablette(
                "pas assez de place vide à l'écran : raccourcir le message, ou demander à l'utilisateur "
                "d'aller sur une page plus vide. Rien n'a été écrit")
        lignes, y, corps, interligne = place
        sortie = [t for i, ligne in enumerate(lignes) for t in texte(ligne, GAUCHE, y + i * interligne, corps)]
        self._tracer(sortie)
        self._verifier_encre(sortie[0])
        with self.ecoute.verrou:
            self.ecoute.suivi.bas = y + (len(lignes) - 1) * interligne + corps * 0.3
        return doc["visibleName"], bas is None or y > bas

    def dessiner(self, formes, carnet=None):
        """Trace des formes placées d'après la dernière image ; renvoie (nom, image du résultat)."""
        traits = tracer_formes(formes)
        doc = self._preparer(carnet)
        gris = ecran.capturer()
        if self.vu is None or page_changee(self.vu, gris):
            raise tablette.ErreurTablette(
                "l'écran a changé depuis la dernière image, les positions seraient fausses : "
                "rappeler lire_page, puis dessiner. Rien n'a été tracé")
        # Si la gomme est sélectionnée, dessiner effacerait la page : essayer d'abord dans le vide.
        essai = next((t for t in traits if not _encre(gris, t)), None)
        if essai is None:
            raise tablette.ErreurTablette(
                "toutes les formes passent sur du texte, impossible de vérifier d'abord que le stylet écrit : "
                "ajouter une forme qui commence dans une zone vide. Rien n'a été tracé")
        self._tracer([essai])
        self._verifier_encre(essai)
        traits.remove(essai)
        if traits:
            self._tracer(traits)
        time.sleep(1)                       # le temps que la tablette affiche les derniers traits
        return doc["visibleName"], self._montrer(ecran.capturer())

    @staticmethod
    def _verifier_encre(trait, essais=4):
        """Contrôle à l'écran que le trait a bien laissé de l'encre."""
        for _ in range(essais):
            time.sleep(0.4)
            if _encre(ecran.capturer(), trait):
                return
        raise tablette.ErreurTablette(
            "le trait n'apparaît pas à l'écran : un autre outil que le stylet est sans doute sélectionné (gomme, "
            "sélection) ou un menu est ouvert. Demander à l'utilisateur de choisir un stylo. Rien n'est écrit")

    def _preparer(self, carnet):
        """Vérifie que le bon document est à l'écran et que le stylet est levé."""
        self.ecoute.demarrer()
        doc = tablette.trouver(carnet)
        tablette.exiger_affiche(doc)
        self._attendre_stylet_leve()
        return doc

    def _attendre_stylet_leve(self, limite=15):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            with self.ecoute.verrou:
                if not self.ecoute.suivi.proche:
                    return
            time.sleep(0.2)
        raise tablette.ErreurTablette("le stylet est toujours près de l'écran : demander de le lever")


def page_changee(avant, apres, pas=7):
    """Vrai si l'encre vue avant n'est plus en place : page tournée, défilée ou zoomée.

    Des traits ajoutés depuis ne comptent pas.
    """
    encre = [i for i in range(0, len(avant), pas) if avant[i] < NOIR]
    return sum(apres[i] >= NOIR for i in encre) > 0.2 * len(encre)


def _encre(gris, trait, rayon=4):
    """Vrai s'il y a de l'encre sur le trait ou tout près."""
    for (ax, ay), (bx, by) in zip(trait, trait[1:]):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) / 4))
        for k in range(n + 1):
            x, y = int(ax + (bx - ax) * k / n), int(ay + (by - ay) * k / n)
            x0, x1 = max(0, x - rayon), min(LARGEUR, x + rayon + 1)
            for ligne in range(max(0, y - rayon), min(HAUTEUR, y + rayon + 1)):
                if x0 < x1 and _occupe(gris, ligne, x0, x1):
                    return True
    return False


def _occupe(gris, y, x0, x1):
    return min(gris[y * LARGEUR + x0:y * LARGEUR + x1]) < NOIR


def chercher_place(gris, message, bas=None):
    """(lignes, ligne de base de la première, hauteur, interligne), ou None si rien ne convient.

    Sous le dernier message d'abord (ou, s'il n'est pas connu, sous tout ce qui est à l'écran),
    quitte à écrire plus petit ; sinon la première zone vide.
    """
    if bas is None:
        bas = next((y for y in range(BAS, HAUT, -1) if _occupe(gris, y, GAUCHE - MARGE, DROITE)), HAUT)
    for depart in (bas, HAUT):
        for corps, interligne in TAILLES:
            lignes = couper(message, corps)
            x1 = min(LARGEUR, int(GAUCHE + max(largeur(ligne, corps) for ligne in lignes)) + MARGE)
            hauteur = int(corps + (len(lignes) - 1) * interligne + corps * 0.3) + 2 * MARGE
            vides = 0
            for y in range(max(0, int(depart)), min(BAS, HAUTEUR)):
                vides = 0 if _occupe(gris, y, GAUCHE - MARGE, x1) else vides + 1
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
