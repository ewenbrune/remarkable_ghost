"""Serveur MCP (stdio) : discuter avec Claude sur la tablette. Bibliothèque standard seulement."""
import base64
import json
import sys
import threading
import time

from . import __version__
from .appareil.connexion import ErreurTablette
from .dialogue import Dialogue
from .outils import OUTILS

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = """Ces outils permettent de discuter avec l'utilisateur sur sa reMarkable 2.
Boucle : repondre avec `attendre` = 300, qui écrit puis renvoie l'image du message suivant ; lis-la et
rappelle aussitôt repondre. attendre_message sert au premier message, ou si rien n'est arrivé.
Mode assistant : il est en veille au départ. L'utilisateur l'active, puis l'arrête, par un glissement à trois doigts
vers le haut ou le côté, qu'il confirme. En veille, ce qu'il écrit n'est pas pour toi et les outils d'attente ne le renvoient pas : rappelle
attendre_message avec `delai` = 600, sans rien écrire ni commenter, jusqu'à ce qu'un message arrive.
Trois doigts vers le bas ouvrent une feuille où il écrit une question sans toucher à son carnet, même en veille :
attendre_message la renvoie. Réponds-y par bulle, puis reprends où vous en étiez.
Pour commencer une discussion, appelle directement attendre_message et dis dans la conversation de faire ce geste.
Ensuite, l'utilisateur attend devant sa tablette : réponds vite, sans commenter entre deux appels.
Les images montrent l'écran réel, texte imprimé compris : sers-t'en pour parler du passage affiché.
Réponses très courtes, une à trois lignes d'environ 40 caractères, surtout dans un livre où la place manque.
Les explications longues vont dans la conversation. N'écris que si l'utilisateur a demandé à discuter
sur la tablette.
Pour corriger un exercice ou annoter un livre, dessiner place des formes où tu veux ; mets alors
`mon_calque` = true, pour que l'utilisateur puisse masquer tes notes. Pas pour discuter : c'est plus lent.
bulle répond par-dessus la page sans rien y écrire : plus lent que repondre, mais préférable dans un PDF plein.
demander y pose une question fermée et renvoie la réponse, oui ou non, donnée par deux boutons.
Si tu te trompes, annuler retire ta dernière action. Ne gomme l'écriture de l'utilisateur que s'il le demande."""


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

    def outil(self, ident, params):
        fonction, _ = OUTILS[params["name"]]
        try:
            with self.verrou_tablette:
                message, image = fonction(self.dialogue, **(params.get("arguments") or {}))
            contenu = [{"type": "text", "text": message}]
            if image:
                contenu.append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(image).decode()})
            self.envoyer(ident, result={"content": contenu})
        except (ErreurTablette, ValueError, OSError) as e:
            self.envoyer(ident, result={"content": [{"type": "text", "text": f"Erreur : {e}"}], "isError": True})
        except Exception as e:              # ne jamais laisser le client sans réponse
            self.envoyer(ident, error={"code": -32603, "message": f"{type(e).__name__} : {e}"})

    def veiller(self):
        """Entre deux outils, réagit aux boutons d'une bulle et aux gestes à trois doigts. Sinon, attendre s'en charge."""
        while True:
            time.sleep(0.2)
            if self.verrou_tablette.acquire(blocking=False):
                try:
                    self.dialogue.fermer_si_demande()
                    self.dialogue.suivre_geste()
                except (ErreurTablette, OSError):
                    time.sleep(1)           # tablette en veille ou hors de portée : le prochain outil le dira
                finally:
                    self.verrou_tablette.release()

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
            self.envoyer(ident, result={"tools": [definition for _, definition in OUTILS.values()]})
        elif methode == "tools/call" and params.get("name") in OUTILS:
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
    threading.Thread(target=serveur.veiller, daemon=True).start()
    for ligne in sys.stdin:
        if ligne.strip():
            try:
                m = json.loads(ligne)
            except ValueError:
                serveur.envoyer(None, error={"code": -32700, "message": "JSON invalide"})
                continue
            if isinstance(m, dict):
                serveur.traiter(m)
    with serveur.verrou_tablette:           # fin de la session : rendre sa vue, son calque et son outil à l'utilisateur
        if serveur.dialogue.feuille:
            serveur.dialogue.fermer_feuille(envoyer=False)
        serveur.dialogue.rendre_vue()
        serveur.dialogue.rendre_outil()


if __name__ == "__main__":
    main()
