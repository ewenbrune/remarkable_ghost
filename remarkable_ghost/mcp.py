"""Serveur MCP (stdio) : discuter avec Claude sur la tablette. Bibliothèque standard seulement."""
import base64
import json
import sys
import threading

from . import __version__
from .dialogue import Dialogue
from .tablette import ErreurTablette

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = """Ces outils permettent de discuter avec l'utilisateur sur sa reMarkable 2.
Boucle : attendre_message, lire l'image, repondre, puis attendre_message de nouveau.
Réponses courtes : l'écran contient une quinzaine de lignes d'environ 35 caractères. Les explications
longues vont dans la conversation. N'écris que si l'utilisateur a demandé à discuter sur la tablette.
Si un outil signale un manque de place, demande-lui de faire défiler la page."""

CARNET = {"type": "string", "description": "Nom exact du carnet. À omettre en général : par défaut, celui qui est ouvert à l'écran."}
OUTILS = [
    {"name": "lire_page", "annotations": {"readOnlyHint": True},
     "description": "Renvoie l'image entière de la page ouverte sur la tablette.",
     "inputSchema": {"type": "object", "properties": {"carnet": CARNET}}},
    {"name": "attendre_message", "annotations": {"readOnlyHint": True},
     "description": "Attend que l'utilisateur écrive puis s'arrête, et renvoie l'image de ce qui est nouveau "
                    "(avec un peu de contexte au-dessus). Si rien n'arrive, le dit : on peut rappeler l'outil.",
     "inputSchema": {"type": "object", "properties": {
         "carnet": CARNET,
         "delai": {"type": "integer", "minimum": 5, "maximum": 600, "default": 120,
                   "description": "Attente maximale, en secondes."},
         "silence": {"type": "integer", "minimum": 2, "maximum": 60, "default": 5,
                     "description": "Secondes sans changement avant de considérer le message terminé."}}}},
    {"name": "repondre", "annotations": {"readOnlyHint": False, "destructiveHint": False},
     "description": "Écrit un texte court au stylet, sous le dernier trait de la page affichée. Le carnet doit "
                    "être ouvert à l'écran, stylet levé. Prend environ 30 secondes et renvoie l'image du résultat. "
                    "Caractères : lettres, accents français, chiffres, ponctuation simple et + - = ≡ ≠ × · / ² ³ → ✓.",
     "inputSchema": {"type": "object", "required": ["message"], "properties": {
         "message": {"type": "string", "description": "Texte ; les retours à la ligne sont conservés."},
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
            carnet, image = d.lire(args.get("carnet"))
            return f"Page de « {carnet} ».", image
        if nom == "attendre_message":
            carnet, image = d.attendre(args.get("carnet"), min(int(args.get("delai", 120)), 600),
                                       int(args.get("silence", 5)))
            return (f"Nouveau message dans « {carnet} »." if image else
                    f"Rien de nouveau dans « {carnet} » pour l'instant."), image
        carnet, image = d.repondre(args["message"], args.get("carnet"))
        return f"Réponse écrite dans « {carnet} ». Vérifie sur l'image qu'elle est bien placée.", image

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


if __name__ == "__main__":
    main()
