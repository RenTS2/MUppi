"""Letras sincronizadas: LRCLIB, legendas do YouTube, texto puro e tradução."""
import bisect
import hashlib
import json
import os
import queue
import re
import threading
import time
import urllib.parse
import urllib.request
from html import unescape

try:  # opcional: legendas do YouTube
    from youtube_transcript_api import YouTubeTranscriptApi
except Exception:  # pragma: no cover
    YouTubeTranscriptApi = None

UA_APP = "MUppi/1.0 (https://github.com/)"
UA_NAV = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
IDIOMA_TRADUCAO = "pt"
ACEITAR_LEGENDA_AUTOMATICA = True
YOUTUBE_API_KEY = ""
USAR_CACHE = True
PASTA_CACHE = ""


def configurar(pasta_cache, idioma="pt"):
    global PASTA_CACHE, IDIOMA_TRADUCAO
    PASTA_CACHE, IDIOMA_TRADUCAO = pasta_cache, idioma


# ------------------------------ internet ------------------------------
def http_get(url: str, timeout: float = 8, ua: str = UA_APP, headers: dict = None) -> str:
    h = {"User-Agent": ua}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_json(url: str, **kw):
    return json.loads(http_get(url, **kw))


def norm(texto: str) -> str:
    return re.sub(r"\W+", "", (texto or "").lower())


# ---------------------------- limpeza de nomes ------------------------
RUIDO = re.compile(
    r"\b(nightcore|official|music video|lyric video|lyrics?|video|audio|visualizer|"
    r"hd|hq|4k|sped up|slowed|reverb|mv)\b",
    re.IGNORECASE,
)


