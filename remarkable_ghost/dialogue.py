"""Conversation sur la page affichée : attendre un message, répondre en dessous.

La tablette n'indique ni son défilement, ni sûrement la page affichée. Avant d'écrire, on
trace donc deux petits repères dans la marge, on relit la page pour voir où ils
sont arrivés, puis on les efface.
"""
import time
from collections import Counter

from . import HAUTEUR, LARGEUR, tablette
from .alphabet import largeur, texte
from .page import GOMMES, lire_traits, png
from .stylet import envoyer, images_trait, survol

REPERES = [(1385, 700), (1385, 1200)]       # marge droite, loin des boutons de la tablette
GAUCHE, DROITE, HAUT, BAS = 240, 1340, 150, 1830
CORPS, INTERLIGNE, ECART = 45, 95, 110      # pixels d'écran


class Dialogue:
    def __init__(self):
        self.vues = {}                      # document -> (chemin de page, traits déjà vus)

    # --- Lecture ---

    @staticmethod
    def _traits(chemin):
        return lire_traits(tablette.contenu(chemin))[0] if chemin else []

    def _retenir(self, doc, chemin):
        """Lit la page et la note comme vue."""
        recente = tablette.page_recente(doc)[:2]
        traits = self._traits(chemin)
        self.vues[doc["id"]] = (chemin, traits, recente)
        return traits

    def lire(self, carnet=None):
        """Renvoie (nom du carnet, image PNG) de la page affichée."""
        doc = tablette.trouver(carnet)
        return doc["visibleName"], png(self._retenir(doc, tablette.page_affichee(doc)))[0]

    def attendre(self, carnet=None, delai=120, silence=5):
        """Attend de nouveaux traits, puis `silence` secondes sans changement.

        Sans nom de carnet, suit celui qui est à l'écran, même s'il change pendant l'attente.
        Renvoie (nom, image recadrée sur la nouveauté), ou (nom, None) si rien n'arrive.
        """
        fin = time.monotonic() + delai
        doc = tablette.trouver(carnet)
        while True:
            if doc["id"] not in self.vues:
                self._retenir(doc, tablette.page_affichee(doc))
            page_vue, deja, recente = self.vues[doc["id"]]
            chemin, date, age = tablette.page_recente(doc)
            if (chemin, date) != recente and age >= silence:
                avant = deja if chemin == page_vue else []
                traits = self._retenir(doc, chemin)
                ys = [y for o, t in nouveaux_traits(avant, traits) if o not in GOMMES for _, y in t]
                if ys:
                    return doc["visibleName"], png(traits, cadre=(min(ys) - 250, max(ys) + 60))[0]
            if time.monotonic() >= fin:
                return doc["visibleName"], None
            time.sleep(1.5)
            if carnet is None:
                doc = tablette.trouver()

    # --- Écriture ---

    def repondre(self, message, carnet=None):
        """Écrit `message` sous le dernier trait de la page affichée ; renvoie (nom, image)."""
        lignes = couper(message)
        for ligne in lignes:                # refuse un caractère inconnu avant de toucher à la page
            texte(ligne, 0, 0, CORPS)
        doc = tablette.trouver(carnet)
        tablette.exiger_affiche(doc)
        chemin, traits, echelle, dx, dy = self._reperer(doc)
        try:
            bas = max((y for _, t in traits for _, y in t), default=None)
            y = HAUT if bas is None else max(HAUT, (bas - dy) / echelle + ECART)
            if y + (len(lignes) - 1) * INTERLIGNE > BAS:
                raise tablette.ErreurTablette(
                    f"pas assez de place à l'écran pour {len(lignes)} ligne(s) sous le dernier texte : "
                    "demander de faire défiler la page vers le bas, ou raccourcir le message")
        finally:
            self._effacer_reperes(traits, echelle, dx, dy)
        sortie = [t for i, ligne in enumerate(lignes)
                  for t in texte(ligne, GAUCHE, y + i * INTERLIGNE, CORPS)]
        _, avant, _ = tablette.page_recente(doc)
        envoyer(survol(*sortie[0][0]) + [    # on vient de gommer : annoncer le stylet
            i for t in sortie for i in images_trait(t)])
        self._attendre_enregistrement(doc, (chemin, avant), stable=3)
        traits = self._retenir(doc, chemin)
        haut = y * echelle + dy
        return doc["visibleName"], png(traits, cadre=(haut - 300, haut + len(lignes) * INTERLIGNE + 60))[0]

    def _reperer(self, doc):
        """Renvoie (page affichée, ses traits sans les repères, échelle, dx, dy).

        Position dans la page = position à l'écran × échelle + (dx, dy).
        """
        chemin0, avant, _ = tablette.page_recente(doc)
        traits0 = self._traits(chemin0)
        envoyer([i for x, y in REPERES for i in images_trait([(x, y), (x + 2, y)])])
        limite = time.monotonic() + 45
        while time.monotonic() < limite:
            time.sleep(1)
            chemin, date, _ = tablette.page_recente(doc)
            if (chemin, date) == (chemin0, avant):
                continue
            avant = date
            traits = self._traits(chemin)
            trouve = chercher_reperes(nouveaux_traits(traits0 if chemin == chemin0 else [], traits))
            if trouve:
                a, b, echelle, dx, dy = trouve
                return chemin, [t for t in traits if t not in (a, b) and t[0] not in GOMMES], echelle, dx, dy
        raise tablette.ErreurTablette(
            "repères introuvables : la page du carnet n'est sans doute pas affichée. Rien n'a été écrit, "
            "mais deux points ont pu être tracés ou touchés dans la marge droite de l'écran")

    @staticmethod
    def _effacer_reperes(traits, echelle, dx, dy):
        """Gomme les repères, sauf si un autre trait passe tout près."""
        for x, y in REPERES:
            px, py = x * echelle + dx, y * echelle + dy
            if not any(abs(qx - px) < 40 and abs(qy - py) < 40 for _, t in traits for qx, qy in t):
                envoyer(images_trait([(x - 8, y), (x + 10, y)], gomme=True))

    @staticmethod
    def _attendre_enregistrement(doc, avant, stable, limite=45):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            time.sleep(1)
            chemin, date, age = tablette.page_recente(doc)
            if (chemin, date) != avant and age >= stable:
                return


