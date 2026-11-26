"""Testes da busca e da tradução de letras (sem internet: usa respostas simuladas)."""
import json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from muppi import lyrics as L

FALHAS = []
def ok(c, m):
    print(("OK   " if c else "FALHA"), m)
    if not c: FALHAS.append(m)

SYNC = "[00:01.00]primeira linha\n[00:05.00]segunda linha\n[00:09.00]terceira linha"
def item(i, nome, art, dur, album="", sync=True, plain=True, instr=False):
    return {"id": i, "trackName": nome, "artistName": art, "albumName": album, "duration": dur, "instrumental": instr,
            "syncedLyrics": SYNC if sync else None, "plainLyrics": "a\nb\nc\nd\ne\nf" if plain else None}

# ---------- pontuação: o caso "Levan Polkka" da Hatsune Miku ----------
loituma = item(1, "Ievan Polkka", "Loituma", 195)
miku = item(2, "Ievan Polkka", "Hatsune Miku", 146)
p_l, _ = L.pontuar(loituma, "Hatsune Miku - Levan Polkka", "Canal Qualquer", 146, False)
p_m, _ = L.pontuar(miku, "Hatsune Miku - Levan Polkka", "Canal Qualquer", 146, False)
ok(p_l < L.LIMITE_MEDIA, f"Levan Polkka: versão da Loituma (3:15) NÃO é aceita para a da Miku (2:26)  [pontos {p_l:.0f}]")
ok(p_m >= L.LIMITE_ALTA, f"Levan Polkka: a entrada da própria Miku é aceita  [pontos {p_m:.0f}]")
ok(L.similaridade("Levan Polkka", "Ievan Polkka") > 0.85, "grafia 'Levan' x 'Ievan' ainda casa")

# ---------- títulos genéricos: a duração decide ----------
a = item(10, "Hold On", "Justin Bieber", 170); b = item(11, "Hold On", "Chord Overstreet", 180); c = item(12, "Hold On", "Outro", 240)
pt = {x["id"]: L.pontuar(x, "Hold On", "GalaxyMusic", 181, False)[0] for x in (a, b, c)}
ok(pt[11] >= L.LIMITE_ALTA and pt[10] < L.LIMITE_MEDIA and pt[12] < L.LIMITE_MEDIA, f"'Hold On' genérico: só a de duração igual passa  {pt}")
p_sem_dur, _ = L.pontuar(b, "Hold On", "GalaxyMusic", 0, False)
ok(p_sem_dur < L.LIMITE_ALTA, "título genérico sem duração conhecida: não aceita (evita chute)")

# ---------- nightcore: só aí o tempo é esticado ----------
orig = item(20, "Hold On", "Chord Overstreet", 200)
pn, esc = L.pontuar(orig, "Nightcore - Hold On", "Syrex", 150, False)
ok(pn >= L.LIMITE_ALTA and abs(esc - 0.75) < 1e-6, f"nightcore declarado: aceita e escala os tempos (x{esc:.2f}, {pn:.0f} pts)")
pn2, esc2 = L.pontuar(orig, "Hold On", "Syrex", 150, False)
ok(pn2 < L.LIMITE_MEDIA and esc2 == 1.0, "sem a palavra nightcore/sped up: NÃO estica o tempo para encaixar")

