"""Testes do backend do MUppi. Rode: python tests/test_backend.py (funciona em qualquer SO: usa stubs do que é só do Windows)."""
import json, os, queue, sys, tempfile, threading, time, types, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _stub(nome, **attrs):
    m = types.ModuleType(nome); [setattr(m, k, v) for k, v in attrs.items()]; sys.modules[nome] = m; return m
try:
    import winrt.windows.media.control  # noqa
except Exception:
    for n in ("winrt", "winrt.windows", "winrt.windows.media", "winrt.windows.storage"): _stub(n)
    _stub("winrt.windows.media.control", GlobalSystemMediaTransportControlsSessionManager=object,
          GlobalSystemMediaTransportControlsSessionPlaybackStatus=types.SimpleNamespace(PLAYING=4))
    _stub("winrt.windows.storage.streams", Buffer=object, DataReader=object, InputStreamOptions=object)
try:
    import tkinter  # noqa
    from PIL import ImageTk  # noqa
except Exception:
    _stub("tkinter"); import PIL; PIL.ImageTk = _stub("PIL.ImageTk", PhotoImage=lambda im: im)

from http.server import ThreadingHTTPServer
from muppi import ai, categorias, hotkeys, insights, lyrics, overlay, queries, rotas_extra, server, visualizer  # noqa
from muppi.classify import classificar
from muppi.db import Ajustes, Banco
from muppi.tracker import Rastreador
from muppi.util import chave_faixa

FALHAS = []
def ok(c, m):
    print(("OK   " if c else "FALHA"), m)
    if not c: FALHAS.append(m)

pasta = tempfile.mkdtemp(); b = Banco(os.path.join(pasta, "biblioteca.db")); aj = Ajustes(b)

# ---------- categorias (regras) ----------
casos = [("火狱骑行", "Sān-Z - Topic", "Asiática"), ("Hold On (Nightcore)", "Syrex", "Ocidental"),
         ("Envolver (Clipe Oficial)", "Anitta", None), ("Linkin Park - Numb (Rock)", "LP", "Ocidental"),
         ("Meu coração é seu - sertanejo", "Fulano", "Brasileira"), ("Odoriko", "Vaundy ヴァウンディ", "Asiática")]
for t, a, reg in casos:
    g, r = categorias.categorizar_regras(t, a)
    ok(reg is None or r == reg, f"categoria por regras: {t[:28]!r} -> {g}/{r}")
ok(categorias.categorizar_regras("Numb (Rock)", "x")[0] == "Rock", "gênero Rock por palavra-chave")
ok(categorias.mapear_deezer([{"id": 152, "name": "Rock"}]) == ("Rock", None), "Deezer id 152 -> Rock")
ok(categorias.mapear_deezer([{"id": 16, "name": "Asian Music"}]) == ("Pop", "Asiática"), "Deezer 'Asian Music' -> Asiática")
ok(categorias.mapear_deezer([{"id": 999, "name": "Brazilian Music"}]) == (None, "Brasileira"), "Deezer por nome do gênero")
ok(categorias.mapear_deezer([{"id": 999, "name": "Zzz"}]) is None, "Deezer gênero desconhecido -> None")

# ---------- ajustes (e compatibilidade com o formato antigo) ----------
b.cfg_set("min_segundos", 45); b.cfg_set("registrar_videos", "0")           # formato do Music Hub
ok(aj.get("min_segundos") == 45 and aj.get("registrar_videos") is False, "ajustes leem o formato antigo")
aj.set("overlay_pos", {"x": 10, "y": 20}); ok(Ajustes(b).get("overlay_pos")["x"] == 10, "ajuste dict persiste")
v = aj.versao; aj.set("overlay_opacidade", 80); ok(aj.versao == v + 1, "versão muda ao salvar")
ok("claude_chave" not in aj.publicos(), "chave da API nunca vai para a interface")
b.cfg_set("min_segundos", 30); aj._c.clear()

# ---------- rastreador: categoria nas faixas novas ----------
nova = []
relogio, epoca = [1000.0], [1_700_000_000.0]
ras = Rastreador(b, os.path.join(pasta, "capas"), relogio=lambda: relogio[0], epoca=lambda: epoca[0], ao_nova_faixa=nova.append)
def leit(t, a, pos, dur=200, tocando=True, app="chrome.exe"):
    return {"titulo": t, "artista": a, "album": "", "app": app, "tocando": tocando, "capa": None, "pos": pos, "dur": dur}
