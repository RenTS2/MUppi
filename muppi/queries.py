"""Consultas ao banco (resumo, biblioteca, histórico, playlists)."""
import json
import time

from .db import Banco
from .util import ErroApi

MIN_SEGUNDOS_PADRAO = 30

TIPO = "COALESCE(f.tipo_manual, f.tipo_auto)"


def _meia_noite(epoca=None):
    lt = time.localtime(epoca or time.time())
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


def _desde(periodo):
    m = _meia_noite()
    return {"hoje": m, "7d": m - 6 * 86400, "30d": m - 29 * 86400}.get(periodo, 0)


def _tipos_contados(b: Banco):
    return "('musica','incerto')" if b.cfg_bool("incerto_conta", False) else "('musica')"


def _faixa_dict(f):
    if "motivos" in f and isinstance(f["motivos"], str):
        try:
            f["motivos"] = json.loads(f["motivos"])
        except Exception:
            f["motivos"] = []
    return f


def consulta_resumo(b: Banco, periodo: str):
    desde, minimo, tipos = _desde(periodo), b.cfg_int("min_segundos", MIN_SEGUNDOS_PADRAO), _tipos_contados(b)
    base = (f"FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
            f"WHERE e.inicio >= ? AND {TIPO} IN {tipos}")

    tot = b.um(
        "SELECT COALESCE(SUM(e.segundos),0) AS segundos, "
        "COALESCE(SUM(e.segundos >= ?),0) AS reproducoes, "
        "COUNT(DISTINCT CASE WHEN e.segundos >= ? THEN f.id END) AS faixas, "
        "COUNT(DISTINCT CASE WHEN e.segundos >= ? THEN f.artista END) AS artistas " + base,
        (minimo, minimo, minimo, desde))

    top_faixas = b.q(
        "SELECT f.id, f.titulo, f.artista, f.capa, SUM(e.segundos >= ?) AS plays, SUM(e.segundos) AS segundos "
        + base + " GROUP BY f.id HAVING plays > 0 ORDER BY plays DESC, segundos DESC LIMIT 10",
        (minimo, desde))

    top_artistas = b.q(
        "SELECT f.artista, SUM(e.segundos >= ?) AS plays, SUM(e.segundos) AS segundos, "
        "COUNT(DISTINCT f.id) AS faixas, MIN(f.id) AS faixa_id, MAX(f.capa) AS capa "
        + base + " AND f.artista <> '' GROUP BY f.artista HAVING plays > 0 "
        "ORDER BY segundos DESC LIMIT 8", (minimo, desde))

    # últimos 14 dias (independente do período escolhido)
    inicio14 = _meia_noite() - 13 * 86400
    brutos = {r["d"]: r["s"] for r in b.q(
        "SELECT date(e.inicio,'unixepoch','localtime') AS d, SUM(e.segundos) AS s "
        + base + " GROUP BY d", (inicio14,))}
    por_dia = []
    for i in range(14):
        dia = time.localtime(inicio14 + i * 86400 + 3600)
        chave = time.strftime("%Y-%m-%d", dia)
        por_dia.append({"data": chave, "segundos": brutos.get(chave, 0)})

    horas = b.q("SELECT CAST(strftime('%H', e.inicio,'unixepoch','localtime') AS INTEGER) AS h, "
                "SUM(e.segundos) AS s " + base + " GROUP BY h ORDER BY s DESC LIMIT 1", (desde,))

    videos = b.um(f"SELECT COALESCE(SUM(e.segundos),0) AS s FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
                  f"WHERE e.inicio >= ? AND {TIPO}='video'", (desde,))
    pendentes = b.um(f"SELECT COUNT(*) AS n FROM faixas f WHERE {TIPO}='incerto' "
                     f"AND EXISTS (SELECT 1 FROM execucoes e WHERE e.faixa_id=f.id)")

    return {
        "periodo": periodo, "totais": tot, "top_faixas": top_faixas, "top_artistas": top_artistas,
        "por_dia": por_dia, "melhor_hora": horas[0]["h"] if horas else None,
        "segundos_videos": videos["s"], "pendentes": pendentes["n"],
    }


