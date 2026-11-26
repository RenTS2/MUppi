"""Rotas da API para os recursos do MUppi (ajustes, categorias, karaokê, insights, atalhos, IA)."""
import time

from . import lyrics
from .ai import sugestoes_claude
from .categorias import GENEROS, REGIOES, aplicar_categoria
from .hotkeys import ROTULOS, normalizar
from .insights import insights_semana, sugestoes_locais
from .queries import TIPO, _desde, _tipos_contados
from .server import CTX, _int, _pl_adicionar, _q1, rota
from .db import ATALHOS_PADRAO
from .util import VERSAO, ErroApi, pode_ser_youtube

PRESETS = ["topo-direita", "topo-esquerda", "baixo-esquerda", "baixo-direita", "topo-centro", "baixo-centro"]
BOOLS = ("registrar_videos", "incerto_conta", "ia_online", "ia_claude", "overlay_ativo", "overlay_letra",
         "overlay_traducao", "overlay_esconder_pausado", "overlay_capa", "overlay_girar", "overlay_viz",
         "overlay_letra_estimada", "ia_traducao")


# ------------------------------ ajustes ------------------------------
def _config():
    d = CTX.ajustes.publicos()
    an = getattr(CTX, "analisador", None)
    d.update({"pasta": CTX.pasta, "versao": VERSAO, "presets": PRESETS,
              "viz_estado": dict(an.estado) if an else {"ok": False, "erro": "indisponível"}})
    return d


@rota("GET", r"config")
def api_config_get(query, corpo):
    return _config()


@rota("POST", r"config")
def api_config_set(query, corpo):
    aj = CTX.ajustes
    for k, v in corpo.items():
        if k in BOOLS:
            aj.set(k, bool(v))
        elif k == "min_segundos":
            aj.set(k, max(5, min(_int(v, k), 600)))
        elif k == "overlay_opacidade":
            aj.set(k, max(40, min(_int(v, k), 100)))
        elif k == "tema":
            if v not in ("auto", "escuro", "claro"):
                raise ErroApi("Tema inválido.")
            aj.set(k, v)
        elif k == "overlay_viz_modo":
            if v not in ("real", "simulado"):
                raise ErroApi("Modo do visualizador inválido.")
            aj.set(k, v)
        elif k == "overlay_viz_cor":
            if v not in ("capa", "ambar", "verde", "ciano", "rosa"):
                raise ErroApi("Cor inválida.")
            aj.set(k, v)
        elif k == "overlay_modo":
            if v not in ("sempre", "ao-trocar"):
                raise ErroApi("Modo inválido.")
            aj.set(k, v)
        elif k == "overlay_pos":
            if not isinstance(v, dict) or (v.get("preset") not in PRESETS and not ("x" in v and "y" in v)):
                raise ErroApi("Posição inválida.")
            aj.set(k, {"preset": v["preset"]} if "preset" in v else {"x": _int(v["x"]), "y": _int(v["y"])})
        elif k == "claude_chave":
            aj.set(k, str(v).strip()[:300])
        elif k == "claude_modelo":
            aj.set(k, str(v).strip()[:80] or "claude-haiku-5-5")
        else:
            raise ErroApi(f"Ajuste desconhecido: {k}")
    return _config()


# ------------------------------ atalhos ------------------------------
@rota("GET", r"atalhos")
def api_atalhos(query, corpo):
    return CTX.atalhos.estado()


@rota("POST", r"atalhos")
def api_atalhos_set(query, corpo):
    acao, combo = corpo.get("acao"), (corpo.get("combo") or "").strip()
    if acao not in ROTULOS:
        raise ErroApi("Ação desconhecida.")
    if combo:
        combo = normalizar(combo)
        if not combo:
            raise ErroApi("Combinação inválida. Use ao menos uma tecla modificadora (Ctrl, Alt, Shift) mais uma tecla.")
        outros = {a: c for a, c in CTX.ajustes.get("atalhos").items() if a != acao}
        dono = next((a for a, c in outros.items() if (c or "").lower() == combo.lower()), None)
        if dono:
            raise ErroApi(f"Essa combinação já é usada em “{ROTULOS[dono]}”.")
    CTX.ajustes.set("atalhos", {**CTX.ajustes.get("atalhos"), acao: combo})
    CTX.atalhos.recarregar()
    time.sleep(0.15)
    return CTX.atalhos.estado()


