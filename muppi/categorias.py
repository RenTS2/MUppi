"""Categorias de música: gênero e origem (Ocidental, Asiática...). Regras locais + mapeamento do Deezer."""
import re

GENEROS = ["Pop", "Rock", "Metal", "Hip-Hop", "Eletrônica", "R&B/Soul", "Country/Folk", "Jazz/Blues",
           "Clássica", "Reggae", "Lo-fi", "Trilhas", "Sertanejo", "Funk/Pagode", "MPB/Samba", "Infantil", "Outros"]
REGIOES = ["Ocidental", "Asiática", "Brasileira", "Latina", "Africana", "Outra"]

# prioridade da fonte: uma fonte mais forte nunca é sobrescrita por uma mais fraca
RANK = {"": 0, None: 0, "regras": 1, "deezer": 2, "ia": 3, "manual": 4}

_L = r"(?<!\w)(?:{})(?!\w)"
_re = lambda p: re.compile(_L.format(p), re.IGNORECASE)

# (regex, gênero, região forçada) — a primeira que casar vence
REGRAS = [
    (_re(r"lo-?fi|chillhop|lofi"), "Lo-fi", None),
    (_re(r"sertanejo|mod[aã]o|arrocha"), "Sertanejo", "Brasileira"),
    (_re(r"funk carioca|baile funk|pagode|forr[oó]|piseiro|ax[eé]"), "Funk/Pagode", "Brasileira"),
    (_re(r"samba|mpb|bossa nova"), "MPB/Samba", "Brasileira"),
    (_re(r"ost|soundtrack|original score|opening|ending|theme song|anime|vocaloid"), "Trilhas", None),
    (_re(r"metal|metalcore|deathcore|thrash"), "Metal", None),
    (_re(r"rock|punk|grunge|hardcore|alternative|alternativo"), "Rock", None),
    (_re(r"rap|hip.?hop|trap|drill|boom bap"), "Hip-Hop", None),
    (_re(r"edm|house|techno|trance|dubstep|drum ?and ?bass|dnb|phonk|nightcore|electro|synthwave|remix"), "Eletrônica", None),
    (_re(r"r&b|rnb|soul|neo soul"), "R&B/Soul", None),
    (_re(r"jazz|blues"), "Jazz/Blues", None),
    (_re(r"classical|piano solo|orchestra|symphony|sonata|concerto"), "Clássica", None),
    (_re(r"reggae|ska|dancehall"), "Reggae", None),
    (_re(r"country|folk|bluegrass"), "Country/Folk", None),
    (_re(r"reggaeton|bachata|salsa|cumbia"), "Pop", "Latina"),
    (_re(r"kids|infantil|nursery"), "Infantil", None),
    (_re(r"k-?pop|j-?pop|c-?pop|mandopop|cantopop|city pop"), "Pop", "Asiática"),
    (_re(r"pop"), "Pop", None),
]
_ASIA = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3040-\u30ff\u4e00-\u9fff\u0e00-\u0e7f\u0900-\u097f]")
_PT = re.compile(r"(?<!\w)(você|voce|amor|coração|coracao|saudade|pra|meu|minha|nós|não|vai|tá)(?!\w)", re.I)


def categorizar_regras(titulo, artista, album=""):
    """Palpite barato e offline. Retorna (genero|None, regiao|None)."""
    txt = f"{titulo} {artista} {album}"
    genero, regiao = None, None
    for rx, g, r in REGRAS:
        if rx.search(txt):
            genero, regiao = g, r
            break
    if regiao is None:
        if _ASIA.search(txt):
            regiao = "Asiática"
        elif re.search(r"[ãõç]", txt, re.I) and _PT.search(txt):
            regiao = "Brasileira"
        elif re.search(r"[ñ¿¡]", txt):
            regiao = "Latina"
        elif genero:
            regiao = "Ocidental"
    return genero, regiao


# ---- Deezer: ids de gênero -> (gênero, região) ----
_DEEZER_ID = {
    132: ("Pop", None), 116: ("Hip-Hop", None), 152: ("Rock", None), 113: ("Eletrônica", None),
    165: ("R&B/Soul", None), 85: ("Rock", None), 106: ("Eletrônica", None), 466: ("Country/Folk", None),
    144: ("Reggae", None), 129: ("Jazz/Blues", None), 84: ("Country/Folk", None), 98: ("Clássica", None),
    464: ("Metal", None), 169: ("R&B/Soul", None), 153: ("Jazz/Blues", None), 95: ("Infantil", None),
    173: ("Trilhas", None), 2: (None, "Africana"), 16: ("Pop", "Asiática"), 81: (None, "Asiática"),
    75: (None, "Brasileira"), 197: (None, "Latina"),
}
_DEEZER_NOME = [("brazil", (None, "Brasileira")), ("asian", ("Pop", "Asiática")), ("latin", (None, "Latina")),
                ("metal", ("Metal", None)), ("rock", ("Rock", None)), ("alternative", ("Rock", None)),
                ("rap", ("Hip-Hop", None)), ("hip", ("Hip-Hop", None)), ("dance", ("Eletrônica", None)),
                ("electro", ("Eletrônica", None)), ("r&b", ("R&B/Soul", None)), ("soul", ("R&B/Soul", None)),
                ("jazz", ("Jazz/Blues", None)), ("blues", ("Jazz/Blues", None)), ("classic", ("Clássica", None)),
                ("reggae", ("Reggae", None)), ("country", ("Country/Folk", None)), ("folk", ("Country/Folk", None)),
                ("film", ("Trilhas", None)), ("soundtrack", ("Trilhas", None)), ("kids", ("Infantil", None)),
                ("pop", ("Pop", None))]


def mapear_deezer(generos):
    """generos = lista de {'id':..., 'name':...} do álbum. Retorna (gênero, região) ou None."""
    genero, regiao = None, None
    for g in generos:
        par = _DEEZER_ID.get(g.get("id"))
        if par is None:
            nome = (g.get("name") or "").lower()
            par = next((v for k, v in _DEEZER_NOME if k in nome), None)
        if par:
            genero = genero or par[0]
            regiao = regiao or par[1]
    return (genero, regiao) if (genero or regiao) else None


def aplicar_categoria(b, fid, genero, regiao, fonte):
    """Grava a categoria respeitando a prioridade das fontes. Retorna True se gravou."""
    f = b.um("SELECT genero, regiao, cat_fonte FROM faixas WHERE id=?", (fid,))
    if not f or RANK.get(fonte, 0) < RANK.get(f["cat_fonte"] or "", 0):
        return False
    b.x("UPDATE faixas SET genero=?, regiao=?, cat_fonte=? WHERE id=?",
        (genero or f["genero"], regiao or f["regiao"], fonte, fid))
    return True
