"""Mezcla, ecualización y masterización de las pistas separadas.

Cadena (todo local, con Pedalboard de Spotify + pyloudnorm):

  Por pista:  limpieza de graves (HPF) → EQ 3 bandas → volumen → mute
  Master:     HPF 30 Hz → EQ de estilo + ajuste fino → compresor "glue"
              → limitador hasta el loudness objetivo (LUFS) → techo de pico
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pedalboard as pb
import pyloudnorm as pyln
from pedalboard.io import AudioFile

# Frecuencias de las 3 bandas de EQ por pista.
F_GRAVES, F_MEDIOS, F_AGUDOS = 120.0, 1000.0, 6000.0

# Filtro paso-alto de "limpieza" por pista (quita retumbe que no aporta).
HPF_LIMPIEZA = {"voz": 80.0, "otros": 40.0, "bateria": 30.0, "bajo": 25.0}

# Estilos de EQ del master: (graves@100Hz, medios@2.5kHz, aire@10kHz) en dB.
ESTILOS_EQ = {
    "Neutro": (0.0, 0.0, 0.0),
    "Cálido": (1.5, -0.5, -1.0),
    "Brillante": (0.0, 0.5, 2.0),
    "Más graves": (2.5, 0.0, 0.5),
    "Presencia vocal": (-0.5, 1.5, 1.0),
}

# Loudness objetivo (LUFS integrados).
OBJETIVOS_LUFS = {
    "Streaming (Spotify, YouTube, Apple Music) · −14 LUFS": -14.0,
    "Dinámico / acústico · −16 LUFS": -16.0,
    "Fuerte (pop, electrónica, club) · −9 LUFS": -9.0,
}


@dataclass
class AjustePista:
    volumen_db: float = 0.0
    graves_db: float = 0.0
    medios_db: float = 0.0
    agudos_db: float = 0.0
    silenciar: bool = False


@dataclass
class AjusteMaster:
    estilo: str = "Neutro"
    graves_db: float = 0.0
    medios_db: float = 0.0
    aire_db: float = 0.0
    compresion: int = 4  # 0 = apagado … 10 = mucha
    lufs_objetivo: float = -14.0
    techo_db: float = -1.0
    limpiar_graves: bool = True
    pistas: dict[str, AjustePista] = field(default_factory=dict)


# ---------------------------------------------------------------- utilidades
def leer(ruta: Path) -> tuple[np.ndarray, int]:
    with AudioFile(str(ruta)) as f:
        return f.read(f.frames), int(f.samplerate)  # (canales, muestras)


def escribir(ruta: Path, audio: np.ndarray, sr: int) -> None:
    with AudioFile(str(ruta), "w", samplerate=sr, num_channels=audio.shape[0], bit_depth=24) as f:
        f.write(audio)


def lufs(audio: np.ndarray, sr: int) -> float:
    valor = pyln.Meter(sr).integrated_loudness(audio.T.astype(np.float64))
    return float(valor) if np.isfinite(valor) else -70.0


def pico_db(audio: np.ndarray) -> float:
    pico = float(np.max(np.abs(audio))) if audio.size else 0.0
    return float(20 * np.log10(pico)) if pico > 0 else -120.0


def _db(x: float) -> float:
    return float(10 ** (x / 20))


# ---------------------------------------------------------------- procesado
def procesar_pista(audio: np.ndarray, sr: int, nombre: str, aj: AjustePista, limpiar: bool) -> np.ndarray:
    cadena = []
    if limpiar and nombre in HPF_LIMPIEZA:
        cadena.append(pb.HighpassFilter(cutoff_frequency_hz=HPF_LIMPIEZA[nombre]))
    if aj.graves_db:
        cadena.append(pb.LowShelfFilter(cutoff_frequency_hz=F_GRAVES, gain_db=aj.graves_db, q=0.7))
    if aj.medios_db:
        cadena.append(pb.PeakFilter(cutoff_frequency_hz=F_MEDIOS, gain_db=aj.medios_db, q=0.8))
    if aj.agudos_db:
        cadena.append(pb.HighShelfFilter(cutoff_frequency_hz=F_AGUDOS, gain_db=aj.agudos_db, q=0.7))
    salida = pb.Pedalboard(cadena)(audio, sr) if cadena else audio
    return salida * _db(aj.volumen_db)


def _cadena_master(aj: AjusteMaster) -> pb.Pedalboard:
    g, m, a = ESTILOS_EQ.get(aj.estilo, (0.0, 0.0, 0.0))
    g, m, a = g + aj.graves_db, m + aj.medios_db, a + aj.aire_db
    cadena = [pb.HighpassFilter(cutoff_frequency_hz=30.0)]
    if g:
        cadena.append(pb.LowShelfFilter(cutoff_frequency_hz=100.0, gain_db=g, q=0.7))
    if m:
        cadena.append(pb.PeakFilter(cutoff_frequency_hz=2500.0, gain_db=m, q=0.7))
    if a:
        cadena.append(pb.HighShelfFilter(cutoff_frequency_hz=10000.0, gain_db=a, q=0.7))
    if aj.compresion > 0:
        # Compresión suave de bus ("glue"): umbral y ratio crecen con la intensidad.
        cadena.append(pb.Compressor(
            threshold_db=-8.0 - 1.6 * aj.compresion,
            ratio=min(1.5 + 0.25 * aj.compresion, 4.0),
            attack_ms=30.0,
            release_ms=150.0,
        ))
    return pb.Pedalboard(cadena)


def _limitar(audio: np.ndarray, sr: int, ganancia_db: float, techo_db: float) -> np.ndarray:
    # El limitador de Pedalboard deja el techo en 0 dBFS; luego bajamos al techo pedido.
    lim = pb.Limiter(threshold_db=0.0, release_ms=80.0)
    salida = lim(audio * _db(ganancia_db), sr) * _db(techo_db)
    return np.clip(salida, -_db(techo_db), _db(techo_db))


def masterizar(
    stems: dict[str, Path],
    ajustes: AjusteMaster,
    salida: Path,
    progreso=lambda f, t: None,
) -> dict:
    """Mezcla las pistas con sus ajustes, masteriza y guarda `salida` (.wav 24 bits)."""
    progreso(0.05, "Cargando pistas…")
    mezcla, sr = None, None
    for nombre, ruta in stems.items():
        aj = ajustes.pistas.get(nombre, AjustePista())
        if aj.silenciar:
            continue
        audio, sr_pista = leer(Path(ruta))
        sr = sr or sr_pista
        audio = procesar_pista(audio, sr, nombre, aj, ajustes.limpiar_graves)
        mezcla = audio if mezcla is None else mezcla + audio
    if mezcla is None:
        raise ValueError("Todas las pistas están silenciadas: no hay nada que masterizar.")

    progreso(0.3, "Ecualizando y comprimiendo…")
    lufs_mezcla = lufs(mezcla, sr)
    # Nivelamos a −18 LUFS para que el compresor trabaje siempre en el mismo rango.
    mezcla = mezcla * _db(-18.0 - lufs_mezcla)
    mezcla = _cadena_master(ajustes)(mezcla.astype(np.float32), sr)

    # Búsqueda binaria de la ganancia previa al limitador que alcanza el LUFS objetivo.
    progreso(0.5, "Ajustando loudness…")
    base = lufs(mezcla, sr)
    bajo, alto = -24.0, 24.0
    ganancia = ajustes.lufs_objetivo - base - ajustes.techo_db  # estimación inicial
    for i in range(10):
        resultado = _limitar(mezcla, sr, ganancia, ajustes.techo_db)
        medido = lufs(resultado, sr)
        if abs(medido - ajustes.lufs_objetivo) < 0.1:
            break
        if medido < ajustes.lufs_objetivo:
            bajo = ganancia
        else:
            alto = ganancia
        ganancia = (bajo + alto) / 2
        progreso(0.5 + 0.04 * (i + 1), "Ajustando loudness…")
    else:
        resultado = _limitar(mezcla, sr, ganancia, ajustes.techo_db)

    progreso(0.95, "Guardando master…")
    salida.parent.mkdir(parents=True, exist_ok=True)
    escribir(salida, resultado, sr)
    progreso(1.0, "¡Master listo!")
    return {
        "ruta": salida,
        "lufs_antes": round(lufs_mezcla, 1),
        "lufs_final": round(lufs(resultado, sr), 1),
        "pico_db": round(pico_db(resultado), 1),
        "reduccion_limitador_db": round(float(max(0.0, pico_db(mezcla) + ganancia)), 1),
    }
