"""Ponto de entrada do MUppi: servidor local, rastreador, atalhos, IA em segundo plano e overlay."""
import argparse
import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
import urllib.request
import webbrowser
from http.server import ThreadingHTTPServer

from . import lyrics, rotas_extra  # noqa: F401  (rotas_extra registra as rotas da API)
from .ai import Enriquecedor
from .db import Ajustes, Banco, backup_auto
from .hotkeys import Atalhos
from .server import CTX, Handler
from .tracker import Rastreador
from .visualizer import Analisador
from .util import VERSAO, log
from .winmedia import thread_leitora


def achar_navegador():
    candidatos = []
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidatos += [os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                           os.path.join(base, r"Google\Chrome\Application\chrome.exe")]
    return next((c for c in candidatos if os.path.exists(c)), None) or shutil.which("msedge") or shutil.which("chrome")


def abrir_janela(url):
    """Abre a interface numa janela própria (modo app do Edge/Chrome, sem barra de endereço)."""
    nav = achar_navegador()
    if nav:
        try:
            subprocess.Popen([nav, "--app=" + url, "--window-size=1280,820"])
            return
        except Exception:
            pass
    webbrowser.open(url)


def pasta_de_dados(arg):
    if arg or os.environ.get("MUPPI_PASTA"):
        return arg or os.environ["MUPPI_PASTA"]
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    novo, antigo = os.path.join(base, "MUppi"), os.path.join(base, "MusicHub")
    if not os.path.exists(novo) and os.path.isdir(antigo):      # migra os dados da versão "Music Hub"
        try:
            shutil.move(antigo, novo)
        except Exception:
            return antigo
    return novo


def instancia_existente(pasta):
    try:
        with open(os.path.join(pasta, "servidor.json"), encoding="utf-8") as f:
            d = json.load(f)
        with urllib.request.urlopen(f"http://127.0.0.1:{d['porta']}/api/ping?t={d['token']}", timeout=1.5) as r:
            return d if r.status == 200 else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description="MUppi")
    ap.add_argument("--sem-janela", action="store_true", help="só rastreia e mostra o overlay, sem abrir a janela")
    ap.add_argument("--encerrar", action="store_true", help="encerra o MUppi que estiver rodando")
    ap.add_argument("--pasta", help="pasta de dados (padrão: %%APPDATA%%\\MUppi)")
    args = ap.parse_args()

    pasta = pasta_de_dados(args.pasta)
    os.makedirs(pasta, exist_ok=True)
    existente = instancia_existente(pasta)
    if args.encerrar:
        if existente:
            req = urllib.request.Request(f"http://127.0.0.1:{existente['porta']}/api/sair?t={existente['token']}",
                                         data=b"{}", method="POST", headers={"X-Token": existente["token"]})
            try:
                urllib.request.urlopen(req, timeout=3)
            except Exception:
                pass
        return
    if existente:
        if not args.sem_janela:
            abrir_janela(f"http://127.0.0.1:{existente['porta']}/?t={existente['token']}")
        return

    banco = Banco(os.path.join(pasta, "biblioteca.db"))
    ajustes = Ajustes(banco)
    try:
        backup_auto(banco, pasta)
    except Exception as e:
        log("backup automático falhou:", e)
    lyrics.configurar(os.path.join(pasta, "letras"))
    # O Claude só traduz letras se o usuário ligou a IA, a tradução por IA e cadastrou a própria chave.
    lyrics.CLAUDE_CFG = lambda: ((ajustes.get("claude_chave"), ajustes.get("claude_modelo"))
                                 if (ajustes.get("ia_claude") and ajustes.get("ia_traducao") and ajustes.get("claude_chave")) else None)
    analisador = Analisador()

    fila_controle, fila_cmd = queue.Queue(), queue.Queue()
    enriq = Enriquecedor(banco, ajustes)
    rastreador = Rastreador(banco, os.path.join(pasta, "capas"), ao_nova_faixa=enriq.nova_faixa)
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    servidor.daemon_threads = True
    token, porta = secrets.token_urlsafe(18), servidor.server_address[1]
    url = f"http://127.0.0.1:{porta}/?t={token}"
    arq_lock = os.path.join(pasta, "servidor.json")

    def encerrar():
        try:
            rastreador.finalizar()
        except Exception:
            pass
        try:
            os.remove(arq_lock)
        except OSError:
            pass
        os._exit(0)

    atalhos = Atalhos(ajustes, fila_cmd)
    CTX.banco, CTX.rastreador, CTX.fila, CTX.cmd = banco, rastreador, fila_controle, fila_cmd
    CTX.ajustes, CTX.enriq, CTX.atalhos, CTX.analisador = ajustes, enriq, atalhos, analisador
    CTX.token, CTX.porta, CTX.pasta, CTX.encerrar = token, porta, pasta, encerrar
    CTX.abrir_janela = lambda: abrir_janela(url)

    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    with open(arq_lock, "w", encoding="utf-8") as f:
        json.dump({"porta": porta, "token": token, "pid": os.getpid()}, f)
    threading.Thread(target=thread_leitora, args=(rastreador, fila_controle), daemon=True).start()
    atalhos.iniciar()

    log(f"MUppi {VERSAO} rodando. Dados em: {pasta}")
    if not args.sem_janela:
        abrir_janela(url)

    # O overlay (Tkinter) precisa rodar na thread principal.
    try:
        import tkinter as tk
        from .overlay import Overlay
        root = tk.Tk()
        Overlay(root, ajustes, rastreador, lyrics.Servico(), fila_cmd, fila_controle,
                os.path.join(pasta, "capas"), CTX.abrir_janela, encerrar, analisador)
        root.mainloop()
    except Exception as e:
        log("overlay indisponível:", e)
        try:
            while True:                       # sem overlay: só mantém o processo vivo
                cmd = fila_cmd.get()
                if cmd == "sair":
                    break
                if cmd == "janela":
                    abrir_janela(url)
                if cmd in ("pausar", "proxima", "anterior"):
                    fila_controle.put((cmd, None))
        except KeyboardInterrupt:
            pass
    finally:
        encerrar()