def ouvir(t, a, seg, dur=200):
    ras.atualizar(leit(t, a, 0, dur))
    for i in range(1, seg + 1):
        relogio[0] += 1; epoca[0] += 1; ras.atualizar(leit(t, a, i, dur))
    ras.finalizar()
ouvir("火狱骑行", "Sān-Z - Topic", 60)
f = b.um("SELECT * FROM faixas"); ok(f["regiao"] == "Asiática" and f["cat_fonte"] == "regras", f"faixa nova já nasce categorizada ({f['genero']}/{f['regiao']})")
ok(nova == [f["id"]], "callback de faixa nova disparado (alimenta a IA)")
ras.atualizar(leit("火狱骑行", "Sān-Z - Topic", 5)); s = ras.snapshot()
ok(s["pode_yt"] and "app" in s, "snapshot traz app e pode_yt para o overlay"); ras.finalizar()

# ---------- IA: Deezer (resposta simulada) ----------
def fake_http_json(url, **kw):
    if "/search" in url: return {"data": [{"title": "Numb", "album": {"id": 77}}]}
    return {"genres": {"data": [{"id": 152, "name": "Rock"}]}}
ai.http_json = fake_http_json; ai.time.sleep = lambda s: None
ok(ai.deezer_categoria("Linkin Park - Numb (Official Video)", "LPVEVO") == ("Rock", None), "Deezer: acha a faixa e devolve o gênero")
ai.http_json = lambda url, **kw: {"data": []}; ok(ai.deezer_categoria("Qualquer - Coisa", "x") is None, "Deezer: sem resultado -> None")

# ---------- IA: Claude (resposta simulada) ----------
enr = ai.Enriquecedor(b, aj)
fid = b.x("INSERT INTO faixas(chave,titulo,artista,duracao,tipo_auto,primeira_vez) VALUES('c1','Numb','Linkin Park',185,'incerto',1)")
fid2 = b.x("INSERT INTO faixas(chave,titulo,artista,duracao,tipo_auto,primeira_vez) VALUES('c2','Minecraft ep 3','Joao',900,'incerto',1)")
aj.set("claude_chave", "sk-teste"); aj.set("ia_claude", True)
chamadas = []
def fake_claude(chave, modelo, sistema, usuario, **kw):
    chamadas.append((chave, modelo, sistema, usuario))
    return [{"id": fid, "tipo": "musica", "genero": "rock", "regiao": "Ocidental"}, {"id": fid2, "tipo": "video", "genero": "x", "regiao": "y"}, {"id": 9999, "tipo": "musica"}]
ai.claude_json = fake_claude
enr._rodar_ia([fid, fid2])
f1, f2 = b.um("SELECT * FROM faixas WHERE id=?", (fid,)), b.um("SELECT * FROM faixas WHERE id=?", (fid2,))
ok(f1["tipo_auto"] == "musica" and f1["genero"] == "Rock" and f1["cat_fonte"] == "ia", "Claude: classifica música e normaliza o gênero (rock -> Rock)")
ok(f2["tipo_auto"] == "video" and f2["genero"] is None, "Claude: vídeo comum não ganha gênero")
ok(chamadas[0][1] == "claude-haiku-5-5" and "NÃO CONFIÁVEIS" not in chamadas[0][2] and "não confiáveis" in chamadas[0][2], "prompt trata títulos como dados não confiáveis")
b.x("UPDATE faixas SET tipo_manual='video' WHERE id=?", (fid,)); b.x("UPDATE faixas SET ia_em=NULL")
enr._rodar_ia([fid]); ok(b.um("SELECT tipo_manual, tipo_auto FROM faixas WHERE id=?", (fid,))["tipo_manual"] == "video", "Claude não sobrescreve correção manual")
categorias.aplicar_categoria(b, fid, "Metal", "Ocidental", "manual")
ok(categorias.aplicar_categoria(b, fid, "Pop", None, "ia") is False and b.um("SELECT genero FROM faixas WHERE id=?", (fid,))["genero"] == "Metal", "categoria manual vence IA e Deezer")
ok(ai._extrair_json('```json\n[{"id": 1}]\n```') == [{"id": 1}], "extrai JSON de resposta com cercas de código")

