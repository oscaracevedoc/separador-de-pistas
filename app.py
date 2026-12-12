"""Separador de pistas: app web local (Streamlit) sobre Demucs.

Ejecutar con:  ./iniciar.sh   (o:  streamlit run app.py)
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

import streamlit as st

BASE = Path(__file__).resolve().parent
CARPETA_SALIDAS = BASE / "salidas"

st.set_page_config(page_title="Separador de pistas", page_icon="🎚️", layout="centered")
st.title("🎚️ Separador de pistas")
st.caption("Separa una canción en voz, batería, bajo y otros usando Demucs, 100% local.")


# ---------------------------------------------------------------- dependencias
def dependencias_faltantes() -> list[str]:
    return [m for m in ("torch", "demucs", "sphn", "pedalboard", "pyloudnorm") if importlib.util.find_spec(m) is None]


faltan = dependencias_faltantes()
if faltan:
    st.error(f"Faltan dependencias de Python: **{', '.join(faltan)}**")
    st.markdown(
        "Cierra la app y ejecútala con el script de inicio, que las instala solo:\n\n"
        "```bash\n./iniciar.sh\n```\n\n"
        "O instálalas a mano en este mismo entorno de Python:\n\n"
        f"```bash\n{sys.executable} -m pip install -r requirements.txt\n```"
    )
    st.stop()

with st.spinner("Cargando librerías de audio (la primera vez puede tardar 1–2 minutos)…"):
    import historial  # noqa: E402
    import masterizacion as mst  # noqa: E402
    import separador as sep  # noqa: E402

    dispositivo = sep.dispositivo_disponible()  # importa PyTorch


@st.cache_resource(show_spinner=False)
def obtener_separador(modelo: str, dispositivo: str):
    return sep.cargar_separador(modelo, dispositivo)


def elegir_carpeta(nombre_cancion: str, modelo: str) -> Path:
    """salidas/<canción>/ ; si ese nombre ya lo usa otra versión, salidas/<canción> (<modelo>)/."""
    base = sep.nombre_carpeta_seguro(nombre_cancion)
    en_uso = historial.carpetas_en_uso()
    candidatos = [base, f"{base} ({modelo})"] + [f"{base} ({modelo}) {i}" for i in range(2, 100)]
    for nombre in candidatos:
        carpeta = CARPETA_SALIDAS / nombre
        if str(carpeta) not in en_uso and not carpeta.exists():
            return carpeta
    return CARPETA_SALIDAS / f"{base} ({modelo}) {len(en_uso)}"


def mostrar_resultado(entrada: dict) -> None:
    st.success(f"Pistas guardadas en: `{entrada['carpeta']}`")
    orden = ["voz", "bateria", "bajo", "otros"]
    etiquetas = {"voz": "🎤 Voz", "bateria": "🥁 Batería", "bajo": "🎸 Bajo", "otros": "🎹 Otros"}
    stems = entrada["stems"]
    for nombre in sorted(stems, key=lambda n: orden.index(n) if n in orden else 99):
        ruta = Path(stems[nombre])
        st.markdown(f"**{etiquetas.get(nombre, nombre)}**")
        col_audio, col_boton = st.columns([4, 1])
        datos = ruta.read_bytes()
        col_audio.audio(datos, format="audio/wav")
        col_boton.download_button(
            "Descargar",
            data=datos,
            file_name=f"{Path(entrada['carpeta']).name} - {ruta.name}",
            mime="audio/wav",
            key=f"dl-{entrada['hash']}-{entrada['modelo']}-{nombre}",
        )


def seccion_master(entrada: dict) -> None:
    """Mezcla + EQ + masterización de las pistas separadas."""
    st.subheader("4. Ecualizar y masterizar (opcional)")
    st.caption(
        "Ajusta cada pista, elige el estilo y el loudness final, y genera "
        "`master.wav` (24 bits) en la carpeta de la canción."
    )
    clave = f"{entrada['hash']}-{entrada['modelo']}"
    etiquetas = {"voz": "🎤 Voz", "bateria": "🥁 Batería", "bajo": "🎸 Bajo", "otros": "🎹 Otros"}
    with st.form(f"master-{clave}"):
        st.markdown("**Pistas** (dB; 0 = sin cambio)")
        ajustes_pistas = {}
        for nombre in ["voz", "bateria", "bajo", "otros"]:
            if nombre not in entrada["stems"]:
                continue
            c0, c1, c2, c3, c4, c5 = st.columns([1.3, 1, 1, 1, 1, 0.9])
            c0.markdown(f"<br>{etiquetas[nombre]}", unsafe_allow_html=True)
            ajustes_pistas[nombre] = mst.AjustePista(
                volumen_db=c1.slider("Volumen", -12.0, 6.0, 0.0, 0.5, key=f"{clave}-{nombre}-v"),
                graves_db=c2.slider("Graves", -12.0, 12.0, 0.0, 0.5, key=f"{clave}-{nombre}-g"),
                medios_db=c3.slider("Medios", -12.0, 12.0, 0.0, 0.5, key=f"{clave}-{nombre}-m"),
                agudos_db=c4.slider("Agudos", -12.0, 12.0, 0.0, 0.5, key=f"{clave}-{nombre}-a"),
                silenciar=c5.checkbox("Mute", key=f"{clave}-{nombre}-s"),
            )
        limpiar = st.checkbox(
            "Limpiar graves innecesarios (paso-alto en voz 80 Hz, otros 40 Hz, batería 30 Hz)",
            value=True, key=f"{clave}-limpiar",
        )

        st.markdown("**Master**")
        c1, c2 = st.columns(2)
        estilo = c1.selectbox("Estilo de EQ", list(mst.ESTILOS_EQ), key=f"{clave}-estilo")
        objetivo = c2.selectbox("Loudness final", list(mst.OBJETIVOS_LUFS), key=f"{clave}-lufs")
        c1, c2, c3 = st.columns(3)
        graves = c1.slider("Graves master (100 Hz)", -6.0, 6.0, 0.0, 0.5, key=f"{clave}-mg")
        medios = c2.slider("Medios master (2.5 kHz)", -6.0, 6.0, 0.0, 0.5, key=f"{clave}-mm")
        aire = c3.slider("Aire (10 kHz)", -6.0, 6.0, 0.0, 0.5, key=f"{clave}-ma")
        c1, c2 = st.columns(2)
        compresion = c1.slider("Compresión (0 = apagada)", 0, 10, 4, key=f"{clave}-comp")
        techo = c2.slider("Techo de pico (dBFS)", -3.0, -0.1, -1.0, 0.1, key=f"{clave}-techo")
        enviar = st.form_submit_button("Masterizar", type="primary")

    ruta_master = Path(entrada["carpeta"]) / "master.wav"
    if enviar:
        ajustes = mst.AjusteMaster(
            estilo=estilo, graves_db=graves, medios_db=medios, aire_db=aire,
            compresion=compresion, lufs_objetivo=mst.OBJETIVOS_LUFS[objetivo],
            techo_db=techo, limpiar_graves=limpiar, pistas=ajustes_pistas,
        )
        barra = st.progress(0.0, text="Preparando…")
        try:
            info = mst.masterizar(
                entrada["stems"], ajustes, ruta_master,
                lambda f, t: barra.progress(min(max(f, 0.0), 1.0), text=t),
            )
        except Exception as err:  # noqa: BLE001
            barra.empty()
            st.error(f"No se pudo masterizar: {err}")
            return
        st.session_state[f"info-{clave}"] = info

    if ruta_master.exists():
        info = st.session_state.get(f"info-{clave}")
        if info:
            st.caption(
                f"Loudness: {info['lufs_antes']} → **{info['lufs_final']} LUFS** · "
                f"pico {info['pico_db']} dBFS · limitador hasta {info['reduccion_limitador_db']} dB"
            )
        datos = ruta_master.read_bytes()
        col_audio, col_boton = st.columns([4, 1])
        col_audio.audio(datos, format="audio/wav")
        col_boton.download_button(
            "Descargar", data=datos, mime="audio/wav",
            file_name=f"{Path(entrada['carpeta']).name} - master.wav", key=f"dl-master-{clave}",
        )


# ---------------------------------------------------------------- interfaz

archivo = st.file_uploader("1. Sube o arrastra tu canción", type=["mp3", "wav", "flac"])

modelo = st.selectbox(
    "2. Modelo de Demucs",
    options=list(sep.MODELOS),
    format_func=lambda m: f"{m} — {sep.MODELOS[m]}",
)
st.caption(
    f"Procesando en: **{'GPU Apple (MPS)' if dispositivo == 'mps' else dispositivo.upper()}**. "
    "La primera vez que uses un modelo se descarga (≈80 MB a 320 MB)."
)

if archivo is not None:
    datos = archivo.getvalue()
    hash_audio = historial.huella(datos)
    nombre_cancion = Path(archivo.name).stem

    previa = historial.buscar(hash_audio, modelo)
    if previa:
        if st.session_state.get("recien_procesada") != f"{hash_audio}-{modelo}":
            st.info(
                f"Esta canción ya se procesó con **{modelo}** el {previa['fecha']}. "
                "Se muestran las pistas guardadas, sin volver a procesar."
            )
        mostrar_resultado(previa)
        st.divider()
        seccion_master(previa)
    elif st.button("3. Separar pistas", type="primary"):
        barra = st.progress(0.0, text="Preparando…")

        def progreso(fraccion: float, texto: str) -> None:
            barra.progress(min(max(fraccion, 0.0), 1.0), text=texto)

        sufijo = Path(archivo.name).suffix.lower()
        with tempfile.NamedTemporaryFile(suffix=sufijo, delete=False) as tmp:
            tmp.write(datos)
            ruta_tmp = Path(tmp.name)

        carpeta = elegir_carpeta(nombre_cancion, modelo)
        try:
            try:
                with st.spinner(f"Cargando modelo {modelo}…"):
                    separador = obtener_separador(modelo, dispositivo)
                stems = sep.separar(separador, ruta_tmp, carpeta, progreso)
            except RuntimeError as err:
                if dispositivo == "cpu":
                    raise
                st.warning(f"La GPU falló ({err}). Reintentando en CPU (más lento)…")
                with st.spinner(f"Cargando modelo {modelo} en CPU…"):
                    separador = obtener_separador(modelo, "cpu")
                stems = sep.separar(separador, ruta_tmp, carpeta, progreso)
        except Exception as err:  # noqa: BLE001
            barra.empty()
            st.error(f"No se pudo separar la canción: {err}")
            if "huggingface" in str(err).lower() or "connection" in str(err).lower():
                st.caption("La primera vez se necesita internet para descargar el modelo.")
            st.stop()
        finally:
            ruta_tmp.unlink(missing_ok=True)

        historial.agregar(nombre_cancion, hash_audio, modelo, carpeta, stems)
        st.session_state["recien_procesada"] = f"{hash_audio}-{modelo}"
        st.rerun()

# ---------------------------------------------------------------- historial
st.divider()
st.subheader("Historial")
entradas = historial.cargar()
if entradas:
    st.dataframe(
        [{"Canción": e["nombre"], "Fecha": e["fecha"], "Modelo": e["modelo"], "Carpeta": e["carpeta"]}
         for e in entradas],
        hide_index=True,
        use_container_width=True,
    )
else:
    st.caption("Todavía no has procesado ninguna canción.")