@rota("POST", r"atalhos/restaurar")
def api_atalhos_restaurar(query, corpo):
    acao = corpo.get("acao")
    novo = dict(ATALHOS_PADRAO) if not acao else {**CTX.ajustes.get("atalhos"), acao: ATALHOS_PADRAO[acao]}
    CTX.ajustes.set("atalhos", novo)
    CTX.atalhos.recarregar()
    time.sleep(0.15)
    return CTX.atalhos.estado()


@rota("POST", r"overlay/comando")
def api_overlay_cmd(query, corpo):
    cmd = corpo.get("cmd")
    if cmd not in ("alternar", "mover", "posicao", "letra", "traducao", "adiantar", "atrasar"):
        raise ErroApi("Comando desconhecido.")
    CTX.cmd.put(cmd)
    return {"ok": True}


# --------------------------- karaokê e categorias ---------------------------
def _faixa_letra(fid):
    f = CTX.banco.um("SELECT titulo, artista, duracao, app FROM faixas WHERE id=?", (int(fid),))
    if not f:
        raise ErroApi("Faixa não encontrada.", 404)
    return f


@rota("GET", r"faixa/(\d+)/letra")
def api_letra(query, corpo, fid):
    f = _faixa_letra(fid)
    refazer = _q1(query, "refazer") == "1"
    pacote = lyrics.obter_sync(f["titulo"], f["artista"], f["duracao"] or 0, pode_ser_youtube(f["app"]),
                               _q1(query, "traduzir", "1") == "1", ignorar_cache=refazer)
    if refazer:
        CTX.cmd.put("recarregar_letra")
    if not pacote:
        return {"linhas": []}
    return {"linhas": [[t, x] for t, x in pacote["linhas"]], "traducao": pacote.get("traducao"),
            "tipo": pacote.get("tipo", "sync"), "fonte": pacote.get("fonte", ""), "origem": pacote.get("origem"),
            "confianca": pacote.get("confianca", "alta"), "fonte_traducao": pacote.get("fonte_traducao", "")}


@rota("GET", r"faixa/(\d+)/letras/candidatas")
def api_letras_candidatas(query, corpo, fid):
    f = _faixa_letra(fid)
    try:
        return lyrics.candidatas_para_ui(f["titulo"], f["artista"], f["duracao"] or 0, pode_ser_youtube(f["app"]))
    except Exception:
        return []


@rota("POST", r"faixa/(\d+)/letras/escolher")
def api_letras_escolher(query, corpo, fid):
    f = _faixa_letra(fid)
    try:
        lyrics.escolher_letra(f["titulo"], f["artista"], f["duracao"] or 0, _int(corpo.get("lrclib_id"), "lrclib_id"))
    except ValueError as e:
        raise ErroApi(str(e))
    except ErroApi:
        raise
    except Exception:
        raise ErroApi("Não consegui baixar essa letra agora. Verifique a internet e tente de novo.")
    CTX.cmd.put("recarregar_letra")
    return {"ok": True}


@rota("POST", r"faixa/(\d+)/letras/sem")
def api_letras_sem(query, corpo, fid):
    f = _faixa_letra(fid)
    lyrics.marcar_sem_letra(f["titulo"], f["artista"])
    CTX.cmd.put("recarregar_letra")
    return {"ok": True}


@rota("POST", r"letras/limpar")
def api_letras_limpar(query, corpo):
    return {"removidas": lyrics.limpar_cache(manter_manuais=bool(corpo.get("manter_manuais", True)))}


