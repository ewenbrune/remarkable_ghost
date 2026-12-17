"""Connexion SSH à la tablette, par USB si elle est branchée, sinon par le Wi-Fi."""
import os
import re
import socket
import subprocess
from pathlib import Path

USB = "10.11.99.1"
CACHE = Path("~/.cache/remarkable_ghost/wifi").expanduser()     # dernière adresse Wi-Fi, notée pendant une connexion USB
ECHEC_SSH = 255                             # code de ssh lui-même, et non de la commande lancée sur la tablette
_hote = None                                # choisi à la première commande, oublié si la connexion tombe


class ErreurTablette(Exception):
    """Refus ou échec à expliquer à l'utilisateur ; le message dit si quelque chose a été écrit."""


def _joignable(adresse, delai) -> bool:
    try:
        socket.create_connection((adresse, 22), delai).close()
        return True
    except OSError:
        return False


def _adresse_wifi() -> str | None:
    if adresse := os.environ.get("REMARKABLE_WIFI"):
        return adresse
    try:
        return CACHE.read_text().strip() or None
    except OSError:
        return None


def _noter_adresse_wifi() -> None:
    """La box peut changer l'adresse de la tablette : la relire à chaque connexion USB."""
    r = subprocess.run(_commande(f"root@{USB}") + ["ip -4 addr show wlan0"], stdin=subprocess.DEVNULL, capture_output=True)
    if m := re.search(rb"inet ([0-9.]+)/", r.stdout):
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(m[1].decode())
        except OSError:
            pass                            # tant pis : le Wi-Fi demandera REMARKABLE_WIFI


def _choisir() -> str:
    if hote := os.environ.get("REMARKABLE_HOTE"):
        return hote
    if _joignable(USB, 1):
        _noter_adresse_wifi()
        return f"root@{USB}"
    wifi = _adresse_wifi()
    if wifi and _joignable(wifi, 3):
        return f"root@{wifi}"
    raise ErreurTablette("tablette injoignable : la brancher en USB, ou l'allumer sur le même Wi-Fi que le PC"
                         + (f" (dernière adresse connue : {wifi})" if wifi else
                            ". Pour le Wi-Fi, la brancher une première fois pour noter son adresse"))


def _commande(hote) -> list[str]:
    return ["ssh", "-i", os.environ.get("REMARKABLE_CLE", "~/.ssh/remarkable_zk"),
            # Connexion partagée : 50 ms par commande au lieu de 330.
            "-o", "ControlMaster=auto", "-o", "ControlPath=~/.ssh/ghost-%C", "-o", "ControlPersist=120",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2",
            # Sur le Wi-Fi, exiger la clé d'hôte déjà connue par USB : aucune autre machine ne peut se faire passer pour elle.
            "-o", f"HostKeyAlias={USB}",
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=8", hote]


def commande_ssh() -> list[str]:
    """Commande SSH, réglable par REMARKABLE_CLE, REMARKABLE_WIFI et REMARKABLE_HOTE."""
    global _hote
    _hote = _hote or _choisir()
    return _commande(_hote)


def oublier_hote() -> None:
    """À appeler quand la connexion tombe : le câble a pu être débranché, ou rebranché."""
    global _hote
    _hote = None


def executer(commande: str) -> bytes:
    """Sortie d'une commande qui ne fait que lire : relancée une fois si la connexion est tombée."""
    for essai in (1, 2):
        r = subprocess.run(commande_ssh() + [commande], stdin=subprocess.DEVNULL, capture_output=True)
        if r.returncode != ECHEC_SSH:
            break
        oublier_hote()
    if r.returncode:
        raise ErreurTablette(f"échec SSH (code {r.returncode}) : {r.stderr.decode(errors='replace').strip()}")
    return r.stdout
