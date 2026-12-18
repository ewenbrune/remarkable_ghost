"""Conversation à l'écran : lire, attendre un message, répondre, montrer une bulle, dessiner, gommer, annuler.

Le stylet est écouté en direct pour savoir quand l'utilisateur a fini d'écrire ; une capture montre alors
l'écran tel qu'il est, texte imprimé compris. Règle commune : vérifier avant d'agir, contrôler après.
"""
import time
from contextlib import contextmanager

from .appareil import bulle, calques, documents, ecran, selection, stylet, vue
from .appareil.barre import BarreOuverte, actif
from .appareil.calques import Calques
from .appareil.connexion import ErreurTablette
from .appareil.ecoute import Ecoute
from .geometrie import ECHELLE, LARGEUR, RAYON_GOMME, sous_la_barre
from .historique import Action, Historique
from .image.encre import (PAGE, aplat_efface, assombri, boite, descente_entre, encre_autour, page_changee,
                          pixels_effaces, touche_encre)
from .image.png import miniature
from .trace import mise_en_page
from .trace.bulle import autour, choisir, cibles_a_l_ecran, composer, entete, feuille
from .trace.formes import balayage, contour, tracer_formes

CONTROLE = 5                                # secondes entre deux vérifications qu'une question est encore affichée
CONFIRMATION = 30                           # secondes pour confirmer le mode assistant
TITRE = "Ta question, puis V"               # en haut de la feuille de questions


