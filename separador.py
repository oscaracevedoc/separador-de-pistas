"""Motor de separación: envuelve la API de Demucs (demucs.api.Separator)."""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Callable, Optional

# En Apple Silicon, si alguna operación no está implementada en MPS (GPU),
# PyTorch la ejecuta en CPU en lugar de fallar.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

# Modelos de 4 pistas disponibles (voz, batería, bajo, otros).
MODELOS = {
    "htdemucs": "Estándar (recomendado): buen balance calidad/velocidad",
    "htdemucs_ft": "Más preciso, ~4 veces más lento (4 modelos afinados)",
    "hdemucs_mmi": "Híbrido anterior (v3): algo más rápido, menos preciso",
    "mdx_extra": "Clásico MDX: alternativa, calidad intermedia",
}

# Nombre de cada stem de Demucs -> nombre del archivo de salida.
NOMBRES_STEMS = {
    "vocals": "voz",
    "drums": "bateria",
    "bass": "bajo",
    "other": "otros",
}

ProgresoFn = Callable[[float, str], None]


def dispositivo_disponible() -> str:
    import torch

    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def nombre_carpeta_seguro(nombre: str) -> str:
    """Quita caracteres problemáticos para usar el nombre como carpeta."""
    limpio = re.sub(r'[\\/:*?"<>|]+', "_", nombre).strip(" .")
    return limpio or "cancion"


def _segmentos_totales(modelo, largo: int, shifts: int, overlap: float) -> int:
    """Cuántos trozos va a procesar Demucs en total (para la barra de progreso)."""
    submodelos = getattr(modelo, "models", None) or [modelo]
    total = 0
    for sub in submodelos:
        largo_seg = int(sub.samplerate * float(sub.segment))
        paso = max(1, int((1 - overlap) * largo_seg))
        total += math.ceil(largo / paso) * max(1, shifts)
    return max(1, total)


def cargar_separador(modelo: str, dispositivo: str):
    """Carga (y descarga la primera vez) el modelo de Demucs."""
    from demucs.api import Separator

    return Separator(model=modelo, device=dispositivo, progress=False)


def separar(
    separador,
    archivo: Path,
    carpeta_salida: Path,
    progreso: Optional[ProgresoFn] = None,
) -> dict[str, Path]:
    """Separa `archivo` en stems .wav dentro de `carpeta_salida`.

    Devuelve {nombre_stem_es: ruta_wav}.
    """
    from demucs.audio import save_audio

    progreso = progreso or (lambda f, t: None)
    progreso(0.0, "Leyendo audio…")
    wav = separador._load_audio(Path(archivo))

    overlap = separador._overlap
    total = _segmentos_totales(separador.model, wav.shape[1], separador._shifts, overlap)
    hechos = 0

    def callback(info: dict) -> None:
        nonlocal hechos
        if info.get("state") == "end":
            hechos += 1
            frac = min(hechos / total, 1.0)
            progreso(0.02 + 0.93 * frac, f"Separando… {int(frac * 100)}%")

    separador.update_parameter(callback=callback)
    try:
        _, stems = separador.separate_tensor(wav, separador.samplerate)
    finally:
        separador.update_parameter(callback=None)

    progreso(0.96, "Guardando pistas…")
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    salidas: dict[str, Path] = {}
    for nombre_demucs, audio in stems.items():
        nombre = NOMBRES_STEMS.get(nombre_demucs, nombre_demucs)
        ruta = carpeta_salida / f"{nombre}.wav"
        save_audio(audio.cpu(), ruta, samplerate=separador.samplerate)
        salidas[nombre] = ruta

    progreso(1.0, "¡Listo!")
    return salidas