def limpar(texto: str) -> str:
    """Tira (parênteses), [colchetes], 'feat.', 'Nightcore', 'Official Video' etc."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]|【[^】]*】|「[^」]*」", " ", texto or "")
    t = re.sub(r"\b(feat|ft)\b\.?.*$", " ", t, flags=re.IGNORECASE)
    t = RUIDO.sub(" ", t)
    t = re.sub(r"\s+-\s*Topic$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+", " ", t).strip(" -–—|•:")
    return t


def montar_consultas(titulo: str, artista: str):
    t = limpar(titulo) or (titulo or "").strip()
    a = limpar(artista)
    consultas = []
    if " - " in t:
        consultas.append(t.replace(" - ", " "))
        consultas.append(t.split(" - ", 1)[1])
    else:
        if a:
            consultas.append(f"{a} {t}")
        consultas.append(t)
    vistos, finais = set(), []
    for c in consultas:
        c = c.strip()
        if c and c.lower() not in vistos:
            vistos.add(c.lower())
            finais.append(c)
    return finais


# ---------------------------- fonte 1: LRCLIB --------------------------
_PADRAO_LRC = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def interpretar_lrc(lrc: str, escala: float):
    linhas = []
    for linha in lrc.splitlines():
        marcas = _PADRAO_LRC.findall(linha)
        if not marcas:
            continue
        texto = _PADRAO_LRC.sub("", linha).strip()
        for minutos, segundos in marcas:
            linhas.append(((int(minutos) * 60 + float(segundos)) * escala, texto))
    linhas.sort(key=lambda x: x[0])
    return linhas


def lrclib_buscar(titulo: str, artista: str, dur: float):
    """Retorna (linhas_com_tempo | None, texto_puro | None)."""
    texto_puro = None
    for consulta in montar_consultas(titulo, artista):
        try:
            resultados = http_json("https://lrclib.net/api/search?q=" + urllib.parse.quote_plus(consulta))
        except Exception:
            continue
        for item in resultados:
            dur_lrc = item.get("duration") or 0
            escala = 1.0
            if dur > 0 and dur_lrc > 0:
                escala = dur / dur_lrc
                if not 0.7 <= escala <= 1.4:
                    continue            # duração muito diferente: provavelmente outra música
                if abs(escala - 1) < 0.02:
                    escala = 1.0        # nightcore/slowed: ajusta o tempo da letra
            if item.get("syncedLyrics"):
                linhas = interpretar_lrc(item["syncedLyrics"], escala)
                if linhas:
                    return linhas, None
            if texto_puro is None and item.get("plainLyrics"):
                texto_puro = item["plainLyrics"]
    return None, texto_puro


# --------------------- fonte 2: legendas do YouTube -------------------
def _coletar_videos(no, saida):
    if isinstance(no, dict):
        vr = no.get("videoRenderer")
        if isinstance(vr, dict):
            saida.append(vr)
            return
        for v in no.values():
            _coletar_videos(v, saida)
    elif isinstance(no, list):
        for v in no:
            _coletar_videos(v, saida)


def _duracao_texto(t: str) -> int:
    try:
        partes = [int(p) for p in (t or "").split(":")]
    except ValueError:
        return 0
    total = 0
    for p in partes:
        total = total * 60 + p
    return total


def achar_video_youtube(titulo: str, artista: str, dur: float):
    """Descobre o ID do vídeo que está tocando (o Windows não informa o link)."""
    q = urllib.parse.quote_plus(f"{titulo} {artista}".strip())
    html = http_get(
        "https://www.youtube.com/results?search_query=" + q, timeout=10, ua=UA_NAV,
        headers={"Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8", "Cookie": "CONSENT=YES+1"},
    )
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.DOTALL)
    if not m:
        return None
    videos = []
    _coletar_videos(json.loads(m.group(1)), videos)

    nt, na = norm(titulo), norm(artista)
    melhor, melhor_pontos = None, 0
    for vr in videos[:15]:
        try:
            vid = vr["videoId"]
            t = "".join(r.get("text", "") for r in vr["title"]["runs"])
            canal = "".join(r.get("text", "") for r in vr.get("ownerText", {}).get("runs", []))
            d = _duracao_texto(vr.get("lengthText", {}).get("simpleText", ""))
        except Exception:
            continue
        pontos = 0
        tt = norm(t)
        if tt == nt:
            pontos += 4
        elif nt and tt and (nt in tt or tt in nt):
            pontos += 2
        if na and norm(canal) == na:
            pontos += 2
        if dur > 0 and d > 0:
            if abs(d - dur) <= 2:
                pontos += 3
            elif abs(d - dur) > 10:
                pontos -= 4
        if pontos > melhor_pontos:
            melhor, melhor_pontos = vid, pontos
    return melhor if melhor_pontos >= 4 else None


def _snippet(s):
    if isinstance(s, dict):
        return float(s.get("start", 0)), s.get("text", "")
    return float(getattr(s, "start", 0)), getattr(s, "text", "")


def _linhas_da_legenda(transcript):
    linhas = []
    for s in transcript.fetch():
        t, txt = _snippet(s)
        txt = re.sub(r"\[[^\]]*\]|[♪♬♫]", " ", unescape(txt or ""))
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            linhas.append((t, txt))
    return linhas


def alinhar(orig, trad):
    """Para cada linha original, escolhe o texto traduzido cujo início é o mais próximo."""
    if len(orig) == len(trad):
        return [x for _, x in trad]
    tempos = [t for t, _ in trad]
    saida = []
    for t, _ in orig:
        i = bisect.bisect_left(tempos, t)
        cands = [j for j in (i - 1, i) if 0 <= j < len(tempos)]
        j = min(cands, key=lambda k: abs(tempos[k] - t))
        saida.append(trad[j][1])
    return saida


def legendas_youtube(video_id: str, dur: float):
    """Retorna {'linhas', 'traducao'} usando as legendas (e a tradução) do próprio YouTube."""
    if YouTubeTranscriptApi is None:
        return None
    try:
        lista = list(YouTubeTranscriptApi().list(video_id))
    except AttributeError:                       # versões antigas da biblioteca
        lista = list(YouTubeTranscriptApi.list_transcripts(video_id))

    destino = IDIOMA_TRADUCAO.lower()
    manuais = [t for t in lista if not t.is_generated]
    geradas = [t for t in lista if t.is_generated] if ACEITAR_LEGENDA_AUTOMATICA else []
    nao_destino = [t for t in manuais if not t.language_code.lower().startswith(destino)]

    orig = None
    for grupo in (nao_destino, manuais, geradas):
        if grupo:
            orig = grupo[0]
            break
    if orig is None:
        return None

    linhas = _linhas_da_legenda(orig)
    if len(linhas) < 6:
        return None
    if dur > 0 and linhas[-1][0] > dur + 10:
        return None

    trad = None
    if not orig.language_code.lower().startswith(destino):
        try:
            em_destino = [t for t in manuais if t.language_code.lower().startswith(destino)]
            if em_destino:
                trad_linhas = _linhas_da_legenda(em_destino[0])
            elif orig.is_translatable:
                trad_linhas = _linhas_da_legenda(orig.translate(destino))
            else:
                trad_linhas = None
            if trad_linhas:
                trad = alinhar(linhas, trad_linhas)
        except Exception:
            trad = None
    return {"linhas": linhas, "traducao": trad}


# ------------------------ fonte 3: texto sem tempos -------------------
def lyrics_ovh(titulo: str, artista: str):
    t, a = limpar(titulo), limpar(artista)
    if " - " in t:
        a, t = t.split(" - ", 1)
    if not a or not t:
        return None
    url = ("https://api.lyrics.ovh/v1/" + urllib.parse.quote(a.strip(), safe="")
           + "/" + urllib.parse.quote(t.strip(), safe=""))
    try:
        texto = (http_json(url, timeout=6).get("lyrics") or "").strip()
    except Exception:
        return None
    return texto if len(texto.splitlines()) >= 8 else None


def letra_dos_comentarios(video_id: str):
    """Procura nos comentários mais relevantes um que pareça a letra completa (exige chave de API)."""
    if not YOUTUBE_API_KEY:
        return None
    url = ("https://www.googleapis.com/youtube/v3/commentThreads?part=snippet&order=relevance"
           "&maxResults=100&textFormat=plainText&videoId=" + urllib.parse.quote(video_id)
           + "&key=" + urllib.parse.quote(YOUTUBE_API_KEY))
    try:
        dados = http_json(url, timeout=10)
    except Exception:
        return None
    melhor = None
    for item in dados.get("items", []):
        try:
            texto = item["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
        except Exception:
            continue
        linhas = [l.strip() for l in texto.splitlines() if l.strip()]
        if len(linhas) < 12 or max(len(l) for l in linhas) > 120:
            continue
        media = sum(len(l) for l in linhas) / len(linhas)
        if not 12 <= media <= 70:
            continue
        if sum(1 for l in linhas if re.search(r"https?://|@\w", l)) > 1:
            continue
        if melhor is None or len(linhas) > len(melhor):
            melhor = linhas
    return "\n".join(melhor) if melhor else None


def estimar_tempos(texto: str, dur: float):
    """Sem tempos reais: distribui as linhas pela música, proporcional ao tamanho de cada uma."""
    linhas = []
    for l in (texto or "").splitlines():
        l = l.strip()
        if not l or re.fullmatch(r"\[.*\]", l) or l.lower().startswith("paroles de la chanson"):
            continue
        linhas.append(l)
    if dur <= 0 or len(linhas) < 4:
        return []
    inicio, fim = min(12.0, dur * 0.06), dur * 0.95
    pesos = [max(len(l), 8) for l in linhas]
    total = float(sum(pesos))
    t, saida = inicio, []
    for l, p in zip(linhas, pesos):
        saida.append((t, l))
        t += (fim - inicio) * p / total
    return saida


# ------------------------------ tradução ------------------------------
def _gtx(texto: str, destino: str):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl="
           + urllib.parse.quote(destino) + "&dt=t&q=" + urllib.parse.quote(texto))
    dados = json.loads(http_get(url, timeout=10, ua=UA_NAV))
    traduzido = "".join(seg[0] for seg in dados[0] if seg and seg[0])
    idioma = dados[2] if len(dados) > 2 and isinstance(dados[2], str) else ""
    return traduzido, idioma


def traduzir_linhas(textos, destino: str):
    """Retorna (status, lista). status: 'ok' | 'ja_no_idioma' | 'erro'. Lista tem o mesmo tamanho de textos."""
    indices = [i for i, t in enumerate(textos) if t.strip()]
    saida = [""] * len(textos)

    blocos, atual, tam = [], [], 0
    for i in indices:
        custo = len(urllib.parse.quote(textos[i])) + 3
        if atual and tam + custo > 1700:        # limite de tamanho da URL
            blocos.append(atual)
            atual, tam = [], 0
        atual.append(i)
        tam += custo
    if atual:
        blocos.append(atual)

    primeiro = True
    for bloco in blocos:
        entrada = [textos[i].replace("\n", " ") for i in bloco]
        try:
            traduzido, idioma = _gtx("\n".join(entrada), destino)
        except Exception:
            return "erro", None
        if primeiro:
            primeiro = False
            if idioma.lower().startswith(destino.lower()):
                return "ja_no_idioma", None
        partes = traduzido.rstrip("\n").split("\n")
        if len(partes) != len(bloco):           # o tradutor juntou/separou linhas: traduz uma a uma
            partes = []
            for linha in entrada:
                try:
                    partes.append(_gtx(linha, destino)[0])
                except Exception:
                    partes.append("")
                time.sleep(0.1)
        for i, p in zip(bloco, partes):
            saida[i] = p.strip()
    return "ok", saida




# ============================ cache e serviço ============================
def _chave_cache(titulo, artista):
    return hashlib.sha1(f"{titulo}|{artista}".lower().encode("utf-8")).hexdigest()[:24]


def _cache_ler(chave):
    try:
        with open(os.path.join(PASTA_CACHE, chave + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_salvar(chave, dados):
    try:
        os.makedirs(PASTA_CACHE, exist_ok=True)
        with open(os.path.join(PASTA_CACHE, chave + ".json"), "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
    except Exception:
        pass


def _salvar_letra(titulo, artista, linhas, trad, tipo, fonte, dur, traduzido):
    if USAR_CACHE and PASTA_CACHE:
        _cache_salvar(_chave_cache(titulo, artista), {
            "linhas": [[t, x] for t, x in linhas], "traducao": trad, "tipo": tipo,
            "fonte": fonte, "dur": dur, "traduzido": traduzido})


def traduzir_e_enviar(titulo, artista, dur, linhas, tipo, fonte, enviar, obsoleto=lambda: False):
    status, lista = traduzir_linhas([x for _, x in linhas], IDIOMA_TRADUCAO)
    if obsoleto():
        return
    if status == "ok":
        enviar(("traducao", lista))
    _salvar_letra(titulo, artista, linhas, lista if status == "ok" else None, tipo, fonte, dur,
                  traduzido=(status != "erro"))


def obter_letra(titulo, artista, dur, pode_yt, quer_trad, enviar, obsoleto=lambda: False):
    """Busca a letra (cache > LRCLIB > legendas do YouTube > texto puro). Envia ('letra', pacote)
    e depois, se pedido, ('traducao', lista)."""
    if USAR_CACHE and PASTA_CACHE:
        c = _cache_ler(_chave_cache(titulo, artista))
        if c and c.get("linhas"):
            linhas = [(float(t), x) for t, x in c["linhas"]]
            tipo = c.get("tipo", "sync")
            if tipo == "estimada" and dur > 0 and (c.get("dur") or 0) > 0:
                k = dur / c["dur"]
                linhas = [(t * k, x) for t, x in linhas]
            enviar(("letra", {"linhas": linhas, "traducao": c.get("traducao"), "tipo": tipo,
                              "fonte": c.get("fonte", "")}))
            if quer_trad and not c.get("traduzido"):
                traduzir_e_enviar(titulo, artista, dur, linhas, tipo, c.get("fonte", ""), enviar, obsoleto)
            return

    linhas, trad, tipo, fonte, texto_puro, video_id = None, None, "sync", "", None, None
    try:
        linhas, texto_puro = lrclib_buscar(titulo, artista, dur)
        if linhas:
            fonte = "LRCLIB"
    except Exception:
        pass
    if obsoleto():
        return

    if not linhas and pode_yt:
        try:
            video_id = achar_video_youtube(titulo, artista, dur)
        except Exception:
            video_id = None
        if video_id:
            try:
                r = legendas_youtube(video_id, dur)
            except Exception:
                r = None
            if r:
                linhas, trad, fonte = r["linhas"], r["traducao"], "legenda do YouTube"
    if obsoleto():
        return

    if not linhas:
        texto = texto_puro or lyrics_ovh(titulo, artista)
        if not texto and video_id and YOUTUBE_API_KEY:
            texto = letra_dos_comentarios(video_id)
        if texto:
            est = estimar_tempos(texto, dur)
            if est:
                linhas, tipo, fonte = est, "estimada", "texto"
    if not linhas or obsoleto():
        return

    enviar(("letra", {"linhas": linhas, "traducao": trad, "tipo": tipo, "fonte": fonte}))
    if trad is not None:
        _salvar_letra(titulo, artista, linhas, trad, tipo, fonte, dur, traduzido=True)
    elif quer_trad:
        traduzir_e_enviar(titulo, artista, dur, linhas, tipo, fonte, enviar, obsoleto)
    else:
        _salvar_letra(titulo, artista, linhas, None, tipo, fonte, dur, traduzido=False)


def obter_sync(titulo, artista, dur, pode_yt, quer_trad):
    """Versão bloqueante (usada pela API do karaokê). Retorna o pacote ou None."""
    msgs = []
    obter_letra(titulo, artista, dur, pode_yt, quer_trad, msgs.append)
    pacote = None
    for tipo, dado in msgs:
        if tipo == "letra":
            pacote = dict(dado)
        elif tipo == "traducao" and pacote is not None:
            pacote["traducao"] = dado
    return pacote


class Servico:
    """Fila em segundo plano para o overlay: nunca trava a interface."""

    def __init__(self):
        self.fila = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    def pedir(self, musica, titulo, artista, dur, pode_yt, quer_trad, destino, obsoleto):
        self.fila.put(("letra", musica, titulo, artista, dur, pode_yt, quer_trad, destino, obsoleto))

    def pedir_traducao(self, musica, titulo, artista, dur, linhas, tipo, fonte, destino, obsoleto):
        self.fila.put(("traduzir", musica, titulo, artista, dur, linhas, tipo, fonte, destino, obsoleto))

    def _loop(self):
        while True:
            p = self.fila.get()
            try:
                musica, destino, obs = p[1], p[-2], p[-1]
                env = lambda m: destino.put((m[0], musica, m[1]))
                if obs():
                    continue
                if p[0] == "letra":
                    _, _, titulo, artista, dur, pode_yt, quer, _, _ = p
                    obter_letra(titulo, artista, dur, pode_yt, quer, env, obs)
                else:
                    _, _, titulo, artista, dur, linhas, tipo, fonte, _, _ = p
                    traduzir_e_enviar(titulo, artista, dur, linhas, tipo, fonte, env, obs)
            except Exception:
                pass
