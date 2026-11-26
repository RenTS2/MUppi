"""Sobe o backend com dados de exemplo para os testes da interface (tests/test_ui.js)."""
import json, os, queue, random, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
def stub(n, **a):
    m = types.ModuleType(n); [setattr(m, k, v) for k, v in a.items()]; sys.modules[n] = m
for n in ("winrt", "winrt.windows", "winrt.windows.media", "winrt.windows.storage"): stub(n)
stub("winrt.windows.media.control", GlobalSystemMediaTransportControlsSessionManager=object, GlobalSystemMediaTransportControlsSessionPlaybackStatus=types.SimpleNamespace(PLAYING=4))
stub("winrt.windows.storage.streams", Buffer=object, DataReader=object, InputStreamOptions=object)
from http.server import ThreadingHTTPServer
from PIL import Image
from muppi import ai, hotkeys, lyrics, queries, rotas_extra, server
from muppi.db import Ajustes, Banco
from muppi.tracker import Rastreador
from muppi.util import chave_faixa

pasta = tempfile.mkdtemp(); os.makedirs(pasta + "/capas")
b = Banco(pasta + "/biblioteca.db"); aj = Ajustes(b); random.seed(7)
dia = queries._meia_noite()
def faixa(t, a, g, r, tipo="musica", capa=False, dur=200):
    fid = b.x("INSERT INTO faixas(chave,titulo,artista,duracao,tipo_auto,pontos,motivos,primeira_vez,genero,regiao,cat_fonte,capa) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (chave_faixa(t, a), t, a, dur, tipo, 3, json.dumps(["+2 teste"]), time.time(), g, r, "regras", f"{0}.jpg" if capa else None))
    if capa: Image.new("RGB", (80, 80), (60 + fid * 9 % 150, 90, 150)).save(f"{pasta}/capas/{fid}.jpg"); b.x("UPDATE faixas SET capa=? WHERE id=?", (f"{fid}.jpg", fid))
    return fid
ids = [faixa(f"Rock Song {i}", f"Banda {i}", "Rock", "Ocidental", capa=i % 2 == 0) for i in range(6)]
ids += [faixa(f"Pop Song {i}", f"Cantor {i}", "Pop", "Ocidental") for i in range(6)]
ids += [faixa(f"火狱骑行 {i}", "Sān-Z - Topic", "Pop", "Asiática", capa=True) for i in range(4)]
xss = faixa("<script>alert(1)</script> - Teste", "Canal \"Aspas\" & Cia", "<img src=x onerror=alert(1)>", "Outra")
gm = faixa("Minecraft Gameplay #3", "Joao Games", None, None, tipo="video", dur=1800)
inc = faixa("Dead Man Walking", "Alguem", None, None, tipo="incerto")
for f in ids + [xss, gm, inc]:
    for _ in range(random.randint(3, 10)):
        d = random.randint(0, 13); b.x("INSERT INTO execucoes(faixa_id,inicio,segundos,completa) VALUES(?,?,?,1)", (f, dia - d * 86400 + random.randint(3600, 80000), random.randint(40, 220)))
b.x("INSERT INTO playlists(nome,criada) VALUES('Treino pesado',?)", (time.time(),)); b.x("INSERT INTO playlist_faixas VALUES(1,?,0)", (ids[0],))

class FakeAtalhos:
    def estado(s): return [{"acao": a, "rotulo": hotkeys.ROTULOS[a], "combo": c, "padrao": c, "ok": a != "mover"} for a, c in aj.get("atalhos").items()]
    def recarregar(s): pass
ras = Rastreador(b, pasta + "/capas")
ras._snap = {"ativo": True, "titulo": "Rock Song 0", "artista": "Banda 0", "tocando": True, "pos": 42.0, "dur": 200.0, "ts": time.time(), "faixa_id": ids[0], "tipo": "musica", "capa": f"{ids[0]}.jpg"}
rotas_extra.lyrics.obter_sync = lambda *a, **k: {"linhas": [(float(i * 10), f"Linha {i} da letra") for i in range(12)], "traducao": [f"Verso {i}" for i in range(12)], "tipo": "sync", "fonte": "LRCLIB",
    "origem": {"id": 7, "titulo": "Rock Song 0", "artista": "Banda 0", "duracao": 200, "pontos": 106}, "confianca": "alta", "fonte_traducao": "Google Tradutor (automática)"}
rotas_extra.lyrics.candidatas_para_ui = lambda *a, **k: [{"id": 7, "titulo": "Rock Song 0", "artista": "Banda 0", "album": "Disco", "duracao": 200, "sincronizada": True, "pontos": 106, "atual": True},
    {"id": 8, "titulo": "Rock Song 0 (Live)", "artista": "Banda 0", "album": "", "duracao": 230, "sincronizada": False, "pontos": 52, "atual": False}]
class FakeAnalisador:
    estado = {"ok": False, "erro": "Captura de áudio indisponível (ImportError).", "dispositivo": ""}
server.CTX.banco, server.CTX.rastreador, server.CTX.fila, server.CTX.cmd = b, ras, queue.Queue(), queue.Queue()
server.CTX.ajustes, server.CTX.enriq, server.CTX.atalhos, server.CTX.pasta, server.CTX.token = aj, ai.Enriquecedor(b, aj), FakeAtalhos(), pasta, "tok"
server.CTX.analisador = FakeAnalisador()
aj.set("claude_chave", "sk-segredo-123")
srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler); srv.daemon_threads = True
server.CTX.porta = srv.server_address[1]
open("/tmp/porta_ui.txt", "w").write(str(server.CTX.porta)); print("pronto", flush=True)
srv.serve_forever()