# ---------- artista explícito, instrumental, cover, escrita não latina, Spotify ----------
errada = item(30, "Numb", "Outra Banda", 185)
ok(L.pontuar(errada, "Linkin Park - Numb", "LP", 185, False)[0] < L.LIMITE_ALTA, "mesmo título e duração, mas artista explícito diferente: não aceita")
ok(L.pontuar(item(31, "Numb", "Linkin Park", 185, instr=True), "Linkin Park - Numb", "LP", 185, False)[0] < 0, "faixa instrumental é descartada")
ok(L.pontuar(item(32, "Numb (Karaoke Version)", "Linkin Park", 185), "Linkin Park - Numb", "LP", 185, False)[0] < L.pontuar(item(33, "Numb", "Linkin Park", 185), "Linkin Park - Numb", "LP", 185, False)[0], "karaokê/cover pontua menos que a original")
ok(L.pontuar(item(34, "火狱骑行", "Sān-Z", 200), "火狱骑行", "Sān-Z - Topic", 200, False)[0] >= L.LIMITE_ALTA, "título em chinês + canal Topic + duração: aceita")
ok(L.pontuar(item(35, "Fire Hell Ride", "Sān-Z", 200), "火狱骑行", "Sān-Z - Topic", 200, L.artista_confiavel("Sān-Z - Topic", True))[0] >= L.LIMITE_ALTA, "título nativo x romanizado: aceita só com artista e duração confirmados")
ok(L.pontuar(item(36, "Fire Hell Ride", "Outro", 200), "火狱骑行", "Sān-Z - Topic", 200, L.artista_confiavel("Sān-Z - Topic", True))[0] < L.LIMITE_ALTA, "...e rejeita se o artista não confere")
ok(L.pontuar(item(37, "Song", "Artist", 200), "Song", "Artist", 201, True)[0] >= L.LIMITE_ALTA, "Spotify: artista confiável")

# ---------- busca de ponta a ponta (rede simulada) ----------
def rede(resultados):
    def f(url, **kw):
        if "/api/search" in url: return resultados
        raise RuntimeError("inesperado")
    return f
L.http_json = rede([loituma, item(3, "Outra Coisa", "Alguém", 146)])
lin, txt, meta = L.lrclib_buscar("Hatsune Miku - Levan Polkka", "Canal", 146, False)
ok(lin is None and txt is None, "só candidatas erradas: não devolve letra nenhuma (melhor sem letra do que errada)")
L.http_json = rede([loituma, miku])
lin, txt, meta = L.lrclib_buscar("Hatsune Miku - Levan Polkka", "Canal", 146, False)
ok(lin and meta["artista"] == "Hatsune Miku" and meta["id"] == 2, "com a versão certa disponível: escolhe a certa (não a primeira)")
L.http_json = rede([item(40, "Ótima", "Banda", 200, sync=False)])
lin, txt, meta = L.lrclib_buscar("Banda - Ótima", "x", 200, False)
ok(lin is None and txt and meta["id"] == 40, "sem letra sincronizada: devolve o texto puro da candidata certa")

# ---------- cache: versão, negativo, manual ----------
pasta = tempfile.mkdtemp(); L.configurar(pasta); L.USAR_CACHE = True
chave = L._chave_cache("Velha", "X")
L._cache_salvar(chave, {"linhas": [[1, "letra antiga possivelmente errada"]], "tipo": "sync", "fonte": "LRCLIB"})   # formato da v1.0.0
L.http_json = rede([]); msgs = []
L.achar_video_youtube = lambda *a, **k: None; L.lyrics_ovh = lambda *a, **k: None
L.obter_letra("Velha", "X", 200, False, False, msgs.append)
ok(msgs == [], "cache da versão anterior é ignorado (letra antiga não reaparece)")
ok(L._cache_ler(chave).get("sem") is True, "não achou nada: guarda 'sem letra' para não repetir a busca")
L._cache_salvar(chave, {"v": 2, "sem": True, "manual": False, "quando": time.time() - 4 * 86400}); ok(not L._cache_valido(L._cache_ler(chave)), "'sem letra' automático expira em 3 dias")
L._cache_salvar(chave, {"v": 2, "sem": True, "manual": True, "quando": time.time() - 40 * 86400}); ok(L._cache_valido(L._cache_ler(chave)), "'sem letra' escolhido pelo usuário não expira")
msgs.clear(); L.obter_letra("SemDur", "Y", 0, False, False, msgs.append)
ok(L._cache_ler(L._chave_cache("SemDur", "Y")) is None, "sem duração conhecida: não grava 'sem letra' (poderia estar só sem dados)")

