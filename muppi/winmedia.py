"""Leitura e controle do que está tocando no Windows (GSMTC)."""
import asyncio
import queue
import time
from datetime import datetime, timezone

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)
from winrt.windows.storage.streams import Buffer, DataReader, InputStreamOptions

from .util import log

INTERVALO = 1.0          # consulta enquanto toca (s)
INTERVALO_PARADO = 2.0   # consulta quando pausado / sem nada tocando (s)

async def ler_capa(props):
    try:
        ref = props.thumbnail
        if ref is None:
            return None
        stream = await ref.open_read_async()
        tamanho = stream.size
        if not tamanho:
            return None
        buf = Buffer(tamanho)
        await stream.read_async(buf, tamanho, InputStreamOptions.READ_AHEAD)
        leitor = DataReader.from_buffer(buf)
        dados = bytearray(buf.length)
        leitor.read_bytes(dados)
        return bytes(dados)
    except Exception:
        return None


async def _gerenciador(cache: dict):
    if "gerenciador" not in cache:
        cache["gerenciador"] = await MediaManager.request_async()
    return cache["gerenciador"]


async def ler_musica(cache: dict):
    sessao = (await _gerenciador(cache)).get_current_session()
    if sessao is None:
        return None
    props = await sessao.try_get_media_properties_async()
    titulo, artista = props.title or "", props.artist or ""
    if not titulo and not artista:
        return None

    info = sessao.get_playback_info()
    tocando = info.playback_status == PlaybackStatus.PLAYING

    chave = (titulo, artista)
    if chave != cache.get("chave"):
        cache.update(chave=chave, capa=None, tentativas=0)
    if cache["capa"] is None and cache["tentativas"] < 6:
        cache["tentativas"] += 1
        cache["capa"] = await ler_capa(props)

    pos = dur = 0.0
    try:
        tl = sessao.get_timeline_properties()
        dur = (tl.end_time - tl.start_time).total_seconds()
        pos = (tl.position - tl.start_time).total_seconds()
        if tocando and dur > 0:
            decorrido = (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
            if 0 <= decorrido <= dur:
                pos += decorrido
        pos = min(max(pos, 0.0), dur) if dur > 0 else 0.0
    except Exception:
        pos = dur = 0.0

    return {
        "titulo": titulo, "artista": artista, "album": props.album_title or "",
        "app": (sessao.source_app_user_model_id or ""), "tocando": tocando,
        "capa": cache["capa"], "pos": pos, "dur": dur,
    }


async def executar_comando(cache: dict, comando: str, valor=None) -> bool:
    sessao = (await _gerenciador(cache)).get_current_session()
    if sessao is None:
        return False
    if comando == "proxima":
        return bool(await sessao.try_skip_next_async())
    if comando == "anterior":
        return bool(await sessao.try_skip_previous_async())
    if comando == "pausar":
        return bool(await sessao.try_toggle_play_pause_async())
    if comando == "seek":
        return bool(await sessao.try_change_playback_position_async(int(float(valor) * 10_000_000)))
    return False


def thread_leitora(rastreador, fila_controle: "queue.Queue"):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    cache: dict = {}
    while True:
        try:
            r = loop.run_until_complete(ler_musica(cache))
        except Exception:
            r = None
            cache.pop("gerenciador", None)
        try:
            rastreador.atualizar(r)
        except Exception as e:
            log("erro no rastreador:", e)

        intervalo = INTERVALO if (r and r["tocando"]) else INTERVALO_PARADO
        try:
            comando, valor = fila_controle.get(timeout=intervalo)
        except queue.Empty:
            continue
        try:
            loop.run_until_complete(executar_comando(cache, comando, valor))
        except Exception:
            cache.pop("gerenciador", None)
        time.sleep(0.4)  # dá tempo do player atualizar


