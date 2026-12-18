"""Outils proposés à Claude : description, paramètres et appel, au même endroit.

Chaque fonction reçoit le dialogue et ses arguments ; elle renvoie (texte, image PNG ou None).
"""
from .appareil import selection
from .geometrie import ECHELLE, HAUTEUR, LARGEUR

OUTILS = {}                     # nom -> (fonction, définition MCP)

CARNET = {"type": "string", "description": "Nom exact du document attendu : refuse d'écrire si un autre est ouvert. Facultatif."}
MON_CALQUE = {"type": "boolean", "default": False, "description":
              "Vrai : travailler sur ton propre calque, créé si besoin, puis revenir à celui de l'utilisateur. Environ 10 s de "
              "plus. À choisir pour annoter ou corriger, surtout dans un livre : l'utilisateur peut masquer tes notes et les "
              "gommer ne touche pas son écriture. Faux pour discuter."}
POINT = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
REPERE = (f"Positions en pixels de la dernière image reçue ({LARGEUR // ECHELLE} × {HAUTEUR // ECHELLE}, origine en haut "
          "à gauche) : appeler lire_page avant si besoin.")


SUITES = {"dessous": ".", "dessus": ", au-dessus faute de place en dessous.",
          "plus bas": ", plus bas : la page était pleine, elle a défilé. Positions à relire avec lire_page."}


def outil(description, requis=(), lecture=False, destructif=False, **proprietes):
    """Enregistre une fonction comme outil MCP, sous son propre nom."""
    def enregistrer(fonction):
        annotations = {"readOnlyHint": True} if lecture else {"readOnlyHint": False, "destructiveHint": destructif}
        schema = {"type": "object", "properties": proprietes}
        if requis:
            schema["required"] = list(requis)
        OUTILS[fonction.__name__] = (fonction, {"name": fonction.__name__, "annotations": annotations,
                                                "description": description, "inputSchema": schema})
        return fonction
    return enregistrer


@outil("Renvoie l'image de l'écran de la tablette, texte imprimé compris.", lecture=True)
def lire_page(d):
    nom, image = d.lire()
    return (f"Écran : « {nom} »." if nom else "Écran : aucun document ouvert."), image


QUESTION = ("Question ou suggestion écrite sur la feuille de questions, déjà effacée de l'écran ; le carnet n'a pas changé. "
            "Y répondre par bulle :")
QUESTION_PERDUE = ("La feuille de questions a disparu avant la fin, sans doute parce que la page a bougé. Ce que l'utilisateur y a "
                   "écrit est resté sur le calque du haut de cette page : lui dire, par bulle, de le supprimer dans le menu "
                   "des calques. Écran actuel :")


@outil("Attend que l'utilisateur écrive puis s'arrête, et renvoie l'image de l'écran. Ignore ce qu'il écrit tant que le mode "
       "assistant est en veille. Si rien n'arrive, le dit : on peut "
       "rappeler l'outil.", lecture=True,
       delai={"type": "integer", "minimum": 5, "maximum": 600, "default": 120, "description": "Attente maximale, en secondes."},
       silence={"type": "number", "minimum": 1, "maximum": 60, "default": 2.5,
                "description": "Secondes sans changement avant de considérer le message terminé."})
def attendre_message(d, delai=120, silence=2.5):
    image = d.attendre(min(int(delai), 600), float(silence))
    if question := d.prendre_question():
        image, perdue = question
        return QUESTION_PERDUE if perdue else QUESTION, image
    if image:
        return "Nouveau message :", image
    return ("Rien de nouveau pour l'instant." if d.assistant else
            "Mode assistant en veille : l'utilisateur ne s'adresse pas à toi. Il l'active par un glissement à trois doigts. "
            "Rappeler attendre_message avec delai = 600, sans rien écrire."), None


@outil("Écrit un texte court au stylet dans une zone vide de l'écran, si possible sous le dernier message. Le document doit "
       "être ouvert, stylet levé. Avec `attendre`, renvoie ensuite l'image du message suivant. Caractères : lettres, accents "
       "français, chiffres, ponctuation simple et + - = ≡ ≠ × · / ² ³ → ✓.", requis=["message"],
       message={"type": "string", "description": "Texte ; les retours à la ligne sont conservés."},
       attendre={"type": "integer", "minimum": 0, "maximum": 600, "default": 0,
                 "description": "Après l'écriture, secondes d'attente du message suivant. 300 pour discuter."},
       mon_calque=MON_CALQUE, carnet=CARNET)