# ---------- correção manual ----------
L.http_json = lambda url, **kw: item(77, "Ievan Polkka", "Hatsune Miku", 146) if "/api/get/77" in url else rede([])(url)
L._gtx = lambda t, d, o="auto": ("\n".join("PT " + x for x in t.split("\n")), "fi")
pac = L.escolher_letra("Levan Polkka", "Hatsune Miku", 146, 77)
ok(pac["confianca"] == "manual" and pac["origem"]["id"] == 77 and pac["traducao"][0].startswith("PT "), "usuário escolhe uma letra: fica como 'manual' e já vem traduzida")
msgs.clear(); L.http_json = rede([]); L.obter_letra("Levan Polkka", "Hatsune Miku", 146, False, False, msgs.append)
ok(msgs and msgs[0][1]["confianca"] == "manual" and msgs[0][1]["origem"]["id"] == 77, "a escolha do usuário persiste nas próximas vezes")
n = L.limpar_cache(manter_manuais=True); ok(L._cache_ler(L._chave_cache("Levan Polkka", "Hatsune Miku")) is not None, f"limpar o cache preserva as escolhas manuais ({n} removidos)")
L.marcar_sem_letra("Levan Polkka", "Hatsune Miku"); msgs.clear(); L.obter_letra("Levan Polkka", "Hatsune Miku", 146, False, False, msgs.append)
ok(msgs == [], "'esta música não tem letra' é respeitado")
L.http_json = rede([miku, loituma, item(78, "Ievan Polkka (Instrumental)", "X", 146, instr=True, sync=False)])
cands = L.candidatas_para_ui("Hatsune Miku - Levan Polkka", "Canal", 146, True)
ok(cands and cands[0]["id"] == 2 and len(cands) == 2, f"lista de alternativas para escolher: melhor primeiro, sem instrumentais ({[c['id'] for c in cands]})")

# ---------- tradução ----------
ok(L.so_vocalizacao("la la la") and L.so_vocalizacao("Ooh, yeah!") and L.so_vocalizacao("♪") and not L.so_vocalizacao("no me digas"), "reconhece vocalizações (e não confunde 'no', 'me')")
chamadas = []
def gtx(texto, destino, origem="auto"):
    chamadas.append(origem); return "\n".join("PT:" + x for x in texto.split("\n")), "ja"
L._gtx = gtx
linhas = ["Aitai yo", "la la la", "", "Kimi no koto"] + [f"Linha longa numero {i} da musica para forcar blocos" * 6 for i in range(12)]
st, lista, fonte = L.traduzir_linhas(linhas, "pt")
ok(st == "ok" and lista[1] == "" and lista[2] == "" and lista[0] == "PT:Aitai yo", "tradução pula 'la la la' e linhas vazias")
ok(chamadas[0] == "auto" and set(chamadas[1:]) == {"ja"} and len(chamadas) > 1, f"idioma detectado uma vez e fixado nos blocos seguintes ({chamadas[:3]}...)")
L._gtx = lambda t, d, o="auto": (t, "pt"); ok(L.traduzir_linhas(["Eu te amo"], "pt")[0] == "ja_no_idioma", "letra já em português: não traduz")
L._gtx = lambda t, d, o="auto": (t, "en"); ok(L.traduzir_linhas(["Hello world", "Good night"], "pt")[0] == "ja_no_idioma", "tradução idêntica ao original: não mostra duplicado")
L._gtx = lambda t, d, o="auto": (_ for _ in ()).throw(RuntimeError("rede")); ok(L.traduzir_linhas(["Hello"], "pt")[0] == "erro", "falha de rede: 'erro' (tenta de novo depois)")
L._gtx = lambda t, d, o="auto": ("tudo junto", "en")   # tradutor funde linhas -> cai para linha a linha
L._gtx = lambda t, d, o="auto": ("PT:" + t if "\n" not in t else "tudo junto", "en")
st, lista, _ = L.traduzir_linhas(["a b", "c d", "e f"], "pt"); ok(lista == ["PT:a b", "PT:c d", "PT:e f"], "tradutor que funde linhas: refaz linha a linha")
claude_chamadas = []
def fake_claude(chave, modelo, sistema, usuario, **kw):
    claude_chamadas.append(sistema); return ["Eu quero te ver", "Sua voz"]
