"""Atalhos globais do Windows, configuráveis e recarregáveis sem reiniciar."""
import ctypes
import re
import threading
from ctypes import wintypes

MODS = {"ctrl": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}
TECLAS = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "left": 0x25, "up": 0x26, "right": 0x27,
          "down": 0x28, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D, "delete": 0x2E}
ROTULOS = {
    "alternar": "Esconder / mostrar o overlay", "mover": "Mover / fixar o overlay (arrastar com o mouse)",
    "posicao": "Trocar o overlay de canto", "letra": "Ligar / desligar a letra",
    "traducao": "Ligar / desligar a tradução", "adiantar": "Adiantar a letra 0,5 s",
    "atrasar": "Atrasar a letra 0,5 s", "pausar": "Pausar / continuar", "proxima": "Próxima faixa",
    "anterior": "Faixa anterior", "janela": "Abrir a janela do MUppi", "sair": "Encerrar o MUppi",
}
WM_HOTKEY, WM_APP, MOD_NOREPEAT = 0x0312, 0x8000, 0x4000


def interpretar(combo):
    """'Ctrl+Alt+M' -> (modificadores, código_da_tecla) ou None se for inválido (exige ao menos 1 modificador)."""
    mods, vk = 0, None
    for p in [x.strip().lower() for x in (combo or "").split("+") if x.strip()]:
        if p in MODS:
            mods |= MODS[p]
        elif p in TECLAS and vk is None:
            vk = TECLAS[p]
        elif re.fullmatch(r"f([1-9]|1[0-2])", p) and vk is None:
            vk = 0x70 + int(p[1:]) - 1
        elif len(p) == 1 and p.isalnum() and vk is None:
            vk = ord(p.upper())
        else:
            return None
    return (mods, vk) if (vk is not None and mods) else None


def normalizar(combo):
    par = interpretar(combo)
    if not par:
        return None
    mods, vk = par
    nomes = [n.capitalize() for n, bit in (("ctrl", 2), ("alt", 1), ("shift", 4), ("win", 8)) if mods & bit]
    tecla = next((k.capitalize() for k, v in TECLAS.items() if v == vk), None)
    if tecla is None:
        tecla = f"F{vk - 0x70 + 1}" if 0x70 <= vk <= 0x7B else chr(vk)
    return "+".join(nomes + [tecla])


class Atalhos:
    def __init__(self, ajustes, fila_cmd):
        self.aj, self.fila = ajustes, fila_cmd
        self.tid, self.ok, self._ids = None, {}, {}
        self._pronto = threading.Event()

    def iniciar(self):
        threading.Thread(target=self._loop, daemon=True).start()
        self._pronto.wait(3)

    def recarregar(self):
        if self.tid:
            ctypes.windll.user32.PostThreadMessageW(self.tid, WM_APP, 0, 0)

    def _registrar(self):
        u = ctypes.windll.user32
        for i in list(self._ids):
            u.UnregisterHotKey(None, i)
        self._ids, self.ok = {}, {}
        for i, (acao, combo) in enumerate(self.aj.get("atalhos").items(), start=1):
            par = interpretar(combo)
            if not par:
                self.ok[acao] = None                      # desativado
                continue
            ok = bool(u.RegisterHotKey(None, i, par[0] | MOD_NOREPEAT, par[1]))
            self.ok[acao] = ok                            # False = outro programa já usa essa combinação
            if ok:
                self._ids[i] = acao

    def _loop(self):
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0x400, 0x400, 0)   # cria a fila de mensagens da thread
        self.tid = k.GetCurrentThreadId()
        self._registrar()
        self._pronto.set()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam in self._ids:
                self.fila.put(self._ids[msg.wParam])
            elif msg.message == WM_APP:
                self._registrar()

    def estado(self):
        from .db import ATALHOS_PADRAO
        atuais = self.aj.get("atalhos")
        return [{"acao": a, "rotulo": ROTULOS[a], "combo": atuais.get(a, ""), "padrao": ATALHOS_PADRAO[a],
                 "ok": self.ok.get(a)} for a in ROTULOS]
