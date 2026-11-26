"""Banco SQLite local, ajustes e backups."""
import json
import os
import sqlite3
import threading
import zipfile
from datetime import datetime
from io import BytesIO

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

DIAS_BACKUP_AUTO = 7

class Banco:
    def __init__(self, caminho: str):
        self.lock = threading.RLock()
        self.con = sqlite3.connect(caminho, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        with self.lock:
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA foreign_keys=ON")
            self.con.executescript("""
            CREATE TABLE IF NOT EXISTS faixas (
                id INTEGER PRIMARY KEY,
                chave TEXT UNIQUE NOT NULL,
                titulo TEXT NOT NULL, artista TEXT NOT NULL DEFAULT '',
                album TEXT DEFAULT '', app TEXT DEFAULT '',
                duracao REAL DEFAULT 0,
                tipo_auto TEXT NOT NULL DEFAULT 'incerto',
                pontos INTEGER DEFAULT 0,
                motivos TEXT DEFAULT '[]',
                tipo_manual TEXT,
                capa TEXT,
                video_id TEXT,
                primeira_vez REAL
            );
            CREATE TABLE IF NOT EXISTS execucoes (
                id INTEGER PRIMARY KEY,
                faixa_id INTEGER NOT NULL REFERENCES faixas(id) ON DELETE CASCADE,
                inicio REAL NOT NULL,
                segundos REAL NOT NULL DEFAULT 0,
                completa INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS ix_exec_inicio ON execucoes(inicio);
            CREATE INDEX IF NOT EXISTS ix_exec_faixa ON execucoes(faixa_id);
            CREATE TABLE IF NOT EXISTS playlists (
                id INTEGER PRIMARY KEY, nome TEXT NOT NULL, criada REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS playlist_faixas (
                playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                faixa_id INTEGER NOT NULL REFERENCES faixas(id) ON DELETE CASCADE,
                posicao INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (playlist_id, faixa_id)
            );
            CREATE TABLE IF NOT EXISTS canal_regras (canal TEXT PRIMARY KEY, tipo TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT);
            """)
            self.con.commit()
            self._migrar()

    def _migrar(self):
        cols = {r["name"] for r in self.con.execute("PRAGMA table_info(faixas)")}
        for nome, tipo in (("genero", "TEXT"), ("regiao", "TEXT"), ("cat_fonte", "TEXT DEFAULT ''"),
                           ("enriq_em", "REAL"), ("ia_em", "REAL")):
            if nome not in cols:
                self.con.execute(f"ALTER TABLE faixas ADD COLUMN {nome} {tipo}")
        self.con.commit()

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def um(self, sql, args=()):
        with self.lock:
            r = self.con.execute(sql, args).fetchone()
            return dict(r) if r else None

    def x(self, sql, args=()):
        with self.lock:
            cur = self.con.execute(sql, args)
            self.con.commit()
            return cur.lastrowid

    def lote(self, comandos):
        with self.lock:
            try:
                for sql, args in comandos:
                    self.con.execute(sql, args)
                self.con.commit()
            except Exception:
                self.con.rollback()
                raise

    def cfg(self, chave, padrao=None):
        r = self.um("SELECT valor FROM config WHERE chave=?", (chave,))
        return r["valor"] if r else padrao

    def cfg_bool(self, chave, padrao):
        v = self.cfg(chave)
        return padrao if v is None else v == "1"

    def cfg_int(self, chave, padrao):
        try:
            return int(self.cfg(chave, padrao))
        except (TypeError, ValueError):
            return padrao

    def cfg_set(self, chave, valor):
        self.x("INSERT INTO config(chave, valor) VALUES(?,?) "
               "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, str(valor)))


def salvar_capa(pasta_capas: str, faixa_id: int, dados: bytes):
    try:
        os.makedirs(pasta_capas, exist_ok=True)
        nome = f"{faixa_id}.jpg"
        destino = os.path.join(pasta_capas, nome)
        if Image is not None:
            img = Image.open(BytesIO(dados)).convert("RGB")
            img.thumbnail((240, 240))
            img.save(destino, "JPEG", quality=86)
        else:
            with open(destino, "wb") as f:
                f.write(dados)
        return nome
    except Exception:
        return None



def backup_auto(b: Banco, pasta: str):
    destino = os.path.join(pasta, "backups")
    os.makedirs(destino, exist_ok=True)
    hoje = os.path.join(destino, datetime.now().strftime("auto_%Y%m%d.db"))
    if not os.path.exists(hoje):
        with b.lock:
            dst = sqlite3.connect(hoje)
            b.con.backup(dst)
            dst.close()
    autos = sorted(f for f in os.listdir(destino) if f.startswith("auto_") and f.endswith(".db"))
    for velho in autos[:-DIAS_BACKUP_AUTO]:
        try:
            os.remove(os.path.join(destino, velho))
        except OSError:
            pass


def backup_zip(b: Banco, pasta: str):
    destino = os.path.join(pasta, "backups")
    os.makedirs(destino, exist_ok=True)
    tmp = os.path.join(destino, "_tmp.db")
    with b.lock:
        dst = sqlite3.connect(tmp)
        b.con.backup(dst)
        dst.close()
    arquivo = os.path.join(destino, datetime.now().strftime("backup_%Y%m%d_%H%M%S.zip"))
    with zipfile.ZipFile(arquivo, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, "biblioteca.db")
        capas = os.path.join(pasta, "capas")
        if os.path.isdir(capas):
            for nome in os.listdir(capas):
                z.write(os.path.join(capas, nome), "capas/" + nome)
    os.remove(tmp)
    return arquivo




# ============================== ajustes ==============================
ATALHOS_PADRAO = {
    "alternar": "Ctrl+Alt+M", "mover": "Ctrl+Alt+X", "posicao": "Ctrl+Alt+G",
    "letra": "Ctrl+Alt+L", "traducao": "Ctrl+Alt+T", "adiantar": "Ctrl+Alt+A", "atrasar": "Ctrl+Alt+D",
    "pausar": "Ctrl+Alt+P", "proxima": "Ctrl+Alt+N", "anterior": "Ctrl+Alt+B",
    "janela": "Ctrl+Alt+H", "sair": "Ctrl+Alt+Q",
}
PADROES = {
    "min_segundos": 30, "registrar_videos": True, "incerto_conta": False, "tema": "auto",
    "ia_online": True, "ia_claude": False, "claude_chave": "", "claude_modelo": "claude-haiku-5-5",
    "overlay_ativo": True, "overlay_modo": "sempre", "overlay_pos": {"preset": "topo-direita"},
    "overlay_opacidade": 90, "overlay_letra": True, "overlay_traducao": True,
    "overlay_esconder_pausado": True, "overlay_capa": True, "overlay_girar": True,
    "overlay_viz": True, "overlay_viz_modo": "real", "overlay_viz_cor": "capa", "overlay_letra_estimada": False,
    "ia_traducao": True,
    "atalhos": ATALHOS_PADRAO,
}


class Ajustes:
    """Configurações com tipo, guardadas na tabela config. `versao` muda a cada alteração."""

    def __init__(self, banco):
        self.b, self.versao, self._c = banco, 0, {}

    @staticmethod
    def _ler(valor, padrao):
        if isinstance(padrao, bool):
            return str(valor).lower() in ("1", "true")
        if isinstance(padrao, int):
            return int(valor)
        if isinstance(padrao, (dict, list)):
            return json.loads(valor)
        return str(valor)

    def get(self, chave):
        if chave in self._c:
            return self._c[chave]
        padrao = PADROES[chave]
        bruto = self.b.cfg(chave)
        try:
            v = padrao if bruto is None else self._ler(bruto, padrao)
        except Exception:
            v = padrao
        if isinstance(padrao, dict) and isinstance(v, dict):
            v = {**padrao, **v}
        self._c[chave] = v
        return v

    def set(self, chave, valor):
        if chave not in PADROES:
            raise KeyError(chave)
        bruto = ("1" if valor else "0") if isinstance(valor, bool) else (
            json.dumps(valor, ensure_ascii=False) if isinstance(valor, (dict, list)) else str(valor))
        self.b.cfg_set(chave, bruto)
        self._c[chave] = valor
        self.versao += 1

    def publicos(self):
        """Tudo, menos segredos."""
        d = {k: self.get(k) for k in PADROES if k != "claude_chave"}
        d["claude_chave_definida"] = bool(self.get("claude_chave"))
        return d