L.claude_json = fake_claude; L._gtx = lambda t, d, o="auto": ("GOOGLE", "ja")
st, lista, fonte = L.traduzir_linhas(["Aitai yo", "Kimi no koto"], "pt", claude=("k", "m"))
ok(st == "ok" and fonte == "Claude" and lista == ["Eu quero te ver", "Sua voz"] and "não confiáveis" in claude_chamadas[0], "com o Claude ligado: usa o Claude e trata a letra como dado")
L.claude_json = lambda *a, **k: ["só uma"]; L._gtx = lambda t, d, o="auto": ("\n".join("G:" + x for x in t.split("\n")), "ja")
st, lista, fonte = L.traduzir_linhas(["Aitai yo", "Kimi no koto"], "pt", claude=("k", "m"))
ok(fonte.startswith("Google") and lista[1] == "G:Kimi no koto", "Claude devolveu número errado de linhas: cai para o Google")

# ---------- legendas do YouTube: idioma certo ----------
class T:
    def __init__(s, code, gen=False, trans=True): s.language_code, s.is_generated, s.is_translatable = code, gen, trans
    def fetch(s): return [types.SimpleNamespace(start=i * 5.0, text=f"{s.language_code} linha {i}", duration=4) for i in range(10)]
    def translate(s, c): return T(c, s.is_generated, False)
def com(*tracks):
    class API:
        def list(self, vid): return list(tracks)
    L.YouTubeTranscriptApi = API
L.IDIOMA_TRADUCAO = "pt"
com(T("en")); ok(L.legendas_youtube("v", 60, "初音ミク - ハッピーシンセサイザ") is None, "título em japonês e só legenda em inglês (tradução): não usa")
com(T("ja"), T("en")); r = L.legendas_youtube("v", 60, "初音ミク - ハッピーシンセサイザ"); ok(r and r["linhas"][0][1].startswith("ja"), "título em japonês: escolhe a legenda em japonês")
com(T("en"), T("de")); ok(L.legendas_youtube("v", 60, "Some Song") is None, "várias legendas e nenhuma pista do idioma: não arrisca")
com(T("en"), T("pt")); r = L.legendas_youtube("v", 60, "Some Song"); ok(r and r["traducao"] is not None and r["traducao"][0].startswith("pt"), "legenda original + legenda em português do próprio vídeo")
com(T("en", gen=True)); ok(L.legendas_youtube("v", 60, "Some Song") is None, "legenda automática é ignorada por padrão")

# ---------- vídeo do YouTube: só a versão exata ----------
def html(videos):
    dados = {"c": [{"videoRenderer": {"videoId": i, "title": {"runs": [{"text": t}]}, "ownerText": {"runs": [{"text": c}]}, "lengthText": {"simpleText": d}}} for i, t, c, d in videos]}
    return "<script>var ytInitialData = " + json.dumps(dados) + ";</script>"
import importlib; L2 = importlib.reload(L)
L2.http_get = lambda *a, **k: html([("A", "Levan Polkka", "Canal", "3:15"), ("B", "Levan Polkka", "Canal", "2:26")])
ok(L2.achar_video_youtube("Levan Polkka", "Canal", 146) == "B", "vídeo do YouTube: escolhe o de mesma duração")
L2.http_get = lambda *a, **k: html([("A", "Levan Polkka", "Canal", "3:15")])
ok(L2.achar_video_youtube("Levan Polkka", "Canal", 146) is None, "vídeo do YouTube: título igual mas duração diferente é rejeitado")
print("\n" + (f"{len(FALHAS)} FALHA(S): {FALHAS}" if FALHAS else "Tudo certo")); sys.exit(1 if FALHAS else 0)
