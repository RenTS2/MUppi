"""API HTTP local (127.0.0.1) usada pela interface do MUppi."""
import json
import os
import re
import secrets
import threading
import time
import types
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler

from .db import backup_zip
from .lyrics import achar_video_youtube
from .queries import (MIN_SEGUNDOS_PADRAO, TIPO, _faixa_dict, consulta_biblioteca, consulta_historico,
                      consulta_playlist, consulta_playlists, consulta_resumo)
from .util import ErroApi, caminho_recurso, chave_faixa, log

# ================================= API =================================
CTX = types.SimpleNamespace(banco=None, rastreador=None, fila=None, token="", porta=0, pasta="", encerrar=None,
                            ajustes=None, enriq=None, atalhos=None, cmd=None, overlay_cmd=None, abrir_janela=None)
ROTAS = []


def rota(metodo, padrao):
    def deco(fn):
        ROTAS.append((metodo, re.compile("^" + padrao + "$"), fn))
        return fn
    return deco


def _int(v, nome="id"):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ErroApi(f"Valor inválido para {nome}.")


def _q1(query, chave, padrao=""):
    return (query.get(chave) or [padrao])[0]


@rota("GET", r"ping")
def api_ping(query, corpo):
    return {"ok": True}


@rota("GET", r"agora")
def api_agora(query, corpo):
    return CTX.rastreador.snapshot()


@rota("POST", r"controle")
def api_controle(query, corpo):
    cmd = corpo.get("cmd")
    if cmd not in ("pausar", "proxima", "anterior", "seek"):
        raise ErroApi("Comando desconhecido.")
    CTX.fila.put((cmd, corpo.get("valor")))
    return {"ok": True}


@rota("GET", r"resumo")
def api_resumo(query, corpo):
    return consulta_resumo(CTX.banco, _q1(query, "periodo", "7d"))


@rota("GET", r"biblioteca")
def api_biblioteca(query, corpo):
    return consulta_biblioteca(CTX.banco, _q1(query, "tipo", "todas"), _q1(query, "q"), _q1(query, "ordem", "recentes"),
                               _q1(query, "genero"), _q1(query, "regiao"))


@rota("GET", r"historico")
def api_historico(query, corpo):
    return consulta_historico(CTX.banco, min(_int(_q1(query, "limite", "300"), "limite"), 1000),
                              _int(_q1(query, "offset", "0"), "offset"), _q1(query, "videos") == "1")


@rota("GET", r"faixa/(\d+)")
def api_faixa(query, corpo, fid):
    f = CTX.banco.um(f"SELECT f.id, f.titulo, f.artista, f.duracao, f.capa, f.video_id, {TIPO} AS tipo, f.motivos, f.genero, f.regiao, f.cat_fonte, f.app "
                     f"FROM faixas f WHERE f.id=?", (int(fid),))
    if not f:
        raise ErroApi("Faixa não encontrada.", 404)
    return _faixa_dict(f)


@rota("POST", r"faixa/tipo")
def api_tipo(query, corpo):
    b, fid, tipo = CTX.banco, _int(corpo.get("id")), corpo.get("tipo")
    if tipo not in ("musica", "video"):
        raise ErroApi("Tipo inválido.")
    f = b.um("SELECT artista FROM faixas WHERE id=?", (fid,))
    if not f:
        raise ErroApi("Faixa não encontrada.", 404)
    if corpo.get("canal") and f["artista"]:
        b.x("INSERT INTO canal_regras(canal, tipo) VALUES(?,?) ON CONFLICT(canal) DO UPDATE SET tipo=excluded.tipo",
            (f["artista"].lower(), tipo))
        b.x("UPDATE faixas SET tipo_manual=? WHERE LOWER(artista)=?", (tipo, f["artista"].lower()))
    else:
        b.x("UPDATE faixas SET tipo_manual=? WHERE id=?", (tipo, fid))
    CTX.rastreador.invalidar()
    return {"ok": True}