def repondre(d, message, attendre=0, mon_calque=False, carnet=None):
    nom, position = d.repondre(message, carnet, mon_calque)
    texte = f"Réponse écrite dans « {nom} »" + SUITES[position]
    if not attendre:
        return texte, None
    suite, image = attendre_message(d, attendre)
    return f"{texte} {suite}", image


@outil("Affiche un court message dans une bulle, par-dessus la page et sans rien écrire dans le document. Elle se place "
       "dans l'endroit le plus vide, près du dernier message, et disparaît quand l'utilisateur tourne la page ou que tu agis "
       "sur la page ; il peut aussi la fermer en touchant sa croix du doigt. À choisir dans un livre ou un PDF, où la place manque, ou si l'utilisateur ne veut pas de traces. Huit lignes "
       "d'environ 30 caractères au plus, mêmes caractères que repondre. S'affiche en quelques secondes. Avec `attendre`, renvoie ensuite "
       "l'image du message suivant.", requis=["message"],
       message={"type": "string", "description": "Texte ; les retours à la ligne sont conservés."},
       attendre={"type": "integer", "minimum": 0, "maximum": 600, "default": 0,
                 "description": "Ensuite, secondes d'attente du message suivant. 300 pour discuter."},
       centre={**POINT, "description": "Facultatif : où centrer la bulle, en pixels de la dernière image, si la place choisie "
                                       "d'office cacherait ce dont tu parles. La bulle fait alors 345 de large."},
       carnet=CARNET)
def bulle(d, message, centre=None, attendre=0, carnet=None):
    nom, image = d.montrer_bulle(message, centre, carnet)
    texte = f"Bulle affichée sur « {nom} »."
    if not attendre:
        return texte, image
    suite, image = attendre_message(d, attendre)
    return f"{texte} {suite}", image


REPONSES = {"oui": "L'utilisateur a validé (bouton V).", "non": "L'utilisateur a refusé (bouton X).",
            "message": "L'utilisateur a écrit au lieu de choisir un bouton. Son message :",
            "partie": "Question fermée sans réponse : l'utilisateur a tourné ou déplacé la page. Ne pas supposer un accord.",
            None: "Pas de réponse dans le délai, question effacée. Ne pas supposer un accord."}


@outil("Pose une question fermée à l'utilisateur dans une bulle à deux boutons, V (oui) et X (non), à toucher du doigt, attend sa réponse et la "
       "renvoie. N'écrit rien dans le document. La question doit se comprendre seule et avoir un sens clair pour oui et pour "
       "non. Cinq lignes d'environ 30 caractères au plus, mêmes caractères que repondre. Pour une question ouverte, "
       "utiliser bulle ou repondre.", requis=["question"],
       question={"type": "string", "description": "Par exemple : « Je corrige aussi l'exercice 3 ? »"},
       attendre={"type": "integer", "minimum": 10, "maximum": 600, "default": 120,
                 "description": "Secondes d'attente de la réponse, après quoi la question s'efface."},
       centre={**POINT, "description": "Facultatif, comme pour bulle."},
       carnet=CARNET)
def demander(d, question, attendre=120, centre=None, carnet=None):
    _, reponse, image = d.demander(question, min(int(attendre), 600), centre, carnet)
    return REPONSES[reponse], image


@outil("Dessine au stylet sur la page affichée : entourer, souligner, relier, faire un schéma ou une courbe. " + REPERE
       + " Peut recouvrir ce qui est écrit : viser avec soin ; au moins un trait doit passer dans le vide. Renvoie l'image du "
       "résultat, à vérifier.", requis=["formes"],
       formes={"type": "array", "minItems": 1, "maxItems": 100, "items": {
           "type": "object", "required": ["forme", "points"], "properties": {
               "forme": {"type": "string", "enum": ["ligne", "fleche", "rectangle", "ellipse", "courbe", "texte"]},
               "points": {"type": "array", "minItems": 1, "maxItems": 300, "items": POINT,
                          "description": "ligne, fleche : points reliés, la pointe au dernier. rectangle, ellipse : deux coins "
                                         "opposés du cadre. courbe : points où passer, au moins 3. texte : un point, début de "
                                         "la ligne de base."},
               "texte": {"type": "string", "description": "Pour « texte » : une ligne."},
               "hauteur": {"type": "number", "minimum": 8, "maximum": 100, "default": 20,
                           "description": "Pour « texte » : hauteur des majuscules."}}}},
       mon_calque=MON_CALQUE, carnet=CARNET)