def consulta_biblioteca(b: Banco, tipo: str, texto: str, ordem: str, genero: str = "", regiao: str = ""):
    minimo = b.cfg_int("min_segundos", MIN_SEGUNDOS_PADRAO)
    cond = {"musica": f"{TIPO}='musica'", "revisar": f"{TIPO}='incerto'",
            "video": f"{TIPO}='video'"}.get(tipo, f"{TIPO} IN ('musica','incerto')")
    ordenar = {
        "recentes": "ultima DESC", "plays": "plays DESC, segundos DESC", "tempo": "segundos DESC",
        "az": "f.titulo COLLATE NOCASE", "artista": "f.artista COLLATE NOCASE, f.titulo COLLATE NOCASE",
    }.get(ordem, "ultima DESC")
    args = [minimo]
    filtro = ""
    if texto:
        filtro = " AND (f.titulo LIKE ? OR f.artista LIKE ?)"
        args += [f"%{texto}%", f"%{texto}%"]
    if genero:
        filtro += " AND f.genero = ?"
        args.append(genero)
    if regiao:
        filtro += " AND f.regiao = ?"
        args.append(regiao)
    linhas = b.q(
        f"SELECT f.id, f.titulo, f.artista, f.album, f.duracao, f.capa, f.video_id, {TIPO} AS tipo, f.genero, f.regiao, f.cat_fonte, "
        f"f.tipo_manual IS NOT NULL AS manual, f.pontos, f.motivos, "
        f"COALESCE(SUM(e.segundos >= ?),0) AS plays, COALESCE(SUM(e.segundos),0) AS segundos, "
        f"MAX(e.inicio) AS ultima, MIN(e.inicio) AS primeira "
        f"FROM faixas f LEFT JOIN execucoes e ON e.faixa_id=f.id "
        f"WHERE {cond}{filtro} GROUP BY f.id HAVING COUNT(e.id) > 0 ORDER BY {ordenar} LIMIT 5000", args)
    return [_faixa_dict(l) for l in linhas]


def consulta_historico(b: Banco, limite: int, offset: int, incluir_videos: bool):
    cond = f"{TIPO} IN ('musica','incerto')" if not incluir_videos else "1=1"
    return b.q(
        f"SELECT e.id, e.inicio, e.segundos, e.completa, f.id AS faixa_id, f.titulo, f.artista, f.capa, "
        f"f.duracao, {TIPO} AS tipo FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
        f"WHERE e.segundos >= 5 AND {cond} ORDER BY e.inicio DESC LIMIT ? OFFSET ?", (limite, offset))


def consulta_playlists(b: Banco):
    lista = b.q("SELECT p.id, p.nome, p.criada, COUNT(pf.faixa_id) AS n, COALESCE(SUM(f.duracao),0) AS duracao "
                "FROM playlists p LEFT JOIN playlist_faixas pf ON pf.playlist_id=p.id "
                "LEFT JOIN faixas f ON f.id=pf.faixa_id GROUP BY p.id ORDER BY p.criada")
    for p in lista:
        p["capas"] = [r["id"] for r in b.q(
            "SELECT f.id FROM playlist_faixas pf JOIN faixas f ON f.id=pf.faixa_id "
            "WHERE pf.playlist_id=? AND f.capa IS NOT NULL ORDER BY pf.posicao LIMIT 4", (p["id"],))]
    return lista


def consulta_playlist(b: Banco, pid: int):
    p = b.um("SELECT id, nome, criada FROM playlists WHERE id=?", (pid,))
    if not p:
        raise ErroApi("Playlist não encontrada.", 404)
    p["faixas"] = [_faixa_dict(f) for f in b.q(
        f"SELECT f.id, f.titulo, f.artista, f.duracao, f.capa, f.video_id, {TIPO} AS tipo, pf.posicao "
        f"FROM playlist_faixas pf JOIN faixas f ON f.id=pf.faixa_id WHERE pf.playlist_id=? "
        f"ORDER BY pf.posicao, f.titulo", (pid,))]
    return p


