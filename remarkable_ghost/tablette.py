"""Accès SSH à la tablette."""
import json
import os
import shutil
import subprocess

BASE = "/home/root/.local/share/remarkable/xochitl"


class ErreurTablette(Exception):
    pass


def commande_ssh() -> list[str]:
    """Commande SSH, réglable par REMARKABLE_SSH, REMARKABLE_CLE et REMARKABLE_HOTE.

    Sous WSL, le ssh.exe de Windows est préféré : il utilise la clé de Windows
    sans qu'il faille la copier dans Linux.
    """
    programme = os.environ.get("REMARKABLE_SSH") or ("ssh.exe" if shutil.which("ssh.exe") else "ssh")
    return [programme, "-i", os.environ.get("REMARKABLE_CLE", "~/.ssh/remarkable_zk"),
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=8",
            os.environ.get("REMARKABLE_HOTE", "root@10.11.99.1")]


def executer(commande: str) -> bytes:
    r = subprocess.run(commande_ssh() + [commande], stdin=subprocess.DEVNULL, capture_output=True)
    if r.returncode:
        raise ErreurTablette(f"échec SSH (code {r.returncode}) : {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def documents() -> list[dict]:
    """Identifiant, nom et date d'ouverture de chaque document."""
    brut = executer(f"cd {BASE} && grep -HE '\"(visibleName|lastOpened|type)\":' *.metadata").decode()
    docs: dict[str, dict] = {}
    for ligne in brut.splitlines():
        ident, reste = ligne.split(".metadata:", 1)
        docs.setdefault(ident, {"id": ident}).update(json.loads("{" + reste.strip().rstrip(",") + "}"))
    return [d for d in docs.values() if d.get("type") == "DocumentType"]


def derniere_page(carnet: str) -> tuple[bytes, int]:
    """Contenu de la dernière page modifiée du carnet, et son âge en secondes."""
    trouves = [d for d in documents() if d["visibleName"] == carnet]
    if len(trouves) != 1:
        raise ErreurTablette(f"{len(trouves)} document(s) nommé(s) « {carnet} » : il en faut exactement un")
    sortie = executer(f"cd {BASE} && F=$(ls -t {trouves[0]['id']}/*.rm 2>/dev/null | sed -n 1p); "
                      "[ -n \"$F\" ] || exit 0; echo $F; echo $(($(date +%s) - $(stat -c %Y $F)))").decode().split()
    if not sortie:
        raise ErreurTablette(f"« {carnet} » ne contient aucune page écrite")
    return executer(f"cat {BASE}/{sortie[0]}"), int(sortie[1])


def exiger_dernier_ouvert(carnet: str) -> None:
    """Refuse si un autre document a été ouvert plus récemment.

    Attention : cela ne prouve pas que le carnet est affiché à cet instant.
    """
    dernier = max(documents(), key=lambda d: int(d.get("lastOpened") or 0))
    if dernier["visibleName"] != carnet:
        raise ErreurTablette(f"REFUS : dernier document ouvert = « {dernier['visibleName']} », attendu « {carnet} »")