@rota("POST", r"faixa/categoria")
def api_categoria(query, corpo):
    b, fid = CTX.banco, _int(corpo.get("id"))
    f = b.um("SELECT artista FROM faixas WHERE id=?", (fid,))
    if not f:
        raise ErroApi("Faixa não encontrada.", 404)
    genero = (corpo.get("genero") or "").strip()[:40] or None
    regiao = (corpo.get("regiao") or "").strip()[:40] or None
    ids = [fid]
    if corpo.get("canal") and f["artista"]:
        ids = [r["id"] for r in b.q("SELECT id FROM faixas WHERE LOWER(artista)=?", (f["artista"].lower(),))]
    for i in ids:
        aplicar_categoria(b, i, genero, regiao, "manual")
    return {"ok": True, "alteradas": len(ids)}


@rota("GET", r"categorias")
def api_categorias(query, corpo):
    b = CTX.banco
    base = (f"FROM faixas f WHERE {TIPO} IN ('musica','incerto') AND EXISTS (SELECT 1 FROM execucoes e WHERE e.faixa_id=f.id) ")
    return {
        "generos": b.q(f"SELECT f.genero AS nome, COUNT(*) AS n {base} AND f.genero IS NOT NULL GROUP BY f.genero ORDER BY n DESC"),
        "regioes": b.q(f"SELECT f.regiao AS nome, COUNT(*) AS n {base} AND f.regiao IS NOT NULL GROUP BY f.regiao ORDER BY n DESC"),
        "lista_generos": GENEROS, "lista_regioes": REGIOES,
    }


@rota("GET", r"generos")
def api_generos(query, corpo):
    b = CTX.banco
    desde = _desde(_q1(query, "periodo", "7d"))
    return b.q(f"SELECT COALESCE(f.genero,'Sem categoria') AS nome, SUM(e.segundos) AS segundos "
               f"FROM execucoes e JOIN faixas f ON f.id=e.faixa_id WHERE e.inicio >= ? AND {TIPO} IN {_tipos_contados(b)} "
               f"GROUP BY nome ORDER BY segundos DESC LIMIT 8", (desde,))


# ------------------------------ apagar ------------------------------
@rota("POST", r"historico/excluir")
def api_hist_excluir(query, corpo):
    CTX.banco.x("DELETE FROM execucoes WHERE id=?", (_int(corpo.get("id")),))
    return {"ok": True}


@rota("POST", r"faixa/excluir")
def api_faixa_excluir(query, corpo):
    fid = _int(corpo.get("id"))
    CTX.banco.x("DELETE FROM faixas WHERE id=?", (fid,))     # apaga também histórico e playlists (cascata)
    CTX.rastreador.esquecer(fid)
    return {"ok": True}


# ----------------------------- insights / IA -----------------------------
@rota("GET", r"insights")
def api_insights(query, corpo):
    return insights_semana(CTX.banco)


@rota("GET", r"sugestoes")
def api_sugestoes(query, corpo):
    return sugestoes_locais(CTX.banco)


@rota("POST", r"sugestoes/claude")
def api_sugestoes_claude(query, corpo):
    try:
        return sugestoes_claude(CTX.banco, CTX.ajustes)
    except RuntimeError as e:
        raise ErroApi(str(e), 400)


@rota("POST", r"sugestoes/criar")
def api_sugestao_criar(query, corpo):
    nome = (corpo.get("nome") or "").strip()[:80]
    if not nome:
        raise ErroApi("Playlist sem nome.")
    pid = CTX.banco.x("INSERT INTO playlists(nome, criada) VALUES(?,?)", (nome, time.time()))
    for fid in corpo.get("faixas", []):
        _pl_adicionar(pid, _int(fid, "faixa"))
    return {"id": pid}


@rota("POST", r"ia/analisar")
def api_ia_analisar(query, corpo):
    return {"enfileiradas": CTX.enriq.analisar_tudo()}


@rota("GET", r"ia/estado")
def api_ia_estado(query, corpo):
    e = CTX.enriq
    return {**e.estado, "fila": e.fila.qsize(), "pendentes_ia": len(e.pend_ia)}


@rota("GET", r"sobre")
def api_sobre(query, corpo):
    return {"versao": VERSAO, "creditos": "Criado por Filippe Oliveira com a ajuda do Claude (Anthropic), em modo vibe coding."}
