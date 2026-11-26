"""Overlay 'tocando agora' do MUppi (Tkinter): capa redonda girando, visualizador, letra sincronizada e tradução."""
import bisect
import ctypes
import os
import queue
import time
import tkinter as tk

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from . import visualizer as viz

PRESETS = ["topo-direita", "topo-esquerda", "baixo-esquerda", "baixo-direita", "topo-centro", "baixo-centro"]
LARGURA, MARGEM, TAM_CAPA = 380, 24, 64
VEL_GIRO, PASSO_GIRO = 60.0, 2        # graus por segundo; graus entre um quadro e outro (180 quadros)
VIZ_ALTURA = 58
SEGUNDOS_VISIVEL = 6
FONTE = "Segoe UI"
COR_FUNDO, COR_CAPA_VAZIA = "#14141c", "#262634"
COR_TITULO, COR_ARTISTA, COR_PROX = "#ffffff", "#b4b4c8", "#76768c"
COR_TRAD, COR_DESTAQUE, COR_TRILHO = "#7fd6a0", "#ffb347", "#34344a"


def cortar(texto, limite):
    texto = texto or ""
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


def fmt_tempo(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def montar_base(caminho=None, tam=TAM_CAPA, ss=2):
    """Capa circular (com anel e furinho central, como um disco) em alta resolução, RGBA."""
    big, fundo = tam * ss, _hex(COR_FUNDO)
    base = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    mascara = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mascara).ellipse((0, 0, big - 1, big - 1), fill=255)
    if caminho:
        img = Image.open(caminho).convert("RGB").resize((big, big), Image.LANCZOS)
    else:
        img = Image.new("RGB", (big, big), _hex(COR_CAPA_VAZIA))
    base.paste(img, (0, 0), mascara)
    d, c, r = ImageDraw.Draw(base), big / 2, big * 0.085
    d.ellipse((0, 0, big - 1, big - 1), outline=(255, 255, 255, 60), width=ss)
    d.ellipse((c - r * 1.7, c - r * 1.7, c + r * 1.7, c + r * 1.7), fill=fundo + (150,))
    d.ellipse((c - r, c - r, c + r, c + r), fill=fundo + (255,))
    return base


def montar_brilho(big):
    """Reflexo de vinil, FIXO (não gira junto com a capa): é isso que dá a sensação de movimento."""
    g = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    caixa = (int(big * .04), int(big * .04), int(big * .96), int(big * .96))
    d.pieslice(caixa, 205, 255, fill=(255, 255, 255, 72))
    d.pieslice(caixa, 25, 70, fill=(255, 255, 255, 28))
    g = g.filter(ImageFilter.GaussianBlur(big * 0.035))
    m = Image.new("L", (big, big), 0)
    ImageDraw.Draw(m).ellipse((0, 0, big - 1, big - 1), fill=255)
    g.putalpha(ImageChops.multiply(g.getchannel("A"), m))
    return g


class CapaGiratoria:
    """Capa circular que gira de verdade: quadros de 2 graus gerados sob demanda (sem travada na troca de música)."""

    def __init__(self, caminho=None, tam=TAM_CAPA, ss=2, fabrica=None):
        self.tam, self.fabrica = tam, fabrica or ImageTk.PhotoImage
        self.base = montar_base(caminho, tam, ss)
        self.brilho = montar_brilho(self.base.size[0])
        self.n, self.cache = 360 // PASSO_GIRO, {}

    def quadro(self, idx):
        f = self.cache.get(idx)
        if f is None:
            rot = self.base.rotate(-idx * PASSO_GIRO, resample=Image.BICUBIC)
            rot = Image.alpha_composite(rot, self.brilho)
            f = self.cache[idx] = self.fabrica(rot.resize((self.tam, self.tam), Image.LANCZOS))
        return f