@rota("POST", r"faixa/abrir")
def api_abrir(query, corpo):
    b = CTX.banco
    f = b.um("SELECT * FROM faixas WHERE id=?", (_int(corpo.get("id")),))
    if not f:
        raise ErroApi("Faixa não encontrada.", 404)
    vid = f["video_id"]
    if not vid:
        try:
            vid = achar_video_youtube(f["titulo"], f["artista"], f["duracao"] or 0)
        except Exception:
            vid = None
        if vid:
            b.x("UPDATE faixas SET video_id=? WHERE id=?", (vid, f["id"]))
    url = ("https://www.youtube.com/watch?v=" + vid if vid else
           "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(f"{f['titulo']} {f['artista']}"))
    webbrowser.open(url)
    return {"url": url, "exato": bool(vid)}


@rota("GET", r"playlists")
def api_playlists(query, corpo):
    return consulta_playlists(CTX.banco)


@rota("GET", r"playlists/(\d+)")
def api_playlist(query, corpo, pid):
    return consulta_playlist(CTX.banco, int(pid))


@rota("POST", r"playlists/criar")
def api_pl_criar(query, corpo):
    nome = (corpo.get("nome") or "").strip()[:80]
    if not nome:
        raise ErroApi("Dê um nome para a playlist.")
    pid = CTX.banco.x("INSERT INTO playlists(nome, criada) VALUES(?,?)", (nome, time.time()))
    if corpo.get("faixa_id"):
        _pl_adicionar(pid, _int(corpo["faixa_id"], "faixa_id"))
    return {"id": pid}


def _pl_adicionar(pid, fid):
    b = CTX.banco
    if not b.um("SELECT 1 AS x FROM playlists WHERE id=?", (pid,)):
        raise ErroApi("Playlist não encontrada.", 404)
    if not b.um("SELECT 1 AS x FROM faixas WHERE id=?", (fid,)):
        raise ErroApi("Faixa não encontrada.", 404)
    b.x("INSERT OR IGNORE INTO playlist_faixas(playlist_id, faixa_id, posicao) VALUES(?,?,"
        "COALESCE((SELECT MAX(posicao)+1 FROM playlist_faixas WHERE playlist_id=?),0))", (pid, fid, pid))


@rota("POST", r"playlists/(\d+)/adicionar")
def api_pl_adicionar(query, corpo, pid):
    ids = corpo.get("faixas") or [corpo.get("faixa_id")]
    for fid in ids:
        _pl_adicionar(int(pid), _int(fid, "faixa_id"))
    return {"ok": True}


@rota("POST", r"playlists/(\d+)/remover")
def api_pl_remover(query, corpo, pid):
    CTX.banco.x("DELETE FROM playlist_faixas WHERE playlist_id=? AND faixa_id=?", (int(pid), _int(corpo.get("faixa_id"))))
    return {"ok": True}


@rota("POST", r"playlists/(\d+)/ordem")
def api_pl_ordem(query, corpo, pid):
    ids = [_int(i) for i in corpo.get("ids", [])]
    CTX.banco.lote([("UPDATE playlist_faixas SET posicao=? WHERE playlist_id=? AND faixa_id=?", (i, int(pid), fid))
                    for i, fid in enumerate(ids)])
    return {"ok": True}


@rota("POST", r"playlists/(\d+)/renomear")
def api_pl_renomear(query, corpo, pid):
    nome = (corpo.get("nome") or "").strip()[:80]
    if not nome:
        raise ErroApi("Dê um nome para a playlist.")
    CTX.banco.x("UPDATE playlists SET nome=? WHERE id=?", (nome, int(pid)))
    return {"ok": True}


@rota("POST", r"playlists/(\d+)/excluir")
def api_pl_excluir(query, corpo, pid):
    CTX.banco.x("DELETE FROM playlists WHERE id=?", (int(pid),))
    return {"ok": True}


@rota("GET", r"playlists/(\d+)/exportar")
def api_pl_exportar(query, corpo, pid):
    p = consulta_playlist(CTX.banco, int(pid))
    return {"formato": "music-hub-playlist", "versao": 1, "nome": p["nome"],
            "faixas": [{"titulo": f["titulo"], "artista": f["artista"], "duracao": f["duracao"],
                        "video_id": f["video_id"]} for f in p["faixas"]]}


@rota("POST", r"playlists/importar")
def api_pl_importar(query, corpo):
    b = CTX.banco
    if corpo.get("formato") != "music-hub-playlist":
        raise ErroApi("Este arquivo não é uma playlist do Music Hub.")
    nome = (corpo.get("nome") or "Playlist importada").strip()[:80]
    pid = b.x("INSERT INTO playlists(nome, criada) VALUES(?,?)", (nome, time.time()))
    novas = 0
    for item in corpo.get("faixas", []):
        titulo, artista = (item.get("titulo") or "").strip(), (item.get("artista") or "").strip()
        if not titulo:
            continue
        chave = chave_faixa(titulo, artista)
        f = b.um("SELECT id FROM faixas WHERE chave=?", (chave,))
        if not f:
            fid = b.x("INSERT INTO faixas(chave,titulo,artista,duracao,tipo_auto,tipo_manual,motivos,video_id,primeira_vez) "
                      "VALUES(?,?,?,?,?,?,?,?,?)",
                      (chave, titulo, artista, float(item.get("duracao") or 0), "musica", "musica",
                       json.dumps(["importada de uma playlist"], ensure_ascii=False), item.get("video_id"), time.time()))
            novas += 1
        else:
            fid = f["id"]
        _pl_adicionar(pid, fid)
    return {"id": pid, "novas": novas}


@rota("POST", r"backup")
def api_backup(query, corpo):
    return {"arquivo": backup_zip(CTX.banco, CTX.pasta)}


@rota("POST", r"pasta")
def api_pasta(query, corpo):
    try:
        os.startfile(CTX.pasta)  # type: ignore[attr-defined]  (só no Windows)
    except Exception:
        pass
    return {"ok": True}


@rota("POST", r"sair")
def api_sair(query, corpo):
    threading.Timer(0.3, CTX.encerrar).start()
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def _enviar(self, status, dados: bytes, tipo="application/json; charset=utf-8", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)

    def _json(self, obj, status=200):
        self._enviar(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                     extra={"Cache-Control": "no-store"})

    def _autorizado(self, query):
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{CTX.porta}", f"localhost:{CTX.porta}"):
            return False
        token = self.headers.get("X-Token") or _q1(query, "t")
        return secrets.compare_digest(token or "", CTX.token)

    def _tratar(self, metodo):
        url = urllib.parse.urlparse(self.path)
        query, caminho = urllib.parse.parse_qs(url.query), url.path
        if not self._autorizado(query):
            return self._enviar(403, b"acesso negado", "text/plain; charset=utf-8")
        try:
            if metodo == "GET" and caminho == "/":
                with open(caminho_recurso("muppi/ui/index.html"), "rb") as f:
                    return self._enviar(200, f.read(), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            if metodo == "GET" and caminho in ("/logo.png", "/marca.png"):
                arq = caminho_recurso("assets/muppi_logo.png" if caminho == "/logo.png" else "assets/muppi_marca.png")
                with open(arq, "rb") as f:
                    return self._enviar(200, f.read(), "image/png", {"Cache-Control": "max-age=86400"})
            m = re.fullmatch(r"/capa/(\d+)", caminho)
            if metodo == "GET" and m:
                arq = os.path.join(CTX.pasta, "capas", f"{int(m.group(1))}.jpg")
                if not os.path.isfile(arq):
                    return self._enviar(404, b"", "text/plain")
                with open(arq, "rb") as f:
                    return self._enviar(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if caminho.startswith("/api/"):
                corpo = {}
                if metodo == "POST":
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 20_000_000:
                        raise ErroApi("Arquivo grande demais.", 413)
                    corpo = json.loads(self.rfile.read(n) or b"{}")
                alvo = caminho[5:]
                for met, padrao, fn in ROTAS:
                    achou = padrao.match(alvo)
                    if met == metodo and achou:
                        return self._json(fn(query, corpo, *achou.groups()))
                raise ErroApi("Rota não encontrada.", 404)
            return self._enviar(404, b"nao encontrado", "text/plain")
        except ErroApi as e:
            self._json({"erro": str(e)}, e.status)
        except Exception as e:
            log("erro na API:", repr(e))
            self._json({"erro": "Erro interno."}, 500)

    def do_GET(self):
        self._tratar("GET")

    def do_POST(self):
        self._tratar("POST")


