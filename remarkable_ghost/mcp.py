"""Serveur MCP (stdio) : discuter avec Claude sur la tablette. Bibliothèque standard seulement."""
import base64
import json
import sys
import threading

from . import __version__, barre
from .dialogue import Dialogue
from .tablette import ErreurTablette

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = """Ces outils permettent de discuter avec l'utilisateur sur sa reMarkable 2.
Boucle : repondre avec `attendre` = 300, qui écrit puis renvoie l'image du message suivant ; lis-la et
rappelle aussitôt repondre. attendre_message sert au premier message, ou si rien n'est arrivé.
L'utilisateur attend devant sa tablette : réponds vite, sans commenter entre deux appels.
Les images montrent l'écran réel, texte imprimé compris : sers-t'en pour parler du passage affiché.
Réponses très courtes, une à trois lignes d'environ 40 caractères, surtout dans un livre où la place manque.
Les explications longues vont dans la conversation. N'écris que si l'utilisateur a demandé à discuter
sur la tablette.
Pour corriger un exercice ou expliquer par un schéma, dessiner place des formes où tu veux.
Si tu te trompes, annuler retire ta dernière action. Ne gomme l'écriture de l'utilisateur que s'il le demande."""

CARNET = {"type": "string", "description": "Nom exact du document attendu : refuse d'écrire si un autre est ouvert. Facultatif."}
OUTILS = [
    {"name": "lire_page", "annotations": {"readOnlyHint": True},
     "description": "Renvoie l'image de l'écran de la tablette, texte imprimé compris.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "attendre_message", "annotations": {"readOnlyHint": True},
     "description": "Attend que l'utilisateur écrive puis s'arrête, et renvoie l'image de l'écran. Si rien n'arrive, le dit : on peut rappeler l'outil.",
     "inputSchema": {"type": "object", "properties": {
         "delai": {"type": "integer", "minimum": 5, "maximum": 600, "default": 120,
                   "description": "Attente maximale, en secondes."},
         "silence": {"type": "number", "minimum": 1, "maximum": 60, "default": 2.5,
                     "description": "Secondes sans changement avant de considérer le message terminé."}}}},
    {"name": "repondre", "annotations": {"readOnlyHint": False, "destructiveHint": False},
     "description": "Écrit un texte court au stylet dans une zone vide de l'écran, si possible sous le dernier "
                    "message. Le document doit être ouvert, stylet levé. Avec `attendre`, renvoie ensuite l'image du message suivant. "
                    "Caractères : lettres, accents français, chiffres, ponctuation simple et + - = ≡ ≠ × · / ² ³ → ✓.",
     "inputSchema": {"type": "object", "required": ["message"], "properties": {
         "message": {"type": "string", "description": "Texte ; les retours à la ligne sont conservés."},
         "attendre": {"type": "integer", "minimum": 0, "maximum": 600, "default": 0,
                      "description": "Après l'écriture, secondes d'attente du message suivant. 300 pour discuter."},
         "carnet": CARNET}}},
    {"name": "dessiner", "annotations": {"readOnlyHint": False, "destructiveHint": False},
     "description": "Dessine au stylet sur la page affichée : entourer, souligner, relier, faire un schéma ou une "
                    "courbe. Positions en pixels de la dernière image reçue (702 × 936, origine en haut à gauche), "
                    "donc appeler lire_page avant si besoin. Peut recouvrir ce qui est écrit : viser avec soin ; au moins un trait doit passer dans le vide. "
                    "Renvoie l'image du résultat, à vérifier.",
     "inputSchema": {"type": "object", "required": ["formes"], "properties": {
         "formes": {"type": "array", "minItems": 1, "maxItems": 100, "items": {
             "type": "object", "required": ["forme", "points"], "properties": {
                 "forme": {"type": "string", "enum": ["ligne", "fleche", "rectangle", "ellipse", "courbe", "texte"]},
                 "points": {"type": "array", "minItems": 1, "maxItems": 300,
                            "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            "description": "ligne, fleche : points reliés, la pointe au dernier. rectangle, ellipse : "
                                           "deux coins opposés du cadre. courbe : points où passer, au moins 3. "
                                           "texte : un point, début de la ligne de base."},
                 "texte": {"type": "string", "description": "Pour « texte » : une ligne."},
                 "hauteur": {"type": "number", "minimum": 8, "maximum": 100, "default": 20,
                             "description": "Pour « texte » : hauteur des majuscules."}}}},
         "carnet": CARNET}}},
    {"name": "gommer", "annotations": {"readOnlyHint": False, "destructiveHint": True},
     "description": "Efface au lasso toute l'encre d'une ou plusieurs zones de la page affichée. Coupe net sur le contour : un trait "
                    "à cheval n'est effacé que dans la zone. Positions en pixels de la dernière image reçue, comme dessiner, avec x > 60. "
                    "N'efface pas le texte imprimé. L'outil de l'utilisateur est remis ensuite. Renvoie l'image du résultat.",
     "inputSchema": {"type": "object", "required": ["zones"], "properties": {
         "zones": {"type": "array", "minItems": 1, "maxItems": 20,
                   "items": {"type": "array", "minItems": 2, "maxItems": 100,
                             "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
                   "description": "Chaque zone : deux coins opposés d'un rectangle, ou au moins trois points d'un contour "
                                  "libre, fermé automatiquement, pour passer entre des textes à garder."},
         "carnet": CARNET}}},
    {"name": "annuler", "annotations": {"readOnlyHint": False, "destructiveHint": False},
     "description": "Annule ta dernière action (réponse, dessin ou effacement) ; rappeler pour la précédente. Refuse si "
                    "l'utilisateur a écrit depuis. Renvoie l'image du résultat.",
     "inputSchema": {"type": "object", "properties": {"carnet": CARNET}}},
    {"name": "choisir_outil", "annotations": {"readOnlyHint": False, "destructiveHint": False},
     "description": "Choisit le stylo de tes prochains traits. L'outil de l'utilisateur est remis automatiquement avant "
                    "d'attendre son message. Inutile avant gommer. Prend quelques secondes. Couleurs grises à l'écran de "
                    "la reMarkable 2, visibles à l'export.",
     "inputSchema": {"type": "object", "required": ["outil"], "properties": {
         "outil": {"type": "string", "enum": barre.TYPES + ["gomme"]},
         "epaisseur": {"type": "string", "enum": barre.EPAISSEURS, "description": "Sauf surligneur et gomme."},
         "couleur": {"type": "string", "enum": sorted((set(barre.COULEURS) | set(barre.COULEURS_OMBRAGE)
                                                      | set(barre.COULEURS_SURLIGNEUR)) - {"blanc"}),
                     "description": "Le choix dépend de l'outil ; surligneur : jaune, bleu, rose, orange, vert, gris."},
         "carnet": CARNET}}},
]


class Serveur:
    def __init__(self, sortie=None):
        self.dialogue = Dialogue()
        self.sortie = sortie or sys.stdout
        self.verrou_sortie = threading.Lock()
        self.verrou_tablette = threading.Lock()

    def envoyer(self, ident, **corps):
        with self.verrou_sortie:
            self.sortie.write(json.dumps({"jsonrpc": "2.0", "id": ident, **corps}) + "\n")
            self.sortie.flush()

    def appeler(self, nom, args):
        d = self.dialogue
        if nom == "lire_page":
            nom, image = d.lire()
            return (f"Écran : « {nom} »." if nom else "Écran : aucun document ouvert."), image
        if nom == "dessiner":
            titre, image = d.dessiner(args["formes"], args.get("carnet"))
            return f"Dessin tracé dans « {titre} ». Vérifie sur l'image qu'il est bien placé.", image
        if nom == "gommer":
            titre, image = d.gommer(args["zones"], args.get("carnet"))
            return f"Effacé dans « {titre} ». Vérifie le résultat sur l'image.", image
        if nom == "annuler":
            action, complet, image = d.annuler(args.get("carnet"))
            return f"Annulé : {action}." + ("" if complet else " Il en reste peut-être une partie, regarde l'image."), image
        if nom == "choisir_outil":
            d.choisir_outil(args["outil"], args.get("epaisseur"), args.get("couleur"), args.get("carnet"))
            return f"Outil choisi : {args['outil']}.", None
        debut, attente = "", args.get("delai", 120)
        if nom == "repondre":
            nom, dessous = d.repondre(args["message"], args.get("carnet"))
            debut = f"Réponse écrite dans « {nom} »" + (". " if dessous else ", au-dessus faute de place en dessous. ")
            attente = args.get("attendre", 0)
            if not attente:
                return debut, None
        image = d.attendre(min(int(attente), 600), float(args.get("silence", 2.5)))
        return debut + ("Nouveau message :" if image else "Rien de nouveau pour l'instant."), image

    def outil(self, ident, params):
        try:
            with self.verrou_tablette:
                message, image = self.appeler(params["name"], params.get("arguments") or {})
            contenu = [{"type": "text", "text": message}]
            if image:
                contenu.append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(image).decode()})
            self.envoyer(ident, result={"content": contenu})
        except (ErreurTablette, ValueError, OSError) as e:
            self.envoyer(ident, result={"content": [{"type": "text", "text": f"Erreur : {e}"}], "isError": True})
        except Exception as e:              # ne jamais laisser le client sans réponse
            self.envoyer(ident, error={"code": -32603, "message": f"{type(e).__name__} : {e}"})

    def traiter(self, m):
        ident, methode, params = m.get("id"), m.get("method"), m.get("params") or {}
        if ident is None or methode is None:
            return None                     # notification ou réponse : rien à renvoyer
        if methode == "initialize":
            version = params.get("protocolVersion")
            self.envoyer(ident, result={
                "protocolVersion": version if version in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}}, "instructions": INSTRUCTIONS,
                "serverInfo": {"name": "remarkable-ghost", "version": __version__}})
        elif methode == "ping":
            self.envoyer(ident, result={})
        elif methode == "tools/list":
            self.envoyer(ident, result={"tools": OUTILS})
        elif methode == "tools/call" and params.get("name") in {o["name"] for o in OUTILS}:
            fil = threading.Thread(target=self.outil, args=(ident, params), daemon=True)
            fil.start()
            return fil
        elif methode == "tools/call":
            self.envoyer(ident, error={"code": -32602, "message": f"outil inconnu : {params.get('name')}"})
        else:
            self.envoyer(ident, error={"code": -32601, "message": f"méthode inconnue : {methode}"})
        return None


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    serveur = Serveur()
    for ligne in sys.stdin:
        if ligne.strip():
            try:
                m = json.loads(ligne)
            except ValueError:
                serveur.envoyer(None, error={"code": -32700, "message": "JSON invalide"})
                continue
            if isinstance(m, dict):
                serveur.traiter(m)
    with serveur.verrou_tablette:           # fin de la session : rendre son outil à l'utilisateur
        serveur.dialogue._rendre_outil()


if __name__ == "__main__":
    main()