class Overlay:
    def __init__(self, root, ajustes, rastreador, letras, fila_cmd, fila_controle, pasta_capas, abrir_janela, encerrar, analisador=None):
        self.root, self.aj, self.ras, self.letras = root, ajustes, rastreador, letras
        self.fila_cmd, self.fila_controle, self.pasta_capas = fila_cmd, fila_controle, pasta_capas
        self.abrir_janela, self.encerrar = abrir_janela, encerrar
        self.fila_letras = queue.Queue()
        self.analisador, self.sim = analisador, viz.Simulador()

        # estado
        self.snap, self.musica, self.faixa_capa = {"ativo": False}, None, None
        self.linhas, self.tempos, self.traducao = [], [], None
        self.tipo_letra, self.fonte_letra, self.idx_letra = "sync", "", -2
        self.atraso, self.t_troca, self.letra_pedida, self.traducao_pedida = 0.0, 0.0, False, False
        self.alt_orig = self.alt_trad = 1
        self._estado_quadro = None
        self.capa_g, self.frame_i, self.ang, self.t_anim, self.cor_capa = None, -1, 0.0, 0.0, None
        self.viz_r, self.viz_foto, self.viz_na_tela, self._viz_zerado, self._id_anim = None, None, False, True, None
        self.est_on, self.viz_on, self.viz_modo, self.viz_cor = False, False, 'real', 'capa'
        self.visivel = self.oculto_manual = self.modo_mover = False
        self.timer_esconder = self.timer_aviso = self._id_tick = None
        self._ult_px, self._ult_tempo, self._dx, self._dy, self._ver = -1, "", 0, 0, -1
        self.pos = {"preset": "topo-direita"}

        root.title("MUppi overlay")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.0)
        root.configure(bg=COR_FUNDO)
        self._montar_widgets()

        root.update_idletasks()
        self.altura = root.winfo_reqheight()
        self.hwnd = self._obter_hwnd()
        self._definir_click_through(True)
        self._arredondar()
        self._aplicar_config()
        root.bind_all("<ButtonPress-1>", self._ini_arraste)
        root.bind_all("<B1-Motion>", self._arrastar)
        root.after(250, self._atualizar)
        self._agendar_tick(300)
        root.after(3000, self._manter_no_topo)

    # ------------------------------ widgets ------------------------------
    def _montar_widgets(self):
        r = self.root
        tk.Frame(r, bg=COR_DESTAQUE, width=5).pack(side="left", fill="y")
        corpo = tk.Frame(r, bg=COR_FUNDO)
        corpo.pack(side="left", fill="both", expand=True, padx=10, pady=9)
        linha = tk.Frame(corpo, bg=COR_FUNDO)
        linha.pack(fill="x")

        self.moldura = tk.Frame(linha, bg=COR_FUNDO, width=TAM_CAPA, height=TAM_CAPA)
        self.moldura.pack(side="left", padx=(0, 10))
        self.moldura.pack_propagate(False)
        self.lbl_capa = tk.Label(self.moldura, bg=COR_FUNDO, bd=0)
        self.lbl_capa.pack(fill="both", expand=True)

        textos = tk.Frame(linha, bg=COR_FUNDO)
        textos.pack(side="left", fill="both", expand=True)
        topo = tk.Frame(textos, bg=COR_FUNDO)
        topo.pack(fill="x")
        self.lbl_topo = tk.Label(topo, text="♪ TOCANDO AGORA", bg=COR_FUNDO, fg=COR_DESTAQUE,
                                 font=(FONTE, 8, "bold"), anchor="w")
        self.lbl_topo.pack(side="left")
        self.lbl_tempo = tk.Label(topo, text="", bg=COR_FUNDO, fg=COR_ARTISTA, font=(FONTE, 8), anchor="e")
        self.lbl_tempo.pack(side="right")
        self.lbl_titulo = tk.Label(textos, bg=COR_FUNDO, fg=COR_TITULO, font=(FONTE, 12, "bold"), anchor="w")
        self.lbl_titulo.pack(fill="x")
        self.lbl_artista = tk.Label(textos, bg=COR_FUNDO, fg=COR_ARTISTA, font=(FONTE, 10), anchor="w")
        self.lbl_artista.pack(fill="x")

        self.corpo = corpo
        self.larg_barra = LARGURA - 5 - 20
        self.canvas = tk.Canvas(corpo, width=self.larg_barra, height=4, bg=COR_TRILHO, highlightthickness=0)
        self.canvas.pack(pady=(8, 0))
        self.preench = self.canvas.create_rectangle(0, 0, 0, 4, fill=COR_DESTAQUE, width=0)

        self.lbl_viz = tk.Label(corpo, bg=COR_FUNDO, bd=0)
        self.quadro_letra = tk.Frame(corpo, bg=COR_FUNDO)
        w = self.larg_barra
        self.lbl_orig = tk.Label(self.quadro_letra, bg=COR_FUNDO, fg=COR_TITULO, font=(FONTE, 11, "bold"),
                                 anchor="nw", justify="left", wraplength=w, height=1)
        self.lbl_trad = tk.Label(self.quadro_letra, bg=COR_FUNDO, fg=COR_TRAD, font=(FONTE, 10),
                                 anchor="nw", justify="left", wraplength=w, height=1)
        self.lbl_prox = tk.Label(self.quadro_letra, bg=COR_FUNDO, fg=COR_PROX, font=(FONTE, 9),
                                 anchor="w", justify="left", height=1)

    # ------------------------------ janela ------------------------------
    def _obter_hwnd(self):
        try:
            u = ctypes.windll.user32
            return u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        except Exception:
            return None

    def _definir_click_through(self, ativo):
        if not self.hwnd:
            return
        try:
            u = ctypes.windll.user32
            estilo = u.GetWindowLongW(self.hwnd, -20) | 0x00080000 | 0x00000080 | 0x08000000
            estilo = (estilo | 0x20) if ativo else (estilo & ~0x20)
            u.SetWindowLongW(self.hwnd, -20, estilo)
        except Exception:
            pass

    def _arredondar(self):
        """Cantos arredondados nativos (Windows 11). Em versões antigas simplesmente não faz nada."""
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
        except Exception:
            pass

    def _xy(self):
        w, h = LARGURA, self.altura
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if "x" in self.pos and "y" in self.pos:
            return max(0, min(int(self.pos["x"]), sw - w)), max(0, min(int(self.pos["y"]), sh - h - 8))
        nome = self.pos.get("preset", "topo-direita")
        x = MARGEM if "esquerda" in nome else (sw - w) // 2 if "centro" in nome else sw - w - MARGEM
        return x, (MARGEM if "topo" in nome else sh - h - MARGEM - 40)

    def _posicionar(self):
        x, y = self._xy()
        self.root.geometry(f"{LARGURA}x{self.altura}+{x}+{y}")

    def _reposicionar(self):
        self.root.update_idletasks()
        self.altura = self.root.winfo_reqheight()
        self._posicionar()

    def _manter_no_topo(self):
        if self.visivel:
            self.root.attributes("-topmost", True)
            self.root.lift()
        self.root.after(3000, self._manter_no_topo)

    def _ini_arraste(self, e):
        if self.modo_mover:
            self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _arrastar(self, e):
        if self.modo_mover:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            x = max(0, min(e.x_root - self._dx, sw - LARGURA))
            y = max(0, min(e.y_root - self._dy, sh - self.altura))
            self.pos = {"x": x, "y": y}
            self.root.geometry(f"+{x}+{y}")

    # ------------------------------ configurações ------------------------------
    def _aplicar_config(self):
        a = self.aj
        self._ver = a.versao
        self.ativo = a.get("overlay_ativo")
        self.modo = a.get("overlay_modo")
        self.opac = a.get("overlay_opacidade") / 100
        self.letra_on, self.trad_on = a.get("overlay_letra"), a.get("overlay_traducao")
        self.esconder_pausado, self.girar = a.get("overlay_esconder_pausado"), a.get("overlay_girar")
        est_antes = self.est_on
        self.est_on = a.get("overlay_letra_estimada")
        self.viz_on = bool(a.get("overlay_viz")) and viz.np is not None
        self.viz_modo, self.viz_cor = a.get("overlay_viz_modo"), a.get("overlay_viz_cor")
        self._aplicar_viz_layout()
        if est_antes != self.est_on and self.musica is not None:   # mudou a regra das letras estimadas: recarrega
            self.letra_pedida = self.traducao_pedida = False
            self._definir_letra(None)
        if not self.modo_mover:
            self.pos = a.get("overlay_pos")
            self._posicionar()
        if self.visivel:
            self.root.attributes("-alpha", self.opac)
        if a.get("overlay_capa"):
            self.moldura.pack(side="left", padx=(0, 10), before=self.moldura.master.winfo_children()[-1])
        else:
            self.moldura.pack_forget()
        self.idx_letra, self._estado_quadro = -2, None
        self._atualizar_quadro()
        self._avaliar_visibilidade()
        self._pedir_letra_se_preciso()
        self._garantir_traducao()

    def _aplicar_viz_layout(self):
        if self.viz_on and not self.viz_na_tela:
            if self.viz_r is None:
                self.viz_r = viz.Renderizador(self.larg_barra, VIZ_ALTURA)
                self.viz_foto = ImageTk.PhotoImage(self.viz_r.quadro([0.0] * viz.BARRAS))
                self.lbl_viz.config(image=self.viz_foto)
            self.lbl_viz.pack(after=self.canvas, pady=(6, 0))
            self.viz_na_tela = True
            self._reposicionar()
        elif not self.viz_on and self.viz_na_tela:
            self.lbl_viz.pack_forget()
            self.viz_na_tela = False
            self._reposicionar()
        if self.viz_r is not None:
            self.viz_r.set_cor(viz.CORES.get(self.viz_cor) or self.cor_capa or viz.CORES["ambar"])

    def _salvar(self, chave, valor):
        self.aj.set(chave, valor)

    # ------------------------------ visibilidade ------------------------------
    def _avaliar_visibilidade(self):
        s = self.snap
        quer = (self.ativo and s.get("ativo") and s.get("tipo") != "video"
                and (s.get("tocando") or not self.esconder_pausado)
                and (self.modo == "sempre" or self.timer_esconder is not None)
                and not self.oculto_manual)
        alvo = bool(quer) or self.modo_mover
        if alvo != self.visivel:
            self.visivel = alvo
            self.root.attributes("-alpha", self.opac if alvo else 0.0)
            if alvo:
                self._agendar_tick(20)
        if self.analisador is not None and not (self.visivel and self.snap.get("tocando") and self.viz_on and self.viz_modo == "real"):
            self.analisador.desligar()                       # sem ninguém olhando, nem captura o áudio
        self._garantir_anim()

    def _esconder_depois(self):
        self.timer_esconder = None
        self._avaliar_visibilidade()

    # ------------------------------ capa girando ------------------------------
    def _carregar_capa(self, nome_arquivo):
        caminho = os.path.join(self.pasta_capas, nome_arquivo) if nome_arquivo else None
        if caminho and not os.path.isfile(caminho):
            caminho = None
        try:
            self.capa_g = CapaGiratoria(caminho)
            self.cor_capa = viz.cor_dominante(caminho) if caminho else None
        except Exception:
            self.capa_g, self.cor_capa = None, None
        self.frame_i = -1
        if self.capa_g:
            self.lbl_capa.config(image=self.capa_g.quadro(0))
        if self.viz_r is not None:
            self.viz_r.set_cor(viz.CORES.get(self.viz_cor) or self.cor_capa or viz.CORES["ambar"])
        self._garantir_anim()

    # ------------------------------ animação (capa + visualizador num só relógio) ------------------------------
    def _niveis_viz(self, tocando):
        if self.viz_modo == "real" and self.analisador is not None:
            self.analisador.ligar()
            if not self.analisador.estado.get("erro"):
                return self.analisador.ler()
        return self.sim.ler(tocando)             # sem captura de áudio: animação simulada

    def _garantir_anim(self):
        if self._id_anim is None and self.visivel and (self.snap.get("tocando") or (self.viz_on and not self._viz_zerado)):
            self.t_anim = time.monotonic()
            self._id_anim = self.root.after(15, self._anim)

    def _anim(self):
        self._id_anim = None
        if not self.visivel:
            return
        tocando = bool(self.snap.get("tocando"))
        agora = time.monotonic()
        dt, self.t_anim = min(0.25, agora - self.t_anim), agora
        gira = self.capa_g is not None and tocando and self.girar
        if gira:                                              # ângulo pelo relógio: fluido mesmo se um quadro atrasar
            self.ang = (self.ang + VEL_GIRO * dt) % 360
            idx = int(self.ang // PASSO_GIRO) % self.capa_g.n
            if idx != self.frame_i:
                self.frame_i = idx
                self.lbl_capa.config(image=self.capa_g.quadro(idx))
        desenha = False
        if self.viz_on and self.viz_r is not None:
            niveis = self._niveis_viz(tocando)
            parado = not tocando and max(niveis) <= 0.02
            if not (parado and self._viz_zerado):
                self.viz_foto.paste(self.viz_r.quadro(niveis))
                self._viz_zerado = parado
            desenha = tocando or not self._viz_zerado
        if gira or desenha:
            self._id_anim = self.root.after(33 if self.viz_on else 50, self._anim)

    # ------------------------------ avisos ------------------------------
    def _texto_topo(self):
        if self.modo_mover:
            return "↔ ARRASTE · fixe com o atalho"
        partes = ["♪ TOCANDO AGORA"]
        if self.linhas and self.tipo_letra == "estimada":
            partes.append("≈ estimada")
        if self.atraso:
            partes.append(f"{self.atraso:+.1f}s")
        return "  ".join(partes)

    def _aviso(self, texto):
        self.lbl_topo.config(text=texto)
        if self.timer_aviso:
            self.root.after_cancel(self.timer_aviso)
        self.timer_aviso = self.root.after(1800, lambda: (setattr(self, "timer_aviso", None),
                                                          self.lbl_topo.config(text=self._texto_topo())))

    # ------------------------------ letra ------------------------------
    def _calc_alturas(self):
        self.alt_orig = 2 if max((len(x) for _, x in self.linhas), default=0) > 42 else 1
        self.alt_trad = 2 if max((len(x) for x in (self.traducao or [])), default=0) > 48 else 1

    def _atualizar_quadro(self):
        deve = self.letra_on and bool(self.linhas)
        mostra_trad = deve and self.trad_on and bool(self.traducao)
        estado = (deve, mostra_trad, self.alt_orig, self.alt_trad)
        if estado == self._estado_quadro:
            return
        self._estado_quadro = estado
        for w in (self.lbl_orig, self.lbl_trad, self.lbl_prox, self.quadro_letra):
            w.pack_forget()
        if deve:
            self.lbl_orig.config(height=self.alt_orig)
            self.lbl_orig.pack(fill="x")
            if mostra_trad:
                self.lbl_trad.config(height=self.alt_trad)
                self.lbl_trad.pack(fill="x", pady=(2, 0))
            else:
                self.lbl_prox.pack(fill="x")
            self.quadro_letra.pack(fill="x", pady=(8, 0))
        self._reposicionar()

    def _definir_letra(self, pacote):
        if pacote and pacote.get("tipo") == "estimada" and not self.est_on:
            pacote = None                    # sincronia estimada parece letra errada: só mostra se o usuário pedir
        if pacote:
            self.linhas, self.traducao = pacote["linhas"], pacote.get("traducao")
            self.tipo_letra, self.fonte_letra = pacote.get("tipo", "sync"), pacote.get("fonte", "")
        else:
            self.linhas, self.traducao, self.tipo_letra, self.fonte_letra = [], None, "sync", ""
        self.tempos = [t for t, _ in self.linhas]
        self.idx_letra = -2
        self._calc_alturas()
        self.lbl_topo.config(text=self._texto_topo())
        self._atualizar_quadro()
        if pacote:
            self._garantir_traducao()

    def _obsoleto(self, musica):
        return lambda: self.musica != musica

    def _pedir_letra_se_preciso(self):
        s = self.snap
        if (self.letra_pedida or not self.letra_on or not self.ativo or not s.get("ativo")
                or s.get("tipo") == "video" or self.musica is None):
            return
        if s.get("dur", 0) > 0 or time.time() - self.t_troca >= 3:
            self.letra_pedida, self.traducao_pedida = True, self.trad_on
            self.letras.pedir(self.musica, s["titulo"], s["artista"], s.get("dur", 0), s.get("pode_yt", True),
                              self.trad_on, self.fila_letras, self._obsoleto(self.musica))

    def _garantir_traducao(self):
        if self.trad_on and self.linhas and self.traducao is None and not self.traducao_pedida and self.musica:
            self.traducao_pedida = True
            self.letras.pedir_traducao(self.musica, self.musica[0], self.musica[1], self.snap.get("dur", 0),
                                       list(self.linhas), self.tipo_letra, self.fonte_letra, self.fila_letras,
                                       self._obsoleto(self.musica))

    def _atualizar_letra(self, pos):
        if not (self.letra_on and self.linhas):
            return None
        p = pos + self.atraso
        idx = bisect.bisect_right(self.tempos, p) - 1
        if idx != self.idx_letra:
            self.idx_letra = idx
            atual = self.linhas[idx][1] if idx >= 0 else ""
            self.lbl_orig.config(text=cortar(atual, 90) if atual else "♪")
            if self.trad_on and self.traducao:
                self.lbl_trad.config(text=cortar(self.traducao[idx] if 0 <= idx < len(self.traducao) else "", 100))
            else:
                self.lbl_prox.config(text=cortar(self.linhas[idx + 1][1] if idx + 1 < len(self.linhas) else "", 52))
        return (self.tempos[idx + 1] - p) * 1000 if idx + 1 < len(self.tempos) else None

    # ------------------------------ laços ------------------------------
    def _agendar_tick(self, ms):
        if self._id_tick:
            self.root.after_cancel(self._id_tick)
        self._id_tick = self.root.after(ms, self._tick)

    def _posicao(self):
        s = self.snap
        pos = s.get("pos", 0) + ((time.time() - s.get("ts", time.time())) if s.get("tocando") else 0)
        return min(max(pos, 0.0), s["dur"]) if s.get("dur", 0) > 0 else pos

    def _tick(self):
        espera, s = 1000, self.snap
        if self.visivel and s.get("ativo"):
            dur = s.get("dur", 0)
            if dur > 0:
                pos = self._posicao()
                px = int(self.larg_barra * pos / dur)
                if px != self._ult_px:
                    self._ult_px = px
                    self.canvas.coords(self.preench, 0, 0, px, 4)
                txt = f"{fmt_tempo(pos)} / {fmt_tempo(dur)}"
                if txt != self._ult_tempo:
                    self._ult_tempo = txt
                    self.lbl_tempo.config(text=txt)
                ms = self._atualizar_letra(pos)
                if ms is not None and s.get("tocando"):
                    espera = int(min(1000, max(60, ms + 20)))
            elif self._ult_tempo:
                self._ult_tempo = ""
                self.lbl_tempo.config(text="")
        self._id_tick = self.root.after(espera, self._tick)

    def _comando(self, cmd):
        a = self.aj
        if cmd == "sair":
            self.encerrar()
        elif cmd == "janela":
            self.abrir_janela()
        elif cmd == "recarregar_letra":              # o usuário trocou a letra no karaokê
            self.letra_pedida = self.traducao_pedida = False
            self._definir_letra(None)
        elif cmd in ("pausar", "proxima", "anterior"):
            self.fila_controle.put((cmd, None))
        elif cmd == "alternar":
            self.oculto_manual = not self.oculto_manual
            self._avaliar_visibilidade()
        elif cmd == "letra":
            self._salvar("overlay_letra", not a.get("overlay_letra"))
            self._aviso("Letra " + ("ligada" if a.get("overlay_letra") else "desligada"))
        elif cmd == "traducao":
            self._salvar("overlay_traducao", not a.get("overlay_traducao"))
            self._aviso("Tradução " + ("ligada" if a.get("overlay_traducao") else "desligada"))
        elif cmd in ("adiantar", "atrasar"):
            self.atraso = round(self.atraso + (0.5 if cmd == "adiantar" else -0.5), 1)
            self.idx_letra = -2
            self.lbl_topo.config(text=self._texto_topo())
        elif cmd == "posicao":
            atual = self.pos.get("preset")
            nome = PRESETS[(PRESETS.index(atual) + 1) % len(PRESETS)] if atual in PRESETS else PRESETS[0]
            self._salvar("overlay_pos", {"preset": nome})
            self._aviso("↔ " + nome.replace("-", " "))
        elif cmd == "mover":
            self.modo_mover = not self.modo_mover
            self._definir_click_through(not self.modo_mover)
            if not self.modo_mover:
                self._salvar("overlay_pos", {"x": self.root.winfo_x(), "y": self.root.winfo_y()})
            self.lbl_topo.config(text=self._texto_topo())
            self._avaliar_visibilidade()

    def _atualizar(self):
        while not self.fila_cmd.empty():
            self._comando(self.fila_cmd.get_nowait())
        if self.aj.versao != self._ver:
            self._aplicar_config()

        while not self.fila_letras.empty():
            tipo, musica, dado = self.fila_letras.get_nowait()
            if musica != self.musica:
                continue
            if tipo == "letra":
                self._definir_letra(dado)
            elif tipo == "traducao":
                self.traducao, self.idx_letra = dado, -2
                self._calc_alturas()
                self._estado_quadro = None
                self._atualizar_quadro()

        s = self.ras.snapshot()
        self.snap = s
        if s.get("ativo"):
            musica = (s["titulo"], s["artista"])
            if musica != self.musica:
                self.musica, self.t_troca = musica, time.time()
                self.letra_pedida = self.traducao_pedida = False
                self.atraso, self.faixa_capa = 0.0, None
                self.lbl_titulo.config(text=cortar(s["titulo"], 30))
                self.lbl_artista.config(text=cortar(s["artista"], 38))
                self._definir_letra(None)
                if not s.get("capa"):
                    self._carregar_capa(None)      # sem capa ainda: disco liso até ela chegar
                if self.modo == "ao-trocar":
                    if self.timer_esconder:
                        self.root.after_cancel(self.timer_esconder)
                    self.timer_esconder = self.root.after(SEGUNDOS_VISIVEL * 1000, self._esconder_depois)
                self._agendar_tick(30)
            if s.get("capa") and s["capa"] != self.faixa_capa:
                self.faixa_capa = s["capa"]
                self._carregar_capa(s["capa"])
            self._pedir_letra_se_preciso()
        self._avaliar_visibilidade()
        self.root.after(250, self._atualizar)