def nouveaux_traits(avant, apres):
    """Traits ajoutés ; un doublon exact d'un trait déjà là compte comme nouveau."""
    connus = Counter((o, tuple(t)) for o, t in avant)
    nouveaux = []
    for o, t in apres:
        if connus[o, tuple(t)]:
            connus[o, tuple(t)] -= 1
        else:
            nouveaux.append((o, t))
    return nouveaux


def chercher_reperes(traits):
    """Cherche deux traits minuscules, l'un sous l'autre ; les plus récents d'abord."""
    def petit(t):
        xs, ys = zip(*t[1])
        return max(xs) - min(xs) < 12 and max(ys) - min(ys) < 12

    candidats = [t for t in traits if t[0] not in GOMMES and t[1] and petit(t)]
    (x0, y0), (_, y1) = REPERES
    for a, b in reversed(list(zip(candidats, candidats[1:]))):
        (ax, ay), (bx, by) = a[1][0], b[1][0]
        echelle = (by - ay) / (y1 - y0)
        if abs(bx - ax) < 8 and 0.2 < echelle < 5:
            return a, b, echelle, ax - x0 * echelle, ay - y0 * echelle
    return None


def couper(message):
    """Découpe en lignes qui tiennent dans la largeur de l'écran."""
    lignes = []
    for paragraphe in message.strip().splitlines():
        ligne = ""
        for mot in paragraphe.split():
            essai = f"{ligne} {mot}".strip()
            if ligne and largeur(essai, CORPS) > DROITE - GAUCHE:
                lignes.append(ligne)
                essai = mot
            if largeur(essai, CORPS) > DROITE - GAUCHE:
                raise ValueError(f"mot trop long pour une ligne : {mot}")
            ligne = essai
        if ligne:
            lignes.append(ligne)
    if not lignes:
        raise ValueError("message vide")
    return lignes
