"""Classificador música x vídeo (regras)."""
import re

from .util import APPS_MUSICA

_LOOK = r"(?<!\w)(?:{})(?!\w)"

TITULO_MUSICA = re.compile(_LOOK.format(
    r"official (?:music )?video|official audio|official visualizer|visualizer|lyrics?|lyric video|"
    r"letra|[aá]udio oficial|clipe oficial|videoclipe|music video|feat\.?|ft\.?|remix|nightcore|"
    r"slowed|sped up|reverb|acoustic|ac[uú]stico|instrumental|cover|full album|lo-?fi|ost|"
    r"soundtrack|karaok[eê]|mv"), re.IGNORECASE)

TITULO_VIDEO = re.compile(_LOOK.format(
    r"gameplays?|game play|walkthrough|let'?s play|lets play|vlog|tutorial|how to|como fazer|"
    r"review|unboxing|podcast|epis[oó]dio|episode|reaction|reagindo|rea[cç][aã]o|trailer|"
    r"highlights|melhores momentos|speedrun|tier list|livestream|live stream|stream|cortes?|"
    r"not[ií]cias|news|aula|curso|an[aá]lise|resumo|explica[cç][aã]o|document[aá]rio|"
    r"temporada|season|cap[ií]tulo|#shorts|shorts|boss fight|detonado|zerando"), re.IGNORECASE)

CANAL_MUSICA = re.compile(r"records|recordings|music|m[uú]sica|label|sounds?\b|audio")
CANAL_VIDEO = re.compile(_LOOK.format(
    r"games?|gaming|gameplays?|plays|podcast|news|not[ií]cias|tv|esportes?|cortes|vlogs?"))
PADRAO_ARTISTA_MUSICA = re.compile(r"^[^-–—]{2,60}\s[-–—]\s[^-–—]{2,80}")


def classificar(titulo, canal, album, app, dur):
    """Estima se é música. Retorna {'tipo': musica|video|incerto, 'pontos': int, 'motivos': [str]}."""
    t, c, a = (titulo or "").lower(), (canal or "").lower(), (app or "").lower()
    itens = []

    if any(n in a for n in APPS_MUSICA):
        itens.append((4, "tocando em um player de música"))
    if album:
        itens.append((2, "tem álbum informado"))
    if c.endswith("- topic"):
        itens.append((5, 'canal "Topic" (música oficial do YouTube)'))
    if "vevo" in c:
        itens.append((3, "canal VEVO"))
    elif CANAL_MUSICA.search(c):
        itens.append((1, "o nome do canal sugere música"))

    n = len(list(TITULO_MUSICA.finditer(t)))
    if n:
        itens.append((2, "o título tem termo de música (lyrics, remix, official video...)"))
        if n > 1:
            itens.append((1, "mais de um termo de música no título"))
    if PADRAO_ARTISTA_MUSICA.match(titulo or ""):
        itens.append((1, 'título no formato "Artista - Música"'))

    if TITULO_VIDEO.search(t):
        itens.append((-3, "o título tem termo de vídeo comum (gameplay, vlog, podcast...)"))
    if CANAL_VIDEO.search(c):
        itens.append((-2, "o nome do canal sugere jogos, notícias ou podcast"))

    if dur and dur > 0:
        if 90 <= dur <= 540:
            itens.append((1, "duração típica de música"))
        elif dur > 1500 and not re.search(r"mix|playlist|hour|hora|album|lo-?fi|non-?stop", t):
            itens.append((-2, "vídeo muito longo"))
        elif dur < 45:
            itens.append((-1, "vídeo muito curto"))

    pontos = sum(p for p, _ in itens)
    tipo = "musica" if pontos >= 2 else ("video" if pontos <= -1 else "incerto")
    return {"tipo": tipo, "pontos": pontos,
            "motivos": [f"{p:+d} {m}" for p, m in itens] or ["nenhum sinal claro"]}


