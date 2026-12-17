"""Accès SSH à la tablette."""
import json
import os
import subprocess

BASE = "/home/root/.local/share/remarkable/xochitl"


class ErreurTablette(Exception):
    pass


def commande_ssh() -> list[str]:
    """Commande SSH, réglable par REMARKABLE_CLE et REMARKABLE_HOTE."""
    return ["ssh", "-i", os.environ.get("REMARKABLE_CLE", "~/.ssh/remarkable_zk"),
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


def ouverture(doc: dict) -> int:
    return int(doc.get("lastOpened") or 0)


def trouver(carnet: str | None = None) -> dict:
    """Document portant ce nom exact ; sans nom, le dernier ouvert."""
    docs = documents()
    if carnet is None:
        return max(docs, key=ouverture)
    trouves = [d for d in docs if d["visibleName"] == carnet]
    if len(trouves) != 1:
        raise ErreurTablette(f"{len(trouves)} document(s) nommé(s) « {carnet} » : il en faut exactement un")
    return trouves[0]


def page_recente(doc: dict) -> tuple[str, int, int]:
    """Dernière page modifiée : (chemin, date d'enregistrement, âge en secondes)."""
    sortie = executer(f"cd {BASE} && F=$(ls -t {doc['id']}/*.rm 2>/dev/null | sed -n 1p); "
                      "[ -n \"$F\" ] || exit 0; echo $F $(stat -c %Y $F) $(date +%s)").decode().split()
    if not sortie:
        raise ErreurTablette(f"« {doc['visibleName']} » ne contient aucune page écrite")
    return sortie[0], int(sortie[1]), int(sortie[2]) - int(sortie[1])


def contenu(chemin: str) -> bytes:
    return executer(f"cat {BASE}/{chemin}")


def exiger_dernier_ouvert(carnet: str) -> None:
    """Refuse si un autre document a été ouvert plus récemment.

    Attention : cela ne prouve pas que le carnet est affiché à cet instant.
    """
    dernier = max(documents(), key=ouverture)
    if dernier["visibleName"] != carnet:
        raise ErreurTablette(f"REFUS : dernier document ouvert = « {dernier['visibleName']} », attendu « {carnet} »")