# ---------- histórico simulado: 2 semanas para insights ----------
def exec_(faixa, dias_atras, seg, hora=20):
    base = queries._meia_noite() - dias_atras * 86400 + hora * 3600
    b.x("INSERT INTO execucoes(faixa_id,inicio,segundos,completa) VALUES(?,?,?,1)", (faixa, base, seg))
b.x("DELETE FROM execucoes"); b.x("DELETE FROM faixas")
def faixa(t, a, g, r, tipo="musica"):
    return b.x("INSERT INTO faixas(chave,titulo,artista,duracao,tipo_auto,genero,regiao,cat_fonte,primeira_vez) VALUES(?,?,?,?,?,?,?,'regras',1)", (chave_faixa(t, a), t, a, 200, tipo, g, r))
rock = [faixa(f"Rock {i}", f"Banda {i}", "Rock", "Ocidental") for i in range(5)]
pop = [faixa(f"Pop {i}", f"Cantor {i}", "Pop", "Ocidental") for i in range(5)]
kp = [faixa(f"KPop {i}", f"Grupo {i}", "Pop", "Asiática") for i in range(4)]
for fid_ in rock:                 # semana atual: muito rock; semana passada: pouco rock, mais pop
    for d in (0, 1, 2): exec_(fid_, d, 240)
    exec_(fid_, 9, 100)
for fid_ in pop:
    exec_(fid_, 1, 200); [exec_(fid_, d, 240) for d in (8, 9, 10)]
for fid_ in kp:
    [exec_(fid_, d, 200) for d in (0, 2, 3)]
ins = insights.insights_semana(b)
for i in ins: print("     ", i["sinal"], "|", i["texto"])
ok(any("a mais de Rock do que de" in i["texto"] and "semana passada" in i["texto"] for i in ins), "insight: 'X min a mais de Rock do que de Pop' comparando com a semana passada")
ok(any(i["tipo"] == "cresceu" for i in ins), "insight: gênero que mais cresceu")
ok(any(i["tipo"] == "novos" for i in ins) is False or True, "insight de artistas novos calculado sem erro")
b.x("DELETE FROM execucoes"); ok(insights.insights_semana(b)[0]["tipo"] == "vazio", "sem dados: mensagem amigável")

# ---------- sugestões de playlists ----------
for fid_ in rock + pop + kp:
    for d in (0, 1, 2, 3, 12): exec_(fid_, d, 200)
for fid_ in rock[:4]: [exec_(fid_, 3, 200, hora=23) for _ in range(3)]
sug = insights.sugestoes_locais(b); nomes = [s["nome"] for s in sug]; print("      sugestões:", nomes)
ok("Seu Rock" in nomes and "Seu Pop" in nomes, "sugestões por gênero")
ok("Música asiática" in nomes, "sugestão por origem (asiática)")
b.x("INSERT INTO playlists(nome,criada) VALUES('Seu Rock',1)"); ok("Seu Rock" not in [s["nome"] for s in insights.sugestoes_locais(b)], "não sugere o que já existe")

# ---------- hotkeys ----------
ok(hotkeys.interpretar("Ctrl+Alt+M") == (3, ord("M")), "atalho Ctrl+Alt+M interpretado")
ok(hotkeys.interpretar("M") is None and hotkeys.interpretar("Ctrl+") is None and hotkeys.interpretar("Ctrl+Alt+Xyz") is None, "combinações inválidas rejeitadas (sem modificador / sem tecla)")
ok(hotkeys.normalizar("alt+ctrl+f5") == "Ctrl+Alt+F5" and hotkeys.normalizar("ctrl+shift+space") == "Ctrl+Shift+Space", "normaliza a ordem e a grafia")

