#!/usr/bin/env bash
# Inicia el Separador de pistas en macOS (Apple Silicon).
# - Busca un Python compatible (3.10 a 3.13); si no hay, ofrece instalarlo con Homebrew.
# - Crea un entorno virtual en .venv e instala las dependencias (solo la primera vez
#   o cuando cambia requirements.txt).
# - Abre la app en el navegador.
set -euo pipefail
cd "$(dirname "$0")"

rojo() { printf '\033[31m%s\033[0m\n' "$*"; }
verde() { printf '\033[32m%s\033[0m\n' "$*"; }

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "Aviso: esta app está pensada para macOS con Apple Silicon; en otro sistema funciona pero sin GPU Apple."
fi

version_ok() {  # $1 = ejecutable de python
  "$1" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null
}

PY=""
for cand in python3.12 python3.11 python3.13 python3.10 python3; do
  if command -v "$cand" >/dev/null 2>&1 && version_ok "$cand"; then PY="$(command -v "$cand")"; break; fi
done

if [[ -z "$PY" ]]; then
  rojo "No encontré Python 3.10–3.13."
  if command -v brew >/dev/null 2>&1; then
    read -r -p "¿Instalarlo ahora con Homebrew (brew install python@3.12)? [s/N] " r
    if [[ "$r" =~ ^[sSyY]$ ]]; then
      brew install python@3.12
      PY="$(brew --prefix python@3.12)/bin/python3.12"
    fi
  fi
  if [[ -z "$PY" ]]; then
    echo "Instala Python 3.12 de una de estas formas y vuelve a ejecutar ./iniciar.sh:"
    echo "  • Homebrew:  brew install python@3.12   (Homebrew: https://brew.sh)"
    echo "  • Instalador oficial: https://www.python.org/downloads/macos/"
    exit 1
  fi
fi
verde "Usando $("$PY" --version) ($PY)"

if [[ ! -x .venv/bin/python ]]; then
  echo "Creando entorno virtual en .venv…"
  "$PY" -m venv .venv
fi

HUELLA="$(shasum requirements.txt | cut -d' ' -f1)"
if [[ ! -f .deps_instaladas || "$(cat .deps_instaladas)" != "$HUELLA" ]]; then
  echo "Instalando dependencias (PyTorch, Demucs, Streamlit, Pedalboard…). La primera vez tarda unos minutos."
  .venv/bin/python -m pip install --upgrade pip
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    rojo "Falló la instalación de dependencias. Revisa tu conexión a internet y vuelve a intentar."
    exit 1
  fi
  echo "$HUELLA" > .deps_instaladas
fi

# Evita que Streamlit pida un email la primera vez (deja el campo vacío).
if [[ ! -f "$HOME/.streamlit/credentials.toml" ]]; then
  mkdir -p "$HOME/.streamlit"
  printf '[general]\nemail = ""\n' > "$HOME/.streamlit/credentials.toml"
fi

verde "Abriendo la app en http://localhost:8501  (Ctrl+C para cerrar)"
exec .venv/bin/python -m streamlit run app.py