class Dialogue:
    def __init__(self, ecoute=None):
        self.ecoute = ecoute or Ecoute()
        self.selection = selection.Selection()
        self.calques = Calques()
        self.historique = Historique()
        self.vu = None                      # dernière capture montrée à Claude
        self.avant_zoom = None              # (capture, bas) avant notre zoom, sinon None
        self.assistant = False              # en veille, ce que l'utilisateur écrit n'est pas pour nous
        self.bulle = None                   # (bulle, zone, capture d'avant) affichée, sinon None
        self.feuille = None                 # calque temporaire de la feuille de questions ouverte, sinon None
        self.question = None                # (image, feuille perdue ?) écrite sur la feuille, pas encore donnée à Claude
        self._controle = 0.0                # prochaine vérification que la feuille est encore affichée

    # --- Lire

    def lire(self):
        """Renvoie (nom du document ouvert ou None, image PNG de l'écran)."""
        self.ecoute.demarrer()
        return documents.nom_affiche(), self._montrer(ecran.capturer())

    def attendre(self, delai=120, silence=2.5):
        """Attend que l'utilisateur écrive puis s'arrête ; renvoie l'image de l'écran, ou None.

        En veille, ignore tout ce qu'il écrit, jusqu'à ce qu'il active le mode assistant.

        Une flèche dans la marge lui montre aussitôt que son message est lu, sauf s'il répond à une bulle :
        on ne veut alors rien écrire dans son document.

        S'arrête aussi dès qu'une question est prête, même en veille : la donner avec `prendre_question`.
        """
        self.rendre_vue()
        self.rendre_outil()
        fin, sans_trace = time.monotonic() + delai, self.bulle is not None
        while True:
            self.ecoute.demarrer()
            self.fermer_si_demande()
            self.suivre_geste()
            if self.question:
                return None
            # Sans document ouvert, ce sont des appuis dans la liste des documents.
            if self.assistant and not self.feuille and self.ecoute.prendre_message(silence) and documents.un_document_est_affiche():
                gris = ecran.capturer()
                if not sans_trace:
                    self._signaler(gris)
                return self._montrer(gris)
            if time.monotonic() >= fin:
                return None
            time.sleep(0.2)

    # --- Agir sur la page

    def repondre(self, message, carnet=None, mon_calque=False):
        """Écrit `message` dans une zone vide, de préférence sous le dernier message.

        Faute de place dessous, descend dans un carnet ; ailleurs, écrit plus haut. Renvoie (nom du document,
        « dessous », « dessus » ou « plus bas »).
        """
        mise_en_page.verifier(message)
        doc = self._preparer(carnet)
        self.rendre_vue()
        bas, avant = self.ecoute.bas, ecran.capturer()
        repere, place = avant, mise_en_page.chercher_place(avant, message, bas)
        position = "dessous"
        if place is None and not vue.zoomee(avant) and documents.est_un_carnet(doc):
            avant, place = self._descendre(avant, message)
            position = "plus bas"
        if place is None:
            place, position = mise_en_page.chercher_place(avant, message, bas, partout=True), "dessus"
        if place is None:
            raise ErreurTablette(
                "pas assez de place vide à l'écran : raccourcir le message, ou demander à l'utilisateur "
                "d'aller sur une page plus vide. Rien n'a été écrit")
        traits = place.traits()
        with self._sur_calque(mon_calque, doc, repere):
            apres = self._ecrire(avant, traits)
            self._noter("réponse", avant, apres, len(traits), premier=traits[0], zone=_zone(traits))
            self.ecoute.bas = place.bas
        return doc["visibleName"], position

    def montrer_bulle(self, message, centre=None, carnet=None, question=False):
        """Affiche `message` par-dessus la page, sans rien écrire dans le document ; renvoie (nom, image).

        Centrée sur `centre`, en pixels de la dernière image, sinon là où elle cache le moins.
        """
        composer(message, question=question)        # refuse un message impossible avant de toucher à la tablette
        doc = self._preparer(carnet, garder_bulle=True)
        self.rendre_vue()
        self.rendre_outil()                 # avant, car le menu du stylo effacerait la bulle
        gris = ecran.capturer()
        if self.bulle and bulle.presente(gris, *self.bulle[:2]):
            gris = self._sans_bulle(gris, self.bulle[2])
        precedente, self.bulle = self.bulle and self.bulle[1], None     # une nouvelle bulle remplace la précédente
        if centre:
            dessin = composer(message, question=question)
            coin = autour([c * ECHELLE for c in centre], dessin)
        else:
            dessin, coin = choisir(message, gris, self.ecoute.bas, question)
        self.ecoute.viser(cibles_a_l_ecran(dessin, coin))       # avant : elle se voit 4 secondes avant la fin de montrer
        self.bulle = dessin, bulle.montrer(dessin, coin, precedente), gris
        apres = ecran.capturer()
        if page_changee(gris, self._sans_bulle(apres, gris)):
            self.ecoute.bas = None          # la page n'est pas revenue à la même hauteur
        return doc["visibleName"], self._montrer(apres)

    def demander(self, question, delai=120, centre=None, carnet=None):
        """Pose une question dans une bulle à deux boutons et attend, puis range la bulle.

        Renvoie (nom, réponse, image) : « oui », « non », « message » si l'utilisateur a écrit à la place, « partie »
        s'il a tourné la page, ou None. L'image n'accompagne qu'un message.
        """
        nom, _ = self.montrer_bulle(question, centre, carnet, question=True)
        gestes = self.ecoute.gestes()       # ce qui est écrit avant la question n'y répond pas
        reponse, fin, controle = None, time.monotonic() + delai, time.monotonic() + CONTROLE
        while reponse is None and time.monotonic() < fin:
            self.ecoute.demarrer()
            reponse = self.ecoute.bouton
            if reponse is None and self.ecoute.gestes() != gestes and self.ecoute.prendre_message(2.5):
                reponse = "message"
            elif reponse is None and time.monotonic() >= controle and not self.ecoute.stylet_proche:
                if not bulle.presente(ecran.capturer(), *self.bulle[:2]):
                    reponse = "partie"
                controle = time.monotonic() + CONTROLE
            time.sleep(0.1)
        self.ranger_bulle()
        return nom, reponse, self._montrer(ecran.capturer()) if reponse == "message" else None

    def suivre_geste(self):
        """Trois doigts vers le bas ouvrent la feuille de questions ; dans un autre sens, ils changent le mode assistant."""
        geste = self.ecoute.prendre_geste()
        if geste and not self.feuille:
            self.ouvrir_feuille() if geste == "bas" else self._basculer()

    def _basculer(self):
        """Active ou arrête le mode assistant, si l'utilisateur le confirme."""
        question = "Arrêter l'assistant ?" if self.assistant else "Activer l'assistant ?"
        try:
            _, reponse, _ = self.demander(question, CONFIRMATION)
        except ErreurTablette:
            return                          # aucun document ouvert, ou stylet resté près de l'écran : geste à refaire
        if reponse == "oui":
            self.assistant = not self.assistant
        self.ecoute.oublier_message()       # écrit avant l'activation, ou à la place d'un bouton
        self.ecoute.prendre_geste()         # refait pendant la question

    # --- Feuille de questions

    def ouvrir_feuille(self):
        """Couvre la page d'une feuille blanche : ce que l'utilisateur y écrit va sur un calque temporaire, jeté ensuite."""
        temporaire = None
        try:
            self._preparer(None)
            self.rendre_vue()
            self.rendre_outil()
            avant = ecran.capturer()
            self.historique.actions.clear()     # les changements de calque fausseraient le compte des annulations
            temporaire = calques.creer_temporaire()
            dessin, coin = feuille(TITRE)
            self.ecoute.viser(cibles_a_l_ecran(dessin, coin))
            self.bulle = dessin, bulle.montrer(dessin, coin, couvrir=True), avant
            self.feuille, self._controle = temporaire, time.monotonic() + CONTROLE
        except ErreurTablette:              # aucun document ouvert, ou stylet resté près de l'écran : geste à refaire
            self.bulle = None
            self.ecoute.viser({})
            if temporaire:
                calques.jeter(temporaire)

    def prendre_question(self):
        """(image, feuille perdue ?) de la question écrite sur la feuille, une seule fois ; sinon None."""
        question, self.question = self.question, None
        return question

    def fermer_feuille(self, envoyer):
        """Jette la feuille et son calque, après avoir gardé l'image de la question si `envoyer`."""
        self.ecoute.attendre_stylet_leve()
        dessin, zone, avant = self.bulle
        gris = ecran.capturer()
        visible = bulle.presente(gris, *entete(dessin, zone))
        temporaire, self.feuille, self.bulle = self.feuille, None, None
        self.ecoute.viser({})
        self.ecoute.oublier_message()       # écrit sur la feuille, pas dans le document
        self.ecoute.bas = None
        if not visible:                     # peut-être une autre page : ne rien y supprimer
            self.question = miniature(gris), True
            return
        if envoyer:
            self.question = miniature(gris), False
        calques.jeter(temporaire)
        bulle.effacer(dessin, zone, forcer=True)
        apres = ecran.capturer()
        if page_changee(avant, apres) and descente_entre(avant, apres) is None:
            with BarreOuverte() as barre:
                barre.annuler(1)
            raise ErreurTablette("la page n'est plus la même après la feuille de questions : suppression du calque annulée. "
                                 "Regarder avec lire_page et prévenir l'utilisateur")

    def _feuille_perdue(self):
        """Vrai si la feuille n'est plus affichée, par exemple parce que l'utilisateur a tourné la page."""
        if self.ecoute.stylet_proche or time.monotonic() < self._controle:
            return False
        self._controle = time.monotonic() + CONTROLE
        return not bulle.presente(ecran.capturer(), *entete(*self.bulle[:2]))

    def ranger_bulle(self):
        """Efface la bulle si elle est encore là : elle fausserait les captures, et cache peut-être du texte."""
        if self.bulle is None:
            return
        dessin, zone, _ = self.bulle
        if bulle.effacer(dessin, zone) and self.vu is not None:
            self.vu = self._sans_bulle(self.vu, ecran.capturer())       # l'image vue par Claude reste juste
        self.bulle = None
        self.ecoute.viser({})

    def fermer_si_demande(self):
        """Range la bulle, ou la feuille de questions, si l'utilisateur a touché un de ses boutons."""
        if self.bulle is not None:
            self.ecoute.demarrer()          # sans écoute, la croix ne répondrait plus
            if self.feuille:
                if self.ecoute.bouton or self._feuille_perdue():
                    self.fermer_feuille(envoyer=self.ecoute.bouton == "oui")
            elif self.ecoute.bouton:
                self.ranger_bulle()

    def _sans_bulle(self, gris, dessous):
        """Cette capture, avec ce que montre `dessous` à la place de la bulle."""
        g, (x0, y0, x1, y1) = bytearray(gris), self.bulle[1]
        for i in range(y0 * LARGEUR, y1 * LARGEUR, LARGEUR):
            g[i + x0:i + x1] = dessous[i + x0:i + x1]
        return bytes(g)

    def _descendre(self, avant, message):
        """Fait défiler une page pleine ; renvoie (capture, place trouvée). Sans place, remet la page où elle était."""
        distance = mise_en_page.descente_utile(avant)
        vue.defiler(distance)
        gris = ecran.capturer()
        place = mise_en_page.chercher_place(gris, message)
        if place is None:
            vue.defiler(-distance)
            return ecran.capturer(), None
        self.ecoute.bas = None
        return gris, place

    def dessiner(self, formes, carnet=None, mon_calque=False):
        """Trace des formes placées d'après la dernière image ; renvoie (nom, image du résultat)."""
        traits = tracer_formes(formes)
        doc = self._preparer(carnet)
        avant = self._page_inchangee()
        if actif(avant) and any(map(sous_la_barre, traits)):
            raise ErreurTablette("la barre d'outils est ouverte : dessiner à droite de x = 60 et loin de la croix. "
                                 "Rien n'a été tracé")
        self._hors_etiquette(avant, traits)
        # Si la gomme est sélectionnée, dessiner effacerait la page : essayer d'abord dans le vide.
        essai = next((t for t in traits if not touche_encre(avant, t)), None)
        if essai is None:
            raise ErreurTablette(
                "toutes les formes passent sur du texte, impossible de vérifier d'abord que le stylet écrit : "
                "ajouter une forme qui commence dans une zone vide. Rien n'a été tracé")
        with self._sur_calque(mon_calque, doc, avant):
            action = self._noter("dessin", avant, self._ecrire(avant, [essai]), len(traits), premier=essai,
                                 zone=_zone(traits))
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
        self._hors_etiquette(avant, contours)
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
            raise ErreurTablette("la page a changé, défilé ou zoomé depuis cette action : rien n'a été annulé")
        au_lasso = action.effacable() and self._effacer_au_lasso(action)
        if not au_lasso:
            if not action.empilee:
                raise ErreurTablette("cette action ne peut plus être annulée : utiliser gommer. Rien n'a été fait")
            action.annuler()
        if action.calque:
            self.calques.oublier()          # le calque a pu disparaître avec l'annulation
        self.historique.retirer(au_lasso)
        self.ecoute.bas = action.bas
        gris = ecran.capturer()
        return action.nom, action.defaite(gris), self._montrer(gris)

    @staticmethod
    def _effacer_au_lasso(action):
        """Efface d'un coup tous les traits d'une action ; dit si c'est fait, sans avoir touché à autre chose."""
        x0, y0, x1, y1 = (v / ECHELLE for v in action.zone)
        with BarreOuverte() as barre:
            with barre.lasso():
                stylet.tracer([contour([[x0, y0], [x1, y1]])])
                time.sleep(0.5)
            # Une encre claire qui était là avant ne se voyait pas : si elle est partie, le lasso est de trop.
            if not aplat_efface(action.avant, ecran.capturer(), action.zone):
                return True
            barre.annuler(1)
        return False

    @contextmanager
    def _sur_calque(self, mon_calque, doc, gris, creer=True):
        """Le temps du bloc, travaille sur notre calque si demandé ; l'action notée s'en souvient."""
        if not mon_calque:
            yield
            return
        if vue.zoomee(gris):
            raise ErreurTablette("la page est zoomée, ton calque n'y serait pas reconnu : deplacer_vue « normale » d'abord. "
                                 "Rien n'a été fait")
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

    # --- Vue

    def deplacer_vue(self, action, distance=600, facteur=2, centre=None, carnet=None):
        """Descend, monte, zoome ou revient en haut à 1.0x ; renvoie (nom, image). Pixels de la dernière image."""
        doc = self._preparer(carnet)
        if action == "normale":
            self.avant_zoom = None
            vue.revenir_en_haut()
        elif action == "zoomer":
            if self.vu is None or centre is None:
                raise ValueError("zoomer : donner `centre`, d'après une image de lire_page")
            gris = self._page_inchangee()
            if not vue.zoomee(gris):
                self.avant_zoom = gris, self.ecoute.bas
            vue.zoomer(facteur, [c * ECHELLE for c in centre])
        else:
            vue.defiler(round(distance * ECHELLE) * (1 if action == "descendre" else -1))
        self.ecoute.bas = None
        return doc["visibleName"], self._montrer(ecran.capturer())

    def rendre_vue(self):
        """Annule notre zoom et remet la page où elle était, pour que l'utilisateur n'écrive pas sur une page zoomée."""
        if self.avant_zoom is None:
            return
        avant, bas = self.avant_zoom
        self.ecoute.demarrer()
        try:
            self.ecoute.attendre_stylet_leve(3)
            if vue.zoomee(ecran.capturer()):
                vue.dezoomer()
                descente = descente_entre(avant, ecran.capturer())
                if descente and abs(descente) > 20:
                    vue.defiler(-descente)
                self.ecoute.bas = bas if descente is not None else None
            self.avant_zoom = None
        except ErreurTablette:
            pass                            # l'utilisateur écrit déjà : on réessaiera la prochaine fois

    @staticmethod
    def _hors_etiquette(gris, traits):
        """Page zoomée, un trait sur l'étiquette du zoom la ferait changer de taille."""
        x0, y0, x1, y1 = vue.ETIQUETTE
        if vue.zoomee(gris) and any(x0 < x < x1 and y < y1 for t in traits for x, y in t):
            raise ErreurTablette("la page est zoomée : éviter l'étiquette en haut au milieu de l'écran. Rien n'a été fait")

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

    def _preparer(self, carnet, garder_bulle=False):
        """Vérifie que le bon document est à l'écran et le stylet levé ; renvoie le document."""
        if self.feuille:
            raise ErreurTablette("l'utilisateur écrit sur la feuille de questions : rien n'a été fait. Rappeler "
                                 "attendre_message, qui renverra sa question")
        self.ecoute.demarrer()
        doc = documents.trouver(carnet)
        documents.exiger_affiche(doc)
        self.ecoute.attendre_stylet_leve()
        if not garder_bulle:
            self.ranger_bulle()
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


def _zone(traits):
    """Boîte de tous ces traits, avec de quoi passer le lasso autour."""
    return boite([p for t in traits for p in t], 12)
