"""Conversation à l'écran : attendre un message, répondre dans une zone vide.

Le stylet est écouté en direct pour savoir quand l'utilisateur a fini d'écrire ; une capture
montre alors l'écran tel qu'il est, texte imprimé compris.
"""
import time

from . import HAUTEUR, LARGEUR, barre, ecran, tablette
from .alphabet import largeur, texte
from .dessin import contour, tracer_formes
from .ecoute import Ecoute
from .page import png_gris
from .stylet import envoyer, images_trait, survol

GAUCHE, DROITE, HAUT, BAS = 180, 1340, 60, 1845
TAILLES = [(45, 95), (32, 64)]              # (hauteur des majuscules, interligne), en pixels
SIGNE, GAUCHE_SIGNE = "→", 112            # « message lu », dans la marge, devant la future réponse
REPONSE_TYPE = "une réponse de longueur moyenne"
MARGE = 22                                  # vide exigé autour du texte
NOIR = 60                                   # en dessous : encre ou texte ; le quadrillage est plus clair
ECART = 20                                  # éclaircissement d'un pixel dont l'encre est partie
PAS, DELAI = 5, 0.002                       # vitesse d'écriture


class Dialogue:
    def __init__(self, ecoute=None):
        self.ecoute = ecoute or Ecoute()
        self.vu = None                      # dernier écran montré à Claude
        self.barre = barre.Barre()
        self.actions = []                   # nos dernières actions, pour les annuler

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
        self._rendre_outil()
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
        avant = ecran.capturer()
        place = chercher_place(avant, message, bas)     # zone vide : rien à y gommer
        if place is None:
            raise tablette.ErreurTablette(
                "pas assez de place vide à l'écran : raccourcir le message, ou demander à l'utilisateur "
                "d'aller sur une page plus vide. Rien n'a été écrit")
        lignes, y, corps, interligne = place
        sortie = [t for i, ligne in enumerate(lignes) for t in texte(ligne, GAUCHE, y + i * interligne, corps)]
        self._noter("réponse", avant, self._ecrire(avant, sortie), len(sortie), sortie[0])
        with self.ecoute.verrou:
            self.ecoute.suivi.bas = y + (len(lignes) - 1) * interligne + corps * 0.3
        return doc["visibleName"], bas is None or y > bas

    def dessiner(self, formes, carnet=None):
        """Trace des formes placées d'après la dernière image ; renvoie (nom, image du résultat)."""
        traits = tracer_formes(formes)
        doc = self._preparer(carnet)
        gris = self._page_inchangee()
        if barre.actif(gris) and any(barre.recouvre(*p) for t in traits for p in t):
            raise tablette.ErreurTablette("la barre d'outils est ouverte : dessiner à droite de x = 60 et loin de la croix. Rien n'a été tracé")
        # Si la gomme est sélectionnée, dessiner effacerait la page : essayer d'abord dans le vide.
        essai = next((t for t in traits if not _encre(gris, t)), None)
        if essai is None:
            raise tablette.ErreurTablette(
                "toutes les formes passent sur du texte, impossible de vérifier d'abord que le stylet écrit : "
                "ajouter une forme qui commence dans une zone vide. Rien n'a été tracé")
        self._noter("dessin", gris, self._ecrire(gris, [essai]), len(traits), essai)
        traits.remove(essai)
        if traits:
            self._tracer(traits)
        time.sleep(1)                       # le temps que la tablette affiche les derniers traits
        self.actions[-1]["apres"] = ecran.capturer()
        return doc["visibleName"], self._montrer(self.actions[-1]["apres"])

    def gommer(self, zones, carnet=None):
        """Efface au lasso des zones placées d'après la dernière image, puis remet l'outil de l'utilisateur."""
        traits = [contour(z) for z in zones]
        if any(barre.recouvre(*p) for t in traits for p in t):
            raise ValueError("zone sous la barre d'outils : rester à droite de x = 60 et loin du coin en haut à droite")
        doc = self._preparer(carnet)
        avant = gris = self._page_inchangee()
        effaces, faits = [], 0
        try:
            with barre.ouverte() as b, b.lasso():
                for trait in traits:
                    self._tracer([trait])
                    time.sleep(0.5)
                    apres = ecran.capturer()
                    partis = pixels_effaces(gris, apres, trait)
                    effaces, faits, gris = effaces + partis, faits + bool(partis), apres
        finally:
            if faits:
                self._noter("effacement", avant, gris, faits, None, effaces)
        if not faits:
            raise tablette.ErreurTablette("rien n'a été effacé : il n'y avait pas d'encre à ces endroits")
        return doc["visibleName"], self._montrer(ecran.capturer())

    def annuler(self, carnet=None):
        """Annule notre dernière action, jamais un geste de l'utilisateur ; renvoie (action, complet, image)."""
        self._preparer(carnet)
        if not self.actions:
            raise tablette.ErreurTablette("aucune action récente à annuler")
        action, reste = self.actions[-1], self.actions[-1]["traits"]
        if self._gestes() != action["gestes"]:
            self.actions.clear()
            raise tablette.ErreurTablette("l'utilisateur a écrit depuis : annuler effacerait son travail. Utiliser gommer")
        gris = ecran.capturer()
        if page_changee(action["apres"], gris):
            raise tablette.ErreurTablette("la page a changé depuis cette action : rien n'a été annulé")

        def defait(g):
            avant = action["avant"]
            if action["premier"] is None:   # effacement : l'encre est-elle revenue ?
                return sum(g[i] - avant[i] <= ECART for i in action["effaces"]) > 0.8 * len(action["effaces"])
            return identiques(avant, g) or not assombri(avant, g, action["premier"])
        # La tablette annule du plus récent au plus ancien : tant que notre premier trait est là, la
        # prochaine annulation est la nôtre. Moitié par moitié, au cas où elle aurait compté moins de traits.
        with barre.ouverte() as b:
            while reste and (action["premier"] is None or not defait(b.gris)):
                fois = max(1, reste // 2) if action["premier"] else 1
                b.annuler(fois)
                reste -= fois
        self.actions.pop()
        with self.ecoute.verrou:
            self.ecoute.suivi.bas = action["bas"]
        gris = ecran.capturer()
        return action["nom"], defait(gris), self._montrer(gris)

    def choisir_outil(self, genre, epaisseur=None, couleur=None, carnet=None):
        """Change d'outil ; celui de l'utilisateur est remis avant d'attendre son prochain message."""
        barre.verifier(genre, epaisseur, couleur)
        self._preparer(carnet)
        self.barre.choisir(genre, epaisseur, couleur)

    def _rendre_outil(self):
        if self.barre.origine is None:
            return
        self.ecoute.demarrer()
        try:
            self._attendre_stylet_leve(3)
            self.barre.restaurer()
        except tablette.ErreurTablette:
            pass                            # l'utilisateur écrit déjà : on réessaiera la prochaine fois

    def _gestes(self):
        with self.ecoute.verrou:
            return id(self.ecoute.suivi), self.ecoute.suivi.traits

    def _noter(self, nom, avant, apres, traits, premier, effaces=()):
        gestes = self._gestes()
        self.actions = [a for a in self.actions if a["gestes"] == gestes][-4:]
        with self.ecoute.verrou:
            bas = self.ecoute.suivi.bas
        self.actions.append({"nom": nom, "avant": avant, "apres": apres, "traits": traits,
                             "premier": premier, "effaces": effaces, "gestes": gestes, "bas": bas})

    def _page_inchangee(self):
        gris = ecran.capturer()
        if self.vu is None or page_changee(self.vu, gris):
            raise tablette.ErreurTablette(
                "l'écran a changé depuis la dernière image, les positions seraient fausses : "
                "rappeler lire_page, puis recommencer. Rien n'a été tracé")
        return gris

    def _ecrire(self, avant, traits):
        """Trace et contrôle que l'encre apparaît, en repassant au stylo si un autre outil est choisi."""
        self._tracer(traits)
        apres = self._encre_posee(avant, traits[0])
        if apres is None and self.barre.revenir_au_stylo():
            self._tracer(traits)
            apres = self._encre_posee(avant, traits[0])
        if apres is None:
            raise tablette.ErreurTablette(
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
    encre = [i for i in range(90 * LARGEUR, len(avant), pas)
             if avant[i] < NOIR and i % LARGEUR >= barre.LARGEUR_BARRE]        # la barre peut s'ouvrir ou se fermer
    return sum(apres[i] >= NOIR for i in encre) > 0.2 * len(encre)


def identiques(a, b, tolerance=60):
    """Même page, barre d'outils mise à part ; le quadrillage peut être redessiné avec de petits écarts."""
    ecarts = 0
    for y in range(90, HAUTEUR):
        la, lb = (g[y * LARGEUR + barre.LARGEUR_BARRE:(y + 1) * LARGEUR] for g in (a, b))
        if la != lb:
            ecarts += sum(abs(p - q) > 8 for p, q in zip(la, lb))
            if ecarts > tolerance:
                return False
    return True


def pixels_effaces(avant, apres, trait):
    """Positions des pixels dont l'encre a disparu, dans le rectangle qui contient le trait."""
    x0, x1 = (int(f(x for x, _ in trait)) for f in (min, max))
    y0, y1 = (int(f(y for _, y in trait)) for f in (min, max))
    effaces = []
    for y in range(y0, min(HAUTEUR, y1 + 1)):
        i, j = y * LARGEUR + x0, y * LARGEUR + min(LARGEUR, x1 + 1)
        if avant[i:j] != apres[i:j]:
            effaces += [k for k in range(i, j) if apres[k] - avant[k] > ECART]
    return effaces if len(effaces) > 12 else []


def _voisinage(trait, rayon):
    """Morceaux de lignes (début, fin) de l'image autour du trait."""
    for (ax, ay), (bx, by) in zip(trait, trait[1:]):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) / 4))
        for k in range(n + 1):
            x, y = int(ax + (bx - ax) * k / n), int(ay + (by - ay) * k / n)
            x0, x1 = max(0, x - rayon), min(LARGEUR, x + rayon + 1)
            for ligne in range(max(0, y - rayon), min(HAUTEUR, y + rayon + 1)):
                yield ligne * LARGEUR + x0, ligne * LARGEUR + x1


def assombri(avant, apres, trait, rayon=4):
    """Vrai si un trait est apparu là, même clair (surligneur, couleurs)."""
    return any(sum(q < p - 8 for p, q in zip(avant[i:j], apres[i:j])) >= 2 for i, j in _voisinage(trait, rayon))


def _encre(gris, trait, rayon=4):
    """Vrai s'il y a de l'encre sur le trait ou tout près."""
    return any(min(gris[i:j]) < NOIR for i, j in _voisinage(trait, rayon))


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
