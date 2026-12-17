"""Conversation à l'écran : lire, attendre un message, répondre, dessiner, gommer, annuler.

Le stylet est écouté en direct pour savoir quand l'utilisateur a fini d'écrire ; une capture montre alors
l'écran tel qu'il est, texte imprimé compris. Règle commune : vérifier avant d'agir, contrôler après.
"""
import time
from contextlib import contextmanager

from .appareil import documents, ecran, selection, stylet
from .appareil.barre import BarreOuverte, actif
from .appareil.calques import Calques
from .appareil.connexion import ErreurTablette
from .appareil.ecoute import Ecoute
from .geometrie import RAYON_GOMME, sous_la_barre
from .historique import Action, Historique
from .image.encre import PAGE, assombri, boite, encre_autour, page_changee, pixels_effaces, touche_encre
from .image.png import miniature
from .trace import mise_en_page
from .trace.formes import balayage, contour, tracer_formes


class Dialogue:
    def __init__(self, ecoute=None):
        self.ecoute = ecoute or Ecoute()
        self.selection = selection.Selection()
        self.calques = Calques()
        self.historique = Historique()
        self.vu = None                      # dernière capture montrée à Claude

    # --- Lire

    def lire(self):
        """Renvoie (nom du document ouvert ou None, image PNG de l'écran)."""
        self.ecoute.demarrer()
        return documents.nom_affiche(), self._montrer(ecran.capturer())

    def attendre(self, delai=120, silence=2.5):
        """Attend que l'utilisateur écrive puis s'arrête ; renvoie l'image de l'écran, ou None.

        Une flèche dans la marge lui montre aussitôt que son message est lu.
        """
        self.rendre_outil()
        fin = time.monotonic() + delai
        while True:
            self.ecoute.demarrer()
            # Sans document ouvert, ce sont des appuis dans la liste des documents.
            if self.ecoute.prendre_message(silence) and documents.un_document_est_affiche():
                gris = ecran.capturer()
                self._signaler(gris)
                return self._montrer(gris)
            if time.monotonic() >= fin:
                return None
            time.sleep(0.2)

    # --- Agir sur la page

    def repondre(self, message, carnet=None, mon_calque=False):
        """Écrit `message` dans une zone vide, de préférence sous le dernier message.

        Renvoie (nom du document, écrit sous le dernier message ou non).
        """
        mise_en_page.verifier(message)
        doc = self._preparer(carnet)
        bas, avant = self.ecoute.bas, ecran.capturer()
        place = mise_en_page.chercher_place(avant, message, bas)
        if place is None:
            raise ErreurTablette(
                "pas assez de place vide à l'écran : raccourcir le message, ou demander à l'utilisateur "
                "d'aller sur une page plus vide. Rien n'a été écrit")
        traits = place.traits()
        with self._sur_calque(mon_calque, doc, avant):
            apres = self._ecrire(avant, traits)
            self._noter("réponse", avant, apres, len(traits), premier=traits[0])
            self.ecoute.bas = place.bas
        return doc["visibleName"], bas is None or place.y > bas

    def dessiner(self, formes, carnet=None, mon_calque=False):
        """Trace des formes placées d'après la dernière image ; renvoie (nom, image du résultat)."""
        traits = tracer_formes(formes)
        doc = self._preparer(carnet)
        avant = self._page_inchangee()
        if actif(avant) and any(map(sous_la_barre, traits)):
            raise ErreurTablette("la barre d'outils est ouverte : dessiner à droite de x = 60 et loin de la croix. "
                                 "Rien n'a été tracé")
        # Si la gomme est sélectionnée, dessiner effacerait la page : essayer d'abord dans le vide.
        essai = next((t for t in traits if not touche_encre(avant, t)), None)
        if essai is None:
            raise ErreurTablette(
                "toutes les formes passent sur du texte, impossible de vérifier d'abord que le stylet écrit : "
                "ajouter une forme qui commence dans une zone vide. Rien n'a été tracé")
        with self._sur_calque(mon_calque, doc, avant):
            action = self._noter("dessin", avant, self._ecrire(avant, [essai]), len(traits), premier=essai)
            traits.remove(essai)
            if traits:
                stylet.tracer(traits)
            time.sleep(1)                   # le temps que la tablette affiche les derniers traits
            action.apres = ecran.capturer()
        return doc["visibleName"], self._montrer(action.apres)

    def gommer(self, zones, carnet=None, mon_calque=False):
        """Efface des zones placées d'après la dernière image ; renvoie (nom, image du résultat).

        La tablette n'efface que sur le calque actif : celui de l'utilisateur, ou le nôtre.
        """
        contours = [contour(z) for z in zones]
        if any(map(sous_la_barre, contours)):
            raise ValueError("zone sous la barre d'outils : rester à droite de x = 60 et loin du coin en haut à droite")
        doc = self._preparer(carnet)
        avant = self._page_inchangee()
        with self._sur_calque(mon_calque, doc, avant, creer=False):
            if not self._gommer_vite(avant, contours, [balayage(z) for z in zones]):
                with BarreOuverte() as barre, barre.lasso():
                    fait = self._effacer(ecran.capturer(), [boite(c) for c in contours],
                                         lambda i: stylet.tracer([contours[i]]))
                if not fait:
                    raise ErreurTablette("rien n'a été effacé : pas d'encre à ces endroits sur "
                                         + ("ton calque" if mon_calque else "le calque de l'utilisateur"))
        return doc["visibleName"], self._montrer(ecran.capturer())

    def _gommer_vite(self, avant, contours, balayages):
        """Efface au bout gomme, deux fois plus rapide que le lasso mais moins net ; dit si c'est fait.

        Réservé aux petites zones isolées. L'encre claire ne se distingue pas du quadrillage, et un trait large
        est mordu de plus loin : si de l'encre est partie ailleurs, on annule pour laisser faire le lasso.
        """
        if actif(avant) or None in balayages:
            return False
        dedans = [boite(c) for c in contours]
        dehors = [boite(b, RAYON_GOMME + 3) for b in balayages]
        if any(encre_autour(avant, i, o) for i, o in zip(dedans, dehors)):
            return False
        if not self._effacer(avant, [PAGE] * len(balayages), lambda i: stylet.gommer(balayages[i])):
            return False
        action = self.historique.actions[-1]
        if not pixels_effaces(avant, action.apres, PAGE, sauf=dedans):
            return True
        action.annuler()
        if not action.defaite(ecran.capturer()):
            raise ErreurTablette("le bout gomme a débordé et l'annulation n'a pas tout rétabli : "
                                 "regarder avec lire_page et prévenir l'utilisateur")
        self.historique.retirer()
        return False

    def _effacer(self, avant, boites, geste):
        """Fait `geste(i)` pour chaque zone et note l'action ; dit si de l'encre est partie."""
        gris, effaces, faits = avant, [], 0
        try:
            for i, zone in enumerate(boites):
                geste(i)
                time.sleep(0.5)
                apres = ecran.capturer()
                if partis := pixels_effaces(gris, apres, zone):
                    effaces += partis
                    faits += 1
                gris = apres
        finally:
            if faits:
                self._noter("effacement", avant, gris, faits, effaces=effaces)
        return faits > 0

    def annuler(self, carnet=None):
        """Annule notre dernière action, jamais un geste de l'utilisateur ; renvoie (action, complet, image)."""
        self._preparer(carnet)
        action = self.historique.derniere(self.ecoute.gestes())
        if action is None:
            raise ErreurTablette("aucune action à annuler depuis le dernier geste de l'utilisateur. Utiliser gommer")
        if page_changee(action.apres, ecran.capturer()):
            raise ErreurTablette("la page a changé depuis cette action : rien n'a été annulé")
        action.annuler()
        if action.calque:
            self.calques.oublier()          # le calque a pu disparaître avec l'annulation
        self.historique.retirer()
        self.ecoute.bas = action.bas
        gris = ecran.capturer()
        return action.nom, action.defaite(gris), self._montrer(gris)

    @contextmanager
    def _sur_calque(self, mon_calque, doc, gris, creer=True):
        """Le temps du bloc, travaille sur notre calque si demandé ; l'action notée s'en souvient."""
        if not mon_calque:
            yield
            return
        precedente = self.historique.actions[-1:]
        try:
            with self.calques.le_notre(doc, gris, creer) as depart:
                yield
        finally:
            derniere = self.historique.actions[-1:]
            if derniere and not (precedente and derniere[0] is precedente[0]):
                derniere[0].calque = depart
            else:
                self.historique.actions.clear()     # changements de calque sans action : le compte serait faux

    # --- Outil sélectionné

    def choisir_outil(self, genre, epaisseur=None, couleur=None, carnet=None):
        """Change d'outil ; celui de l'utilisateur est remis avant d'attendre son prochain message."""
        selection.verifier(genre, epaisseur, couleur)
        self._preparer(carnet)
        self.selection.choisir(genre, epaisseur, couleur)

    def rendre_outil(self):
        """Remet l'outil de l'utilisateur, si nous l'avons changé."""
        if self.selection.origine is None:
            return
        self.ecoute.demarrer()
        try:
            self.ecoute.attendre_stylet_leve(3)
            self.selection.restaurer()
        except ErreurTablette:
            pass                            # l'utilisateur écrit déjà : on réessaiera la prochaine fois

    # --- Vérifications

    def _preparer(self, carnet):
        """Vérifie que le bon document est à l'écran et le stylet levé ; renvoie le document."""
        self.ecoute.demarrer()
        doc = documents.trouver(carnet)
        documents.exiger_affiche(doc)
        self.ecoute.attendre_stylet_leve()
        return doc

    def _page_inchangee(self):
        """Capture de l'écran, si les positions lues sur la dernière image y sont encore justes."""
        gris = ecran.capturer()
        if self.vu is None or page_changee(self.vu, gris):
            raise ErreurTablette(
                "l'écran a changé depuis la dernière image, les positions seraient fausses : "
                "rappeler lire_page, puis recommencer. Rien n'a été tracé")
        return gris

    def _ecrire(self, avant, traits):
        """Trace et contrôle que l'encre apparaît, en repassant au stylo si un autre outil est choisi."""
        stylet.tracer(traits)
        apres = self._encre_posee(avant, traits[0])
        if apres is None and self.selection.revenir_au_stylo():
            stylet.tracer(traits)
            apres = self._encre_posee(avant, traits[0])
        if apres is None:
            raise ErreurTablette(
                "le trait n'apparaît pas à l'écran alors qu'un stylo est sélectionné : un menu est peut-être ouvert. "
                "Regarder avec lire_page. Rien n'est écrit")
        return apres

    @staticmethod
    def _encre_posee(avant, trait, essais=4):
        """Capture où le trait est visible, ou None."""
        for _ in range(essais):
            time.sleep(0.4)
            apres = ecran.capturer()
            if assombri(avant, apres, trait):
                return apres
        return None

    # --- Suivi

    def _montrer(self, gris):
        self.vu = gris
        return miniature(gris)

    def _signaler(self, gris):
        if not self.ecoute.stylet_proche and (traits := mise_en_page.fleche(gris, self.ecoute.bas)):
            stylet.tracer(traits)

    def _noter(self, nom, avant, apres, traits, **details):
        action = Action(nom, avant, apres, traits, self.ecoute.gestes(), self.ecoute.bas, **details)
        self.historique.ajouter(action)
        return action
