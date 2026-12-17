"""Documents de la tablette, et celui qui est à l'écran d'après son journal."""
import json
import re
from typing import NamedTuple

from .connexion import ErreurTablette, executer

BASE = "/home/root/.local/share/remarkable/xochitl"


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


class Affichage(NamedTuple):
    """Ce que le journal de la tablette dit du document à l'écran."""
    connu: bool                 # False si le journal ne dit rien (effacé, autre version du logiciel)
    ident: str | None = None    # None si aucun document n'est ouvert
    depuis: float = 0           # heure d'ouverture
    page: str | None = None     # page montrée à l'ouverture


def analyser_journal(journal: str) -> Affichage:
    etat, orpheline = Affichage(False), None
    for ligne in journal.splitlines():
        if m := re.search(r"Opening document in \S+ mode: ([0-9a-f-]{36})", ligne):
            etat = Affichage(True, m[1], float(ligne.split()[0]), orpheline)
            orpheline = None
        elif m := re.search(r"worker on ([0-9a-f-]{36}) +now exiting", ligne):
            if not etat.connu or m[1] == etat.ident:
                etat = Affichage(True)
        elif m := re.search(r"loaded pageId=([0-9a-f-]{36})", ligne):
            # La page montrée est chargée la première, ses voisines ensuite ; la ligne
            # « loaded » peut précéder de peu la ligne « Opening ».
            if etat.ident and etat.page is None:
                etat = etat._replace(page=m[1])
            elif not etat.ident:
                orpheline = m[1]
    return etat


def affichage() -> Affichage:
    return analyser_journal(executer(
        "journalctl -u xochitl -b --no-pager -o short-unix 2>/dev/null | "
        "grep -E 'Opening document in|now exiting|loaded pageId=' | tail -n 500").decode(errors="replace"))


def trouver(carnet: str | None = None) -> dict:
    """Document portant ce nom exact ; sans nom, celui qui est à l'écran, sinon le dernier ouvert."""
    docs = documents()
    if carnet is None:
        ident = affichage().ident
        return next((d for d in docs if d["id"] == ident), None) or max(docs, key=ouverture)
    trouves = [d for d in docs if d["visibleName"] == carnet]
    if len(trouves) != 1:
        raise ErreurTablette(f"{len(trouves)} document(s) nommé(s) « {carnet} » : il en faut exactement un")
    return trouves[0]


def page_recente(doc: dict) -> tuple[str, int, int]:
    """Dernière page modifiée : (chemin, date d'enregistrement, âge) ; ("", 0, 0) si le carnet est vierge."""
    sortie = executer(f"cd {BASE} && F=$(ls -t {doc['id']}/*.rm 2>/dev/null | sed -n 1p); "
                      "[ -n \"$F\" ] || exit 0; echo $F $(stat -c %Y $F) $(date +%s)").decode().split()
    if not sortie:
        return "", 0, 0
    return sortie[0], int(sortie[1]), int(sortie[2]) - int(sortie[1])


def contenu(chemin: str) -> bytes:
    return executer(f"cat {BASE}/{chemin}")


def est_un_carnet(doc: dict) -> bool:
    """Faux pour un PDF ou un livre."""
    return json.loads(contenu(f"{doc['id']}.content")).get("fileType") == "notebook"


def pages_recentes(doc: dict, nombre: int = 8):
    """Contenu des dernières pages modifiées, la plus récente d'abord."""
    for chemin in executer(f"cd {BASE} && ls -t {doc['id']}/*.rm 2>/dev/null | sed -n 1,{nombre}p; true").decode().split():
        yield contenu(chemin)


def un_document_est_affiche() -> bool:
    """Faux seulement si le journal dit que rien n'est ouvert."""
    a = affichage()
    return bool(a.ident) or not a.connu


def nom_affiche() -> str | None:
    return trouver()["visibleName"] if un_document_est_affiche() else None


def exiger_affiche(doc: dict) -> None:
    """Refuse si ce document n'est pas ouvert à l'écran.

    Si le journal ne dit rien, vérifie au moins que c'est le dernier ouvert.
    """
    a = affichage()
    if a.connu and a.ident is None:
        raise ErreurTablette(f"REFUS : aucun carnet n'est ouvert à l'écran, attendu « {doc['visibleName']} »")
    docs = documents()
    ouvert = next((d for d in docs if d["id"] == a.ident), None) or max(docs, key=ouverture)
    if ouvert["id"] != doc["id"]:
        raise ErreurTablette(f"REFUS : carnet ouvert = « {ouvert['visibleName']} », attendu « {doc['visibleName']} »")
