"""Insights semanais e sugestões de playlists, calculados localmente a partir do seu histórico."""
import time

from .queries import MIN_SEGUNDOS_PADRAO, TIPO, _meia_noite

SEM_GENERO, SEM_REGIAO = "Sem categoria", "Sem região"


def fmt(seg):
    seg = int(round(seg))
    h, m = seg // 3600, (seg % 3600) // 60
    if h:
        return f"{h} h {m:02d} min" if m else f"{h} h"
    return f"{m} min" if m else f"{seg} s"


def _plural(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


def _tipos(b):
    return "('musica','incerto')" if b.cfg_bool("incerto_conta", False) else "('musica')"


def _janela(b, ini, fim):
    """Totais por gênero, região e artista entre ini e fim."""
    r = {"total": 0.0, "gen": {}, "reg": {}, "art": set()}
    for l in b.q(f"SELECT COALESCE(f.genero,'{SEM_GENERO}') AS g, COALESCE(f.regiao,'{SEM_REGIAO}') AS r, "
                 f"f.artista AS a, SUM(e.segundos) AS s FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
                 f"WHERE e.inicio >= ? AND e.inicio < ? AND {TIPO} IN {_tipos(b)} GROUP BY g, r, a", (ini, fim)):
        r["total"] += l["s"]
        r["gen"][l["g"]] = r["gen"].get(l["g"], 0) + l["s"]
        r["reg"][l["r"]] = r["reg"].get(l["r"], 0) + l["s"]
        if l["a"]:
            r["art"].add(l["a"])
    return r


def insights_semana(b):
    """Compara os últimos 7 dias com os 7 dias anteriores. Retorna [{'tipo','sinal','texto'}]."""
    agora = time.time()
    fim_atual = _meia_noite() + 86400
    ini_atual = fim_atual - 7 * 86400
    ini_ant = ini_atual - 7 * 86400
    at, an = _janela(b, ini_atual, fim_atual), _janela(b, ini_ant, ini_atual)
    if at["total"] < 60:
        return [{"tipo": "vazio", "sinal": "igual",
                 "texto": "Ouça mais algumas músicas e a análise da sua semana aparece aqui."}]
    tem_ant = an["total"] >= 60
    out = []

    if tem_ant:
        d = at["total"] - an["total"]
        if abs(d) >= 300:
            pct = round(abs(d) / an["total"] * 100)
            out.append({"tipo": "total", "sinal": "up" if d > 0 else "down",
                        "texto": f"Você ouviu {fmt(abs(d))} a {'mais' if d > 0 else 'menos'} de música do que na semana passada ({'+' if d > 0 else '−'}{pct}%)."})

    gs = sorted(((g, s) for g, s in at["gen"].items() if g != SEM_GENERO), key=lambda x: -x[1])
    if len(gs) >= 2:
        A, B = gs[0][0], gs[1][0]
        gap = at["gen"][A] - at["gen"][B]
        texto = f"Esta semana você ouviu {fmt(gap)} a mais de {A} do que de {B}"
        sinal = "igual"
        if tem_ant and (A in an["gen"] or B in an["gen"]):
            gap_a = an["gen"].get(A, 0) - an["gen"].get(B, 0)
            if abs(gap_a) < 60:
                texto += ", e na semana passada os dois estavam empatados."
            elif gap_a > 0:
                texto += f", em comparação com {fmt(gap_a)} a mais de {A} na semana passada."
            else:
                texto += f", enquanto na semana passada você ouviu {fmt(-gap_a)} a mais de {B}."
            sinal = "up" if gap > gap_a else "down"
        else:
            texto += "."
        out.append({"tipo": "genero", "sinal": sinal, "texto": texto})

    if tem_ant:
        difs = [(g, at["gen"].get(g, 0) - an["gen"].get(g, 0)) for g in set(at["gen"]) | set(an["gen"]) if g != SEM_GENERO]
        if difs:
            subiu = max(difs, key=lambda x: x[1])
            caiu = min(difs, key=lambda x: x[1])
            if subiu[1] >= 600:
                out.append({"tipo": "cresceu", "sinal": "up", "texto": f"{subiu[0]} foi o que mais cresceu: {fmt(subiu[1])} a mais que na semana passada."})
            if caiu[1] <= -600 and caiu[0] != subiu[0]:
                out.append({"tipo": "caiu", "sinal": "down", "texto": f"{caiu[0]} caiu {fmt(-caiu[1])} em relação à semana passada."})

    def parte(d, total):
        return {r: s / total * 100 for r, s in d.items() if r != SEM_REGIAO} if total else {}
    p_at, p_an = parte(at["reg"], at["total"]), parte(an["reg"], an["total"])
    if tem_ant and p_at:
        r, dif = max(((r, p_at.get(r, 0) - p_an.get(r, 0)) for r in set(p_at) | set(p_an)), key=lambda x: abs(x[1]))
        if abs(dif) >= 5:
            out.append({"tipo": "regiao", "sinal": "up" if dif > 0 else "down",
                        "texto": f"Música {r.lower()} {'subiu' if dif > 0 else 'caiu'} de {round(p_an.get(r, 0))}% para {round(p_at.get(r, 0))}% do seu tempo."})
    elif p_at:
        r = max(p_at, key=p_at.get)
        if p_at[r] >= 20:
            out.append({"tipo": "regiao", "sinal": "igual", "texto": f"Música {r.lower()} foi {round(p_at[r])}% do seu tempo esta semana."})

    anteriores = {l["a"] for l in b.q("SELECT DISTINCT f.artista AS a FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
                                      "WHERE e.inicio < ? AND f.artista <> ''", (ini_atual,))}
    novos = at["art"] - anteriores
    if novos and anteriores:
        out.append({"tipo": "novos", "sinal": "up", "texto": f"Você descobriu {_plural(len(novos), 'artista novo', 'artistas novos')} esta semana."})

    top = b.q(f"SELECT f.titulo AS t, SUM(e.segundos >= ?) AS p FROM execucoes e JOIN faixas f ON f.id=e.faixa_id "
              f"WHERE e.inicio >= ? AND e.inicio < ? AND {TIPO} IN {_tipos(b)} GROUP BY f.id HAVING p > 0 "
              f"ORDER BY p DESC LIMIT 1", (b.cfg_int("min_segundos", MIN_SEGUNDOS_PADRAO), ini_atual, fim_atual))
    if top:
        out.append({"tipo": "top", "sinal": "igual", "texto": f"A mais ouvida da semana foi “{top[0]['t']}”, {_plural(top[0]['p'], 'vez', 'vezes')}."})

    if not tem_ant:
        out.append({"tipo": "aviso", "sinal": "igual", "texto": "Ainda não há uma semana anterior para comparar. Volte na semana que vem."})
    return out[:6]


def sugestoes_locais(b):
    """Playlists sugeridas a partir dos seus hábitos. Cada uma: {id,nome,descricao,faixas,origem}."""
    minimo, agora = b.cfg_int("min_segundos", MIN_SEGUNDOS_PADRAO), time.time()
    rows = b.q(f"SELECT f.id, f.titulo, f.artista, f.genero, f.regiao, SUM(e.segundos >= ?) AS plays, "
               f"SUM(e.segundos) AS seg, MAX(e.inicio) AS ultima, MIN(e.inicio) AS primeira "
               f"FROM faixas f JOIN execucoes e ON e.faixa_id=f.id WHERE {TIPO}='musica' GROUP BY f.id", (minimo,))
    rows = [r for r in rows if r["plays"] > 0]
    existentes = {p["nome"].lower() for p in b.q("SELECT nome FROM playlists")}
    sug = []

    def add(id_, nome, desc, lista, minimo_itens=4, limite=25):
        if len(lista) >= minimo_itens and nome.lower() not in existentes:
            lista = sorted(lista, key=lambda r: (-r["plays"], -r["seg"]))[:limite]
            sug.append({"id": id_, "nome": nome, "descricao": desc, "faixas": [r["id"] for r in lista], "origem": "regras"})

    por_g, por_r = {}, {}
    for r in rows:
        if r["genero"]:
            por_g.setdefault(r["genero"], []).append(r)
        if r["regiao"] and r["regiao"] not in ("Ocidental", "Outra"):
            por_r.setdefault(r["regiao"], []).append(r)
    for g, l in sorted(por_g.items(), key=lambda x: -len(x[1])):
        add(f"gen:{g}", f"Seu {g}", f"As {len(l)} músicas de {g} que você mais ouve.", l)
    for rg, l in por_r.items():
        add(f"reg:{rg}", f"Música {rg.lower()}", f"Suas músicas de origem {rg.lower()}.", l)

    mes = {r["id"] for r in b.q("SELECT DISTINCT e.faixa_id AS id FROM execucoes e WHERE e.inicio >= ?", (agora - 30 * 86400,))}
    add("mes", "Mais ouvidas do mês", "O que mais tocou nos últimos 30 dias.", [r for r in rows if r["id"] in mes], 5)
    add("redescubra", "Redescubra", "Músicas que você amava e não ouve há mais de um mês.",
        [r for r in rows if r["plays"] >= 3 and r["ultima"] < agora - 30 * 86400], 4)
    add("novas", "Descobertas recentes", "Músicas novas que já viraram favoritas.",
        [r for r in rows if r["primeira"] >= agora - 14 * 86400 and r["plays"] >= 2], 4)
    foco = [r for r in rows if r["genero"] in ("Lo-fi", "Clássica", "Trilhas") or "instrumental" in r["titulo"].lower()]
    add("foco", "Para focar", "Instrumentais e sons calmos para concentração.", foco, 4)
    noite = {r["id"] for r in b.q("SELECT e.faixa_id AS id FROM execucoes e WHERE CAST(strftime('%H', e.inicio,'unixepoch','localtime') AS INTEGER) >= 22 "
                                  "OR CAST(strftime('%H', e.inicio,'unixepoch','localtime') AS INTEGER) < 5 GROUP BY e.faixa_id HAVING COUNT(*) >= 2")}
    add("noite", "Madrugada", "O que toca quando o resto do mundo dorme.", [r for r in rows if r["id"] in noite], 5)
    return sug
