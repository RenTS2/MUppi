"""Visualizador de espectro do overlay.

Captura o áudio que sai nas caixas (WASAPI loopback) SÓ para calcular as barras. Nada é gravado em disco,
enviado pela rede nem guardado: cada bloco de ~23 ms é analisado na memória e descartado.
Se a captura não estiver disponível, o overlay usa uma animação simulada (e avisa nas Configurações).
"""
import math
import random
import threading
import time
import warnings

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

from PIL import Image

BARRAS, SR, BLOCO = 34, 44100, 1024
CORES = {"ambar": (255, 179, 71), "verde": (118, 224, 92), "ciano": (84, 210, 255), "rosa": (255, 112, 190)}


# ------------------------------- análise -------------------------------
def arestas_bandas(n=BARRAS, bloco=BLOCO, fmax_bin=330):
    """Índices (inicios, contagens) das n bandas em escala logarítmica (graves mais finos). Cada uma tem >= 1 bin."""
    e, prev = [1], 1
    for i in range(1, n + 1):
        alvo = int(round(10 ** (math.log10(fmax_bin) * i / n)))
        prev = max(prev + 1, alvo)
        e.append(min(prev, bloco // 2))
    e = np.array(e)
    inicios = e[:-1]
    contagens = np.maximum(1, e[1:] - e[:-1])
    return inicios, contagens


def analisar(dados, janela, inicios, contagens, suave, pico):
    """dados: bloco (frames, canais) float32. Devolve (niveis 0..1 como lista, suave, pico)."""
    mono = dados.mean(axis=1) if dados.ndim == 2 else dados
    n = len(janela)
    if len(mono) < n:
        mono = np.pad(mono, (0, n - len(mono)))
    esp = np.abs(np.fft.rfft(mono[:n] * janela))
    bandas = np.add.reduceat(esp, inicios) / contagens
    bandas = np.log1p(bandas * 8.0) * (1.0 + np.arange(len(bandas)) * 0.035)   # compressão + realce dos agudos
    pico = max(float(bandas.max()), pico * 0.995, 1.5)                          # auto-ganho (nunca amplifica silêncio)
    alvo = bandas / pico
    suave = np.where(alvo > suave, suave + (alvo - suave) * 0.65, suave * 0.80 + alvo * 0.20)   # sobe rápido, cai devagar
    suave = np.clip(suave, 0.0, 1.0)
    return suave.tolist(), suave, pico


class Analisador:
    """Thread de captura. O overlay chama ligar()/desligar() conforme precisa; ler() devolve as barras atuais."""

    def __init__(self):
        self._niveis, self._t_dado = [0.0] * BARRAS, 0.0
        self.quer = threading.Event()
        self.estado = {"ok": False, "erro": "", "dispositivo": ""}
        self._thread = None

    def ligar(self):
        if np is None:
            self.estado["erro"] = "A biblioteca numpy não está instalada."
            return
        self.quer.set()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def desligar(self):
        self.quer.clear()

    def ler(self):
        """Barras atuais; se não chegou áudio nos últimos 250 ms (silêncio), devolve zeros."""
        return self._niveis if time.time() - self._t_dado < 0.25 else [0.0] * BARRAS

    def _loop(self):
        try:
            import soundcard as sc
        except Exception as e:
            self.estado.update(ok=False, erro=f"Captura de áudio indisponível ({type(e).__name__}).")
            return
        warnings.filterwarnings("ignore")
        janela = np.hanning(BLOCO).astype(np.float32)
        inicios, contagens = arestas_bandas()
        suave, pico = np.zeros(BARRAS), 1.5
        while True:
            self.quer.wait()
            try:
                alto = sc.default_speaker()
                mic = sc.get_microphone(id=str(alto.name), include_loopback=True)
                self.estado.update(ok=True, erro="", dispositivo=str(alto.name))
                with mic.recorder(samplerate=SR, channels=2, blocksize=BLOCO) as rec:
                    while self.quer.is_set():
                        dados = rec.record(numframes=BLOCO)
                        self._niveis, suave, pico = analisar(dados, janela, inicios, contagens, suave, pico)
                        self._t_dado = time.time()
            except Exception as e:
                self.estado.update(ok=False, erro=f"{type(e).__name__}: {str(e)[:120]}")
                self._niveis = [0.0] * BARRAS
                time.sleep(3)


class Simulador:
    """Animação plausível (pulso de ~120 bpm, graves mais fortes) para quando não há captura de áudio."""

    def __init__(self):
        self.t0, self.fase = time.time(), [random.random() * 6.28 for _ in range(BARRAS)]
        self.suave = [0.0] * BARRAS

    def ler(self, tocando=True):
        t = time.time() - self.t0
        batida = max(0.0, math.sin(math.pi * 2.0 * t)) ** 3
        for i in range(BARRAS):
            base = 0.30 + 0.70 * (1 - i / BARRAS) ** 0.8
            alvo = base * (0.30 + 0.70 * batida) * (0.55 + 0.45 * math.sin(t * (1.9 + 0.17 * i) + self.fase[i])) if tocando else 0.0
            v = self.suave[i]
            self.suave[i] = v + (alvo - v) * 0.6 if alvo > v else v * 0.80 + alvo * 0.20
        return list(self.suave)


# ------------------------------- cores -------------------------------
def cor_dominante(caminho):
    """Cor mais viva da capa (para combinar o visualizador com a música). None se não der."""
    try:
        im = Image.open(caminho).convert("RGB").resize((24, 24))
        px = list(im.getdata())
        melhor = max(px, key=lambda p: (max(p) - min(p) + 20) * (0.4 + max(p) / 255))
        fator = 235 / max(melhor) if max(melhor) < 235 else 1.0
        return tuple(min(255, int(c * fator)) for c in melhor)
    except Exception:
        return None


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


class Renderizador:
    """Desenha as barras como uma matriz de pontinhos espelhada (estilo vídeos de música eletrônica).
    Toda a geometria é pré-calculada; cada quadro custa menos de 1 ms (numpy)."""

    def __init__(self, largura, altura, barras=BARRAS):
        self.W, self.H, self.n = int(largura), int(altura), barras
        passo = self.W / barras
        d = passo * 0.60
        pitch = d * 1.28
        base_y = self.H * 0.62
        self.max_up = max(2, int(base_y // pitch))
        ys, xs = np.mgrid[0:self.H, 0:self.W]
        col = np.clip((xs / passo).astype(int), 0, barras - 1)
        cx = (col + 0.5) * passo
        lin = np.floor((base_y - ys - 0.5) / pitch).astype(int)       # >=0 acima da linha central, <0 abaixo
        cy = base_y - (lin + 0.5) * pitch
        dist = np.hypot(xs + 0.5 - cx, ys + 0.5 - cy)
        self.m = np.clip(d / 2 + 0.6 - dist, 0, 1).astype(np.float32)
        self.acima = lin >= 0
        self.k = np.where(self.acima, lin, -lin - 1)                    # distância ao centro, em pontos
        self.col = col
        self.max_down = max(1, int(round(self.max_up * 0.6)))
        self.base_cor = None
        self.set_cor(CORES["ambar"])

    def set_cor(self, base):
        if base == self.base_cor:
            return
        self.base_cor = base
        claro = _mix(base, (255, 255, 255), 0.30)
        tab = []
        for k in range(self.max_up + 1):
            f = k / max(1, self.max_up - 1)
            tab.append(_mix((255, 255, 255), claro, f / 0.2) if f < 0.2 else _mix(claro, base, (f - 0.2) / 0.8))
        tab = np.array(tab, dtype=np.float32)
        self.rgb = tab[np.minimum(self.k, self.max_up)]                  # (H, W, 3)

    def quadro(self, niveis):
        """niveis: sequência de n valores 0..1 -> imagem RGBA (PIL)."""
        niv = np.clip(np.asarray(niveis, dtype=np.float32), 0, 1)
        acesos = np.round(niv * self.max_up).astype(int)[self.col]
        lit = np.where(self.acima, self.k < acesos, self.k < np.floor(acesos * 0.6))
        alpha = self.m * np.where(lit, np.where(self.acima, 1.0, 0.40), 0.08)
        arr = np.empty((self.H, self.W, 4), np.uint8)
        arr[..., :3] = self.rgb
        arr[..., 3] = (alpha * 255).astype(np.uint8)
        return Image.fromarray(arr, "RGBA")
