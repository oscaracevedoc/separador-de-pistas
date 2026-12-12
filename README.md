# 🎚️ Separador de pistas

App web local para separar una canción en **voz, batería, bajo y otros** con
[Demucs](https://github.com/adefossez/demucs) (Meta, open source), y opcionalmente
**ecualizar y masterizar** el resultado. Todo corre en tu Mac, sin servicios pagos.

## Uso rápido (macOS, Apple Silicon)

```bash
./iniciar.sh
```

La primera vez el script:

1. Busca Python 3.10–3.13 (si no lo hay, ofrece instalar `python@3.12` con Homebrew o
   te dice exactamente cómo instalarlo).
2. Crea un entorno virtual en `.venv` e instala PyTorch, Demucs, Streamlit, Pedalboard y pyloudnorm.
3. Abre la app en <http://localhost:8501>.

Las siguientes veces arranca directo. La primera vez que uses cada modelo de Demucs
se descarga (80–320 MB); después funciona sin internet.

## Flujo

1. **Sube o arrastra** un `.mp3`, `.wav` o `.flac`.
2. **Elige el modelo**:
   | Modelo | Para qué |
   |---|---|
   | `htdemucs` | Estándar, recomendado |
   | `htdemucs_ft` | Más preciso, ~4× más lento |
   | `hdemucs_mmi` | Versión anterior, algo más rápida |
   | `mdx_extra` | Alternativa clásica |
3. **Separar pistas**: barra de progreso real mientras procesa (usa la GPU de Apple vía MPS;
   si falla, reintenta en CPU).
4. **Escucha y descarga** cada pista. Quedan en `salidas/<nombre de la canción>/`:
   `voz.wav`, `bateria.wav`, `bajo.wav`, `otros.wav`.
5. *(Opcional)* **Ecualizar y masterizar**: genera `master.wav` (24 bits) en la misma carpeta.

## Ecualización y masterización

Hecho con [Pedalboard](https://github.com/spotify/pedalboard) (Spotify) y
[pyloudnorm](https://github.com/csteinmetz1/pyloudnorm), sobre las 4 pistas separadas:

- **Por pista**: volumen, EQ de 3 bandas (graves 120 Hz, medios 1 kHz, agudos 6 kHz), mute, y
  limpieza opcional de graves (paso-alto en voz 80 Hz, otros 40 Hz, batería 30 Hz).
- **Master**: paso-alto 30 Hz → EQ por estilo (Neutro, Cálido, Brillante, Más graves,
  Presencia vocal) + ajuste fino → compresor de bus (“glue”) → limitador que alcanza el
  loudness objetivo:
  - Streaming (Spotify/YouTube/Apple Music): **−14 LUFS**
  - Dinámico/acústico: **−16 LUFS**
  - Fuerte (pop/electrónica): **−9 LUFS**
- Techo de pico configurable (por defecto −1 dBFS) y reporte del LUFS final.

Es una cadena de masterización estándar y bien calibrada, no un reemplazo de un ingeniero
de mastering: conviene escuchar y ajustar a oído.

## Historial

Cada canción procesada se guarda en `historial.json` (nombre, fecha, modelo, carpeta).
La canción se identifica por su **contenido** (hash), así que si vuelves a subir la misma
—aunque tenga otro nombre— con el mismo modelo, se muestran las pistas ya guardadas
en vez de reprocesar. Si borras la carpeta de salida, se vuelve a procesar.

## Instalación manual (si no usas `iniciar.sh`)

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/streamlit run app.py
```

## Archivos

- `app.py` — interfaz (Streamlit)
- `separador.py` — separación con Demucs y progreso
- `masterizacion.py` — mezcla, EQ y masterización
- `historial.py` — historial de canciones procesadas
- `iniciar.sh` — detecta/instala dependencias y arranca la app
