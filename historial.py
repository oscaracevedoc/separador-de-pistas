"""Historial simple de canciones procesadas, guardado en historial.json."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
ARCHIVO_HISTORIAL = BASE / "historial.json"


def huella(datos: bytes) -> str:
    """Identifica una canción por su contenido (no por su nombre)."""
    return hashlib.sha256(datos).hexdigest()


def cargar() -> list[dict]:
    if not ARCHIVO_HISTORIAL.exists():
        return []
    try:
        return json.loads(ARCHIVO_HISTORIAL.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _guardar(entradas: list[dict]) -> None:
    tmp = ARCHIVO_HISTORIAL.with_suffix(".tmp")
    tmp.write_text(json.dumps(entradas, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ARCHIVO_HISTORIAL)


def buscar(hash_audio: str, modelo: str) -> dict | None:
    """Devuelve la entrada si esta canción ya se procesó con este modelo
    y sus archivos siguen existiendo en disco."""
    for e in cargar():
        if e["hash"] == hash_audio and e["modelo"] == modelo:
            if all(Path(p).exists() for p in e["stems"].values()):
                return e
    return None


def agregar(nombre: str, hash_audio: str, modelo: str, carpeta: Path, stems: dict[str, Path]) -> dict:
    entradas = [e for e in cargar() if not (e["hash"] == hash_audio and e["modelo"] == modelo)]
    entrada = {
        "nombre": nombre,
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "modelo": modelo,
        "carpeta": str(carpeta),
        "hash": hash_audio,
        "stems": {k: str(v) for k, v in stems.items()},
    }
    entradas.insert(0, entrada)
    _guardar(entradas)
    return entrada


def carpetas_en_uso() -> set[str]:
    return {e["carpeta"] for e in cargar()}