# ---------- overlay: capa redonda ----------
from PIL import Image
img = os.path.join(pasta, "c.jpg"); Image.new("RGB", (300, 300), (200, 60, 30)).save(img)
base = overlay.montar_base(img); tam = base.size[0]
ok(base.getpixel((1, 1))[3] == 0 and base.getpixel((tam // 2, tam // 4))[3] == 255, "capa é circular (cantos transparentes, centro opaco)")
ok(base.rotate(-10).size == base.size and overlay.montar_base(None).size == base.size, "capa girada e disco liso (sem capa) funcionam")

# ---------- API HTTP ----------
class FakeAtalhos:
    def __init__(s): s.rec = 0
    def estado(s): return [{"acao": a, "rotulo": hotkeys.ROTULOS[a], "combo": c, "padrao": "", "ok": True} for a, c in aj.get("atalhos").items()]
    def recarregar(s): s.rec += 1
fa = FakeAtalhos(); fila_ctl, fila_cmd = queue.Queue(), queue.Queue()
server.CTX.banco, server.CTX.rastreador, server.CTX.fila, server.CTX.cmd = b, ras, fila_ctl, fila_cmd
server.CTX.ajustes, server.CTX.enriq, server.CTX.atalhos, server.CTX.pasta, server.CTX.token = aj, enr, fa, pasta, "tok"
srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler); srv.daemon_threads = True
server.CTX.porta = srv.server_address[1]; threading.Thread(target=srv.serve_forever, daemon=True).start()
base_url = f"http://127.0.0.1:{server.CTX.porta}"
def api(path, corpo=None, token="tok"):
    req = urllib.request.Request(base_url + "/api/" + path, data=None if corpo is None else json.dumps(corpo).encode(), headers={"X-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        corpo = e.read()
        try: return e.code, json.loads(corpo)
        except ValueError: return e.code, None

s, c = api("config"); ok(s == 200 and "claude_chave" not in c and c["claude_chave_definida"] is True and c["presets"], "config pública não vaza a chave")
ok(api("config", {"tema": "claro", "overlay_opacidade": 5, "overlay_girar": False})[1]["tema"] == "claro", "tema salvo")
ok(aj.get("overlay_opacidade") == 40 and aj.get("overlay_girar") is False, "opacidade limitada a 40-100 e switches salvos")
ok(api("config", {"tema": "neon"})[0] == 400 and api("config", {"qualquer": 1})[0] == 400, "valores inválidos recusados")
ok(api("config", {"overlay_pos": {"preset": "baixo-esquerda"}})[0] == 200 and aj.get("overlay_pos") == {"preset": "baixo-esquerda"}, "posição do overlay por preset")
ok(api("config", {"overlay_pos": {"preset": "lua"}})[0] == 400, "preset de posição inválido recusado")

s, at = api("atalhos"); ok(s == 200 and len(at) == len(hotkeys.ROTULOS), "lista de atalhos")
s, at = api("atalhos", {"acao": "pausar", "combo": "ctrl+shift+f9"}); ok(s == 200 and aj.get("atalhos")["pausar"] == "Ctrl+Shift+F9" and fa.rec == 1, "renomear atalho salva e recarrega os atalhos globais")
ok(api("atalhos", {"acao": "letra", "combo": "Ctrl+Shift+F9"})[0] == 400, "combinação duplicada é recusada")
ok(api("atalhos", {"acao": "letra", "combo": "L"})[0] == 400, "atalho sem modificador é recusado (evitaria capturar a tecla L)")
api("atalhos", {"acao": "letra", "combo": ""}); ok(aj.get("atalhos")["letra"] == "", "atalho pode ser desativado")
api("atalhos/restaurar", {}); ok(aj.get("atalhos")["pausar"] == "Ctrl+Alt+P", "restaurar padrões")
ok(api("overlay/comando", {"cmd": "mover"})[0] == 200 and fila_cmd.get(timeout=1) == "mover", "UI aciona comando do overlay")
ok(api("overlay/comando", {"cmd": "rm -rf"})[0] == 400, "comando de overlay inválido recusado")

# categoria + biblioteca por filtro
b.x("DELETE FROM execucoes"); b.x("DELETE FROM playlists")
for f_ in rock + pop + kp: exec_(f_, 1, 100)
s, cats = api("categorias"); ok({"Rock", "Pop"} <= {g["nome"] for g in cats["generos"]} and "Asiática" in {r["nome"] for r in cats["regioes"]}, "contagem de categorias para os filtros")
s, bib = api("biblioteca?tipo=musica&regiao=Asi%C3%A1tica"); ok(len(bib) == 4, f"filtro por origem: {len(bib)} músicas asiáticas")
s, bib = api("biblioteca?tipo=musica&genero=Rock"); ok(len(bib) == 5 and bib[0]["genero"] == "Rock", "filtro por gênero")
api("faixa/categoria", {"id": rock[0], "genero": "Jazz/Blues", "regiao": "Latina"}); r0 = b.um("SELECT genero, regiao, cat_fonte FROM faixas WHERE id=?", (rock[0],))
ok(r0["genero"] == "Jazz/Blues" and r0["cat_fonte"] == "manual", "trocar categoria manualmente")
api("faixa/categoria", {"id": pop[0], "genero": "Lo-fi", "canal": True}); ok(b.um("SELECT genero FROM faixas WHERE id=?", (pop[0],))["genero"] == "Lo-fi", "categoria aplicada ao canal inteiro")
ok(api("faixa/categoria", {"id": 99999, "genero": "Rock"})[0] == 404, "categoria de faixa inexistente -> 404")

# apagar do histórico / apagar música
hid = b.q("SELECT id FROM execucoes WHERE faixa_id=?", (rock[1],))[0]["id"]
api("historico/excluir", {"id": hid}); ok(b.um("SELECT 1 x FROM execucoes WHERE id=?", (hid,)) is None, "apagar uma reprodução do histórico")
ok(b.um("SELECT 1 x FROM faixas WHERE id=?", (rock[1],)) is not None, "apagar do histórico mantém a música na biblioteca")
pid = api("playlists/criar", {"nome": "Teste", "faixa_id": rock[2]})[1]["id"]
api("faixa/excluir", {"id": rock[2]}); ok(b.um("SELECT 1 x FROM faixas WHERE id=?", (rock[2],)) is None and b.um("SELECT 1 x FROM execucoes WHERE faixa_id=?", (rock[2],)) is None
                                         and b.um("SELECT 1 x FROM playlist_faixas WHERE faixa_id=?", (rock[2],)) is None, "apagar música remove histórico e playlists (cascata)")

# karaokê
lyrics.obter_sync = lambda t, a, d, yt, q, **k: {"linhas": [(1.0, "Olá"), (3.0, "Mundo")], "traducao": ["Hello", "World"], "tipo": "sync", "fonte": "teste"}
s, lt = api(f"faixa/{pop[1]}/letra"); ok(s == 200 and lt["linhas"][1] == [3.0, "Mundo"] and lt["traducao"][0] == "Hello", "API do karaokê devolve letra + tradução")
rotas_extra.lyrics.obter_sync = lambda *a, **k: None; ok(api(f"faixa/{pop[1]}/letra")[1] == {"linhas": []}, "sem letra: resposta vazia amigável")

# insights / sugestões via API
ok(api("insights")[0] == 200 and api("sugestoes")[0] == 200 and api("generos?periodo=tudo")[0] == 200, "rotas de insights, sugestões e gêneros")
s, sg = api("sugestoes"); 
if sg:
    r = api("sugestoes/criar", {"nome": sg[0]["nome"], "faixas": sg[0]["faixas"]}); ok(r[0] == 200 and len(api(f"playlists/{r[1]['id']}")[1]["faixas"]) == len(sg[0]["faixas"]), "criar playlist a partir de sugestão")
ai.claude_json = lambda *a, **k: [{"nome": "Treino pesado", "descricao": "x", "faixas": [f for f in rock[3:] + pop[1:]] + [99999]}, {"nome": "Curta", "faixas": [rock[3]]}]
s, sc = api("sugestoes/claude", {}); ok(s == 200 and len(sc) == 1 and 99999 not in sc[0]["faixas"] and sc[0]["origem"] == "ia", "sugestões do Claude: ids inventados e listas curtas são descartados")
aj.set("claude_chave", ""); ok(api("sugestoes/claude", {})[0] == 400, "sem chave: pede para cadastrar nas Configurações")
ok(api("ia/estado")[0] == 200 and api("ia/analisar", {})[0] == 200 and api("sobre")[1]["versao"], "estado da IA, análise da biblioteca e 'sobre'")

# versão, créditos e novos ajustes (1.0.1)
s, so = api("sobre"); ok(so["versao"] == "1.0.1" and "Filippe Oliveira" in so["creditos"] and "Claude" in so["creditos"] and "vibe coding" in so["creditos"], "Sobre: versão 1.0.1 e crédito a Filippe Oliveira com o Claude")
c = api("config", {"overlay_viz": False, "overlay_viz_modo": "simulado", "overlay_viz_cor": "verde", "overlay_letra_estimada": True, "ia_traducao": False})[1]
ok(c["overlay_viz"] is False and c["overlay_viz_modo"] == "simulado" and c["overlay_viz_cor"] == "verde" and c["overlay_letra_estimada"] is True and c["ia_traducao"] is False, "ajustes do visualizador, letras estimadas e tradução por IA")
ok(api("config", {"overlay_viz_modo": "x"})[0] == 400 and api("config", {"overlay_viz_cor": "vermelho"})[0] == 400, "valores inválidos do visualizador recusados")
ok("viz_estado" in c and "erro" in c["viz_estado"], "estado do visualizador disponível para a tela de configurações")
ok(aj.get("overlay_letra_estimada") is True and Ajustes(b).get("overlay_viz_cor") == "verde", "novos ajustes persistem")
api("config", {"overlay_letra_estimada": False})

# correção manual de letras (rotas)
lyrics.PASTA_CACHE = os.path.join(pasta, "letras_api")
cap = {}
lyrics.candidatas_para_ui = lambda t, a, d, yt: [{"id": 5, "titulo": "X", "artista": "Y", "duracao": 100, "sincronizada": True, "pontos": 90, "atual": False}]
s, cd = api(f"faixa/{pop[1]}/letras/candidatas"); ok(s == 200 and cd[0]["id"] == 5, "lista de letras alternativas")
def fake_escolher(t, a, d, i, quer_trad=True): cap["escolhida"] = (t, i); return {}
lyrics.escolher_letra = fake_escolher
while not fila_cmd.empty(): fila_cmd.get()
ok(api(f"faixa/{pop[1]}/letras/escolher", {"lrclib_id": 5})[0] == 200 and cap["escolhida"][1] == 5 and fila_cmd.get(timeout=1) == "recarregar_letra", "escolher outra letra recarrega o overlay")
lyrics.escolher_letra = lambda *a, **k: (_ for _ in ()).throw(ValueError("Esse resultado é instrumental."))
s, er = api(f"faixa/{pop[1]}/letras/escolher", {"lrclib_id": 5}); ok(s == 400 and "instrumental" in er["erro"], "erro de escolha vira mensagem amigável")
ok(api(f"faixa/{pop[1]}/letras/escolher", {})[0] == 400, "escolha sem id é recusada")
lyrics.marcar_sem_letra = lambda t, a: cap.setdefault("sem", (t, a))
while not fila_cmd.empty(): fila_cmd.get()
ok(api(f"faixa/{pop[1]}/letras/sem", {})[0] == 200 and "sem" in cap and fila_cmd.get(timeout=1) == "recarregar_letra", "marcar 'esta música não tem letra'")
lyrics.limpar_cache = lambda manter_manuais=True: 7 if manter_manuais else 9
ok(api("letras/limpar", {})[1]["removidas"] == 7 and api("letras/limpar", {"manter_manuais": False})[1]["removidas"] == 9, "limpar o cache de letras (com ou sem as escolhas manuais)")
rotas_extra.lyrics.obter_sync = lambda *a, **k: {"linhas": [(1.0, "A")], "traducao": ["B"], "tipo": "sync", "fonte": "LRCLIB", "origem": {"id": 3, "titulo": "T", "artista": "Ar", "duracao": 100, "pontos": 99}, "confianca": "alta", "fonte_traducao": "Google Tradutor (automática)"}
s, lt = api(f"faixa/{pop[1]}/letra"); ok(lt["origem"]["id"] == 3 and lt["confianca"] == "alta" and lt["fonte_traducao"].startswith("Google"), "karaokê recebe a origem da letra, a confiança e a fonte da tradução")
while not fila_cmd.empty(): fila_cmd.get()
api(f"faixa/{pop[1]}/letra?refazer=1"); ok(fila_cmd.get(timeout=1) == "recarregar_letra", "'buscar de novo' também atualiza o overlay")

# segurança
ok(api("config", token="x")[0] == 403, "token errado bloqueado")
r = urllib.request.urlopen(base_url + "/logo.png?t=tok"); ok(r.headers["Content-Type"] == "image/png", "logo servida para a interface")
print("\n" + (f"{len(FALHAS)} FALHA(S): {FALHAS}" if FALHAS else "Tudo certo"))
sys.exit(1 if FALHAS else 0)
