"""Transforma as leituras do Windows em execuções (tempo ouvido por faixa)."""
import json
import threading
import time

from .categorias import categorizar_regras
from .classify import classificar
from .db import salvar_capa
from .util import chave_faixa, pode_ser_youtube

class Rastreador:
    """Transforma as leituras do Windows em execuções (quanto tempo cada faixa foi ouvida)."""

    def __init__(self, banco, pasta_capas: str, relogio=time.monotonic, epoca=time.time, ao_nova_faixa=None):
        self.banco, self.pasta_capas = banco, pasta_capas
        self.ao_nova_faixa = ao_nova_faixa
        self.relogio, self.epoca = relogio, epoca
        self.atual = None
        self._snap = {"ativo": False}
        self._trava = threading.Lock()

    def snapshot(self):
        with self._trava:
            return dict(self._snap)

    def esquecer(self, faixa_id):
        """Chamado quando uma faixa é apagada: descarta a leitura em andamento dela."""
        if self.atual and self.atual["faixa_id"] == faixa_id:
            self.atual = None

    def invalidar(self):
        """Chamado quando o usuário muda o tipo da faixa: recarrega na próxima leitura."""
        if self.atual:
            self.atual["recarregar"] = True

    # ---- faixa ----
    def _obter_faixa(self, r):
        b = self.banco
        chave = chave_faixa(r["titulo"], r["artista"])
        f = b.um("SELECT id, tipo_auto, tipo_manual, capa, duracao FROM faixas WHERE chave=?", (chave,))
        if f is None:
            cls = classificar(r["titulo"], r["artista"], r.get("album", ""), r.get("app", ""), r["dur"])
            regra = b.um("SELECT tipo FROM canal_regras WHERE canal=?", ((r["artista"] or "").lower(),))
            fid = b.x(
                "INSERT INTO faixas(chave,titulo,artista,album,app,duracao,tipo_auto,pontos,motivos,"
                "tipo_manual,primeira_vez) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (chave, r["titulo"], r["artista"], r.get("album", ""), r.get("app", ""), r["dur"],
                 cls["tipo"], cls["pontos"], json.dumps(cls["motivos"], ensure_ascii=False),
                 regra["tipo"] if regra else None, self.epoca()))
            f = {"id": fid, "tipo_auto": cls["tipo"], "tipo_manual": regra["tipo"] if regra else None,
                 "capa": None, "duracao": r["dur"]}
            gen, reg = categorizar_regras(r["titulo"], r["artista"], r.get("album", ""))
            if gen or reg:
                b.x("UPDATE faixas SET genero=?, regiao=?, cat_fonte='regras' WHERE id=?", (gen, reg, fid))
            if self.ao_nova_faixa:
                try:
                    self.ao_nova_faixa(fid)
                except Exception:
                    pass
        return f

    def _iniciar(self, r):
        f = self._obter_faixa(r)
        self.atual = {
            "chave": (r["titulo"], r["artista"]), "faixa_id": f["id"],
            "tipo": f["tipo_manual"] or f["tipo_auto"], "capa": f["capa"],
            "dur_ok": bool(f["duracao"]) or r["dur"] > 0,   # sem duração ainda: reclassifica quando chegar
            "exec_id": None, "inicio": self.epoca(), "ouvido": 0.0,
            "t": self.relogio(), "tocando": False, "pos": r["pos"], "dur": r["dur"],
            "ult_tocando": self.relogio(), "salvo_em": self.relogio(), "recarregar": False,
        }
        return self.atual

    def _recarregar_faixa(self, a):
        f = self.banco.um("SELECT tipo_auto, tipo_manual, capa FROM faixas WHERE id=?", (a["faixa_id"],))
        if f:
            a["tipo"] = f["tipo_manual"] or f["tipo_auto"]
            a["capa"] = f["capa"]
        a["recarregar"] = False

    def _persistir(self, final=False):
        a = self.atual
        if not a:
            return
        if a["recarregar"] or final:
            self._recarregar_faixa(a)
        registrar = a["tipo"] != "video" or self.banco.cfg_bool("registrar_videos", True)
        a["salvo_em"] = self.relogio()
        if not registrar or a["ouvido"] < 5:
            return
        completa = 1 if a["dur"] > 0 and a["ouvido"] >= 0.9 * a["dur"] else 0
        if a["exec_id"] is None:
            a["exec_id"] = self.banco.x(
                "INSERT INTO execucoes(faixa_id, inicio, segundos, completa) VALUES(?,?,?,?)",
                (a["faixa_id"], a["inicio"], a["ouvido"], completa))
        else:
            self.banco.x("UPDATE execucoes SET segundos=?, completa=? WHERE id=?",
                         (a["ouvido"], completa, a["exec_id"]))

    def finalizar(self):
        self._persistir(final=True)
        self.atual = None
        with self._trava:
            self._snap = {"ativo": False}

    # ---- laço principal ----
    def atualizar(self, r):
        agora = self.relogio()
        if r is None:
            self.finalizar()
            return

        a = self.atual
        if a and a["chave"] != (r["titulo"], r["artista"]):
            self.finalizar()
            a = None

        if a is None:
            a = self._iniciar(r)
        else:
            dt = agora - a["t"]
            if a["tocando"] and 0 < dt <= 6:        # dt grande = PC dormiu: não conta
                a["ouvido"] += dt
            # voltou ao começo depois de chegar ao fim: é uma nova reprodução (repetição)
            if r["dur"] > 0 and a["pos"] - r["pos"] > 10 and a["pos"] >= r["dur"] - 15:
                self.finalizar()
                a = self._iniciar(r)
            # ficou pausado por muito tempo e voltou: também é uma nova reprodução
            elif r["tocando"] and not a["tocando"] and agora - a["ult_tocando"] > PAUSA_MAXIMA:
                self.finalizar()
                a = self._iniciar(r)

        a["t"] = agora
        a["tocando"] = r["tocando"]
        a["pos"], a["dur"] = r["pos"], r["dur"]
        if r["tocando"]:
            a["ult_tocando"] = agora

        # a duração costuma chegar depois do título: reclassifica com ela
        if r["dur"] > 0 and not a["dur_ok"]:
            a["dur_ok"] = True
            cls = classificar(r["titulo"], r["artista"], r.get("album", ""), r.get("app", ""), r["dur"])
            self.banco.x("UPDATE faixas SET duracao=?, tipo_auto=?, pontos=?, motivos=? WHERE id=?",
                         (r["dur"], cls["tipo"], cls["pontos"],
                          json.dumps(cls["motivos"], ensure_ascii=False), a["faixa_id"]))
            a["recarregar"] = True

        if r.get("capa") and not a["capa"]:
            nome = salvar_capa(self.pasta_capas, a["faixa_id"], r["capa"])
            if nome:
                self.banco.x("UPDATE faixas SET capa=? WHERE id=?", (nome, a["faixa_id"]))
                a["capa"] = nome

        if a["recarregar"] or agora - a["salvo_em"] >= 10:
            self._persistir()

        with self._trava:
            self._snap = {
                "ativo": True, "titulo": r["titulo"], "artista": r["artista"],
                "tocando": r["tocando"], "pos": r["pos"], "dur": r["dur"], "ts": self.epoca(),
                "faixa_id": a["faixa_id"], "tipo": a["tipo"], "capa": a["capa"],
                "app": r.get("app", ""), "pode_yt": pode_ser_youtube(r.get("app", "")),
            }