def dessiner(d, formes, mon_calque=False, carnet=None):
    nom, image = d.dessiner(formes, carnet, mon_calque)
    return f"Dessin tracé dans « {nom} ». Vérifie sur l'image qu'il est bien placé.", image


@outil("Efface toute l'encre d'une ou plusieurs zones de la page affichée. Coupe net sur le contour : un trait à "
       "cheval n'est effacé que dans la zone. " + REPERE + " Rester à x > 60. Environ 4 s pour un petit rectangle isolé, 8 s sinon. N'efface pas le texte imprimé, ni "
       "ce qui est sur un autre calque : mon_calque pour tes annotations, sans pour le reste. L'outil de "
       "l'utilisateur est remis ensuite. Renvoie l'image du résultat.", requis=["zones"], destructif=True,
       zones={"type": "array", "minItems": 1, "maxItems": 20,
              "items": {"type": "array", "minItems": 2, "maxItems": 100, "items": POINT},
              "description": "Chaque zone : deux coins opposés d'un rectangle, ou au moins trois points d'un contour libre, "
                             "fermé automatiquement, pour passer entre des textes à garder."},
       mon_calque=MON_CALQUE, carnet=CARNET)
def gommer(d, zones, mon_calque=False, carnet=None):
    nom, image = d.gommer(zones, carnet, mon_calque)
    return f"Effacé dans « {nom} ». Vérifie le résultat sur l'image.", image


@outil("Annule ta dernière action (réponse, dessin ou effacement) ; rappeler pour la précédente. Refuse si l'utilisateur a "
       "écrit depuis. Renvoie l'image du résultat.", carnet=CARNET)
def annuler(d, carnet=None):
    action, complet, image = d.annuler(carnet)
    return f"Annulé : {action}." + ("" if complet else " Il en reste peut-être une partie, regarde l'image."), image


@outil("Choisit le stylo de tes prochains traits. L'outil de l'utilisateur est remis automatiquement avant d'attendre son "
       "message. Inutile avant gommer. Prend quelques secondes. Couleurs grises à l'écran de la reMarkable 2, visibles à "
       "l'export.", requis=["outil"],
       outil={"type": "string", "enum": selection.TYPES + ["gomme"]},
       epaisseur={"type": "string", "enum": selection.EPAISSEURS, "description": "Sauf surligneur et gomme."},
       couleur={"type": "string", "enum": selection.COULEURS_PERMISES,
                "description": "Le choix dépend de l'outil ; surligneur : jaune, bleu, rose, orange, vert, gris."},
       carnet=CARNET)
def choisir_outil(d, outil, epaisseur=None, couleur=None, carnet=None):
    d.choisir_outil(outil, epaisseur, couleur, carnet)
    return f"Outil choisi : {outil}.", None


@outil("Fait défiler ou zoome la page affichée, sans rien écrire, et renvoie la nouvelle image : les anciennes positions ne "
       "valent plus. Zoomer sert à lire de petits caractères ; le trait ne devient pas plus fin. Le zoom est annulé avant "
       "d'attendre l'utilisateur. « normale » : 1.0x, en haut de la page. Environ 5 s.", requis=["action"],
       action={"type": "string", "enum": ["descendre", "monter", "zoomer", "normale"]},
       distance={"type": "integer", "minimum": 50, "maximum": 2000, "default": 600,
                 "description": f"Pour descendre ou monter, en pixels d'image ; un écran en fait {HAUTEUR // ECHELLE}."},
       facteur={"type": "number", "minimum": 1.5, "maximum": 5, "default": 2, "description": "Pour zoomer."},
       centre={**POINT, "description": "Pour zoomer : point de la dernière image à amener au milieu."},
       carnet=CARNET)
def deplacer_vue(d, action, distance=600, facteur=2, centre=None, carnet=None):
    nom, image = d.deplacer_vue(action, distance, facteur, centre, carnet)
    return f"Nouvelle vue de « {nom} » :", image
