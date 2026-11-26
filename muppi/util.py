"""Utilidades compartilhadas."""
import hashlib
import os
import re
import sys

VERSAO = "1.0.1"
RAIZ = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

APPS_MUSICA = ("spotify", "deezer", "tidal", "itunes", "applemusic", "zunemusic",
               "amazonmusic", "musicbee", "foobar", "winamp")
NAO_E_NAVEGADOR = ("spotify", "deezer", "tidal", "itunes", "applemusic", "zunemusic",
                   "vlc", "foobar", "musicbee", "winamp", "amazon")


class ErroApi(Exception):
    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.status = status


def log(*args):
    try:
        print(*args, flush=True)
    except Exception:
        pass


def caminho_recurso(rel: str) -> str:
    return os.path.join(RAIZ, *rel.split("/"))


def norm(texto: str) -> str:
    return re.sub(r"\W+", "", (texto or "").lower())


def chave_faixa(titulo: str, artista: str) -> str:
    return hashlib.sha1(f"{norm(titulo)}|{norm(artista)}".encode("utf-8")).hexdigest()[:24]


def pode_ser_youtube(app: str) -> bool:
    """True se a fonte provavelmente é um navegador (onde o conteúdo pode ser do YouTube)."""
    a = (app or "").lower()
    return not any(n in a for n in NAO_E_NAVEGADOR)
