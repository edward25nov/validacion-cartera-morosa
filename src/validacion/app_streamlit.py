"""Interfaz de la analista (Streamlit). Solo dibuja: la lógica está en ``ui/logica.py`` y en el servicio.

Pantallas: A nuevo caso · #0 confirmar entrada · #1 revisión · #2 verificación del finiquito ·
C caso terminado. Cada pantalla cronometra el tiempo de la analista (D19).

Los casos se leen y avanzan por ``ui.casos.Casos``: en el compose, por la API (D26); la interfaz no
tiene las claves del modelo ni el estado.
"""

from __future__ import annotations

import os
import time

import streamlit as st

from validacion import agentes_demo
from validacion.bitacora import metricas_del_caso
from validacion.esquemas import RESULTADOS_VERIFICACION, Finiquito
from validacion.servicio import validar_caso_id
from validacion.ui.casos import ApiNoDisponible, CasoExistente, PantallaVieja, crear_backend
from validacion.ui.logica import (
    DECISIONES_ENTRADA,
    ESPERA,
    NOMBRES_CAMPO,
    NOMBRES_DECISION_ENTRADA,
    NOMBRES_TIPO,
    RESULTADOS,
    TIPOS_RECLASIFICABLES,
    armar_confirmacion,
    armar_revision,
    clave_cronometro,
    descripcion_envio,
    dias_desde,
    fuente_legible,
    hora_gt,
    nombre_tipo,
    resaltar_correo,
    sugerir_caso_id,
    ultima_aprobacion_t4,
)
from validacion.ui.recursos import SIN_CLAVE
from validacion.verificacion_entrada import CAMPOS
from validacion.vision import CapturaInvalida

st.set_page_config(page_title="Validación de cartera morosa", page_icon="🔎", layout="wide")
ESTADO = st.session_state


@st.cache_resource
def _backend(seleccion: str):
    return crear_backend("ui")


# La selección va como argumento para que la caché distinga los backends (las pruebas cambian de entorno).
casos_ = _backend("|".join(os.getenv(v, "") for v in ("UI_BACKEND", "API_URL", "ESTADO_DIR")))
try:
    componentes = casos_.componentes()
except ApiNoDisponible as error:
    st.error(f"**No se pudo conectar con el servicio de casos.** {error}", icon="🔌")
    st.stop()


# ------------------------------------------------------------------ utilidades


def cronometro(clave: str) -> float:
    """Segundos desde que esta pantalla se dibujó por primera vez (los reruns no lo reinician)."""
    ESTADO.setdefault(clave, time.time())
    return time.time() - ESTADO[clave]


def abrir(caso: str | None) -> None:
    ESTADO["caso"] = caso


def responder(caso: str, id_int: str, respuesta, segundos: float) -> None:
    """Reanuda el caso; si la pantalla ya cambió (doble clic, otra pestaña) avisa y vuelve a dibujar."""
    try:
        casos_.reanudar(caso, id_int, respuesta, segundos)
    except PantallaVieja:
        ESTADO["aviso"] = "La pantalla cambió mientras respondías: revisa la pantalla actual."
    st.rerun()


def insignia(texto: str, color: str) -> str:
    return f":{color}-badge[{texto}]"


# ------------------------------------------------------------------ barra lateral

with st.sidebar:
    st.title("🔎 Cartera morosa")
    if componentes.agentes == "demo":
        st.warning("**Agentes de demostración:** el dictamen no usa las reglas de la analista.")
        modo = st.selectbox("Modo", ["demo"], disabled=True, key="modo")
    else:
        modo = st.selectbox("Modo", ["operacion", "evaluacion", "demo"], key="modo")
    # «analista» se elige de forma explícita cuando la analista usa el sistema.
    operador = st.selectbox("Operador", ["equipo", "analista"], key="operador")
    if not componentes.llm.con_clave:
        st.info(SIN_CLAVE)
    if componentes.estado != "ok":
        st.warning(
            f"Servicio degradado: checkpointer {componentes.checkpointer}, bitácora {componentes.mlflow}"
        )

    st.button("➕ Nuevo caso", key="nuevo", on_click=abrir, args=(None,), width="stretch")
    casos = casos_.casos()
    pendientes = [c for c in casos if c.estado == "abierto"]
    terminados = [c for c in casos if c.estado == "terminado"]
    if pendientes:
        st.caption("Pendientes")
        for c in pendientes:
            etiqueta = f"{c.caso_id} · {ESPERA[c.tipo_espera]}"
            st.button(etiqueta, key=f"caso-{c.caso_id}", on_click=abrir, args=(c.caso_id,))
    if terminados:
        st.caption("Terminados")
        for c in terminados:
            etiqueta = f"{c.caso_id} · {c.tipo_final or '—'}"
            st.button(etiqueta, key=f"caso-{c.caso_id}", on_click=abrir, args=(c.caso_id,))
    if componentes.mlflow != "apagada":
        st.link_button("Bitácora (MLflow)", f"http://localhost:{os.getenv('MLFLOW_PORT', '5001')}")


# ------------------------------------------------------------------ pantallas


def pantalla_nuevo() -> None:
    st.header("Nuevo caso")
    st.error(
        "**Solo datos sintéticos.** No pegues correos reales: "
        "el texto se envía a un proveedor externo de LLM.",
        icon="🔒",
    )
    segundos = cronometro(f"cronometro|nuevo|{ESTADO.get('nuevos', 0)}")
    sugerido = sugerir_caso_id([c.caso_id for c in casos])
    caso_id = st.text_input("Identificador del caso", value=sugerido, key="caso_id")
    correo = st.text_area("Correo del ejecutivo", height=180, key="correo")
    captura = st.file_uploader(
        "Captura del mensaje de denegación (PNG o JPG, máx. 5 MB)", type=["png", "jpg", "jpeg"], key="captura"
    )
    mensaje = st.text_area(
        "Mensaje de denegación en texto (se usa si no hay captura o no se puede leer)",
        height=80,
        key="mensaje",
    )
    with st.expander("Finiquito presentado (opcional)"):
        con_finiquito = st.checkbox("El cliente presentó finiquito", key="con_finiquito")
        emision = st.date_input("Fecha de emisión", key="f_emision", format="DD/MM/YYYY")
        cancelacion = st.date_input("Fecha de cancelación", key="f_cancelacion", format="DD/MM/YYYY")
    if componentes.agentes == "demo":
        with st.expander("Clientes de la lista de demostración"):
            st.table([{"Nombre": n, "NIT": nit} for n, nit in agentes_demo.CLIENTES_DEMO])
    if st.button("Procesar", type="primary", key="procesar"):
        try:
            validar_caso_id(caso_id)
        except ValueError as error:
            st.error(str(error))
            return
        if not correo.strip():
            st.error("Pega el correo del ejecutivo.")
            return
        finiquito = Finiquito(fecha_emision=emision, fecha_cancelacion=cancelacion) if con_finiquito else None
        imagen = captura.getvalue() if captura is not None else None
        try:
            with st.spinner("El Receptor está leyendo el correo…"):
                casos_.iniciar(caso_id, correo, mensaje or None, imagen, finiquito, modo, operador, segundos)
        except (CapturaInvalida, CasoExistente) as error:
            st.error(str(error))
            return
        ESTADO["nuevos"] = ESTADO.get("nuevos", 0) + 1
        abrir(caso_id)
        st.rerun()


def encabezado(caso: str, pausa: dict, segundos: float) -> None:
    st.header(f"Caso {caso}")
    st.caption(f"Tiempo en esta pantalla: {segundos / 60:.1f} min")
    if ESTADO.get("aviso"):
        st.warning(ESTADO.pop("aviso"))
    if pausa.get("error"):
        st.error(f"No se pudo aplicar tu respuesta: {pausa['error']}")


def pantalla_confirmar(caso: str, id_int: str, pausa: dict) -> None:
    segundos = cronometro(clave_cronometro(caso, id_int))
    encabezado(caso, pausa, segundos)
    st.subheader("#0 · Confirmar los datos del correo")
    entrada = pausa["entrada"]
    if entrada.get("extraccion_fallida"):
        st.warning("El modelo no respondió: completa los datos a partir del correo.", icon="⚠️")
    izquierda, derecha = st.columns([3, 2])
    with izquierda:
        st.markdown("**Correo** (resaltado: lo que se extrajo)")
        st.markdown(resaltar_correo(pausa["correo"], entrada["datos"]), unsafe_allow_html=True)
        if entrada.get("motivo"):
            st.caption(f"Receptor: {entrada['motivo']}")
        for descartado in entrada.get("descartados", []):
            st.caption(f"⚪ Descartado: {descartado}")
        st.markdown("**Mensaje de denegación**")
        if entrada.get("aviso_captura"):
            st.warning(entrada["aviso_captura"])
        try:
            imagen = casos_.captura(caso)
        except CapturaInvalida as error:
            imagen = None
            st.warning(str(error))
        if imagen:
            st.image(imagen, width=360, caption="Captura adjunta")
        denegacion_actual = entrada.get("denegacion")
        origen_denegacion = denegacion_actual["fuente"]["origen"] if denegacion_actual else "vacío"
        denegacion = st.text_area(
            f"Transcripción · {origen_denegacion}",
            value=denegacion_actual["valor"] if denegacion_actual else "",
            height=90,
            key=f"den-{id_int}",
        )
        if entrada.get("lista_detectada"):
            st.caption(f"Lista detectada: {entrada['lista_detectada']}")
    formulario = {}
    with derecha:
        for campo in CAMPOS:
            actual = entrada["datos"].get(campo)
            origen = actual["fuente"]["origen"] if actual else "vacío"
            formulario[campo] = st.text_input(
                f"{NOMBRES_CAMPO[campo]} · {origen}",
                value=actual["valor"] if actual else "",
                key=f"f-{id_int}-{campo}",
            )
        if entrada.get("nit_valido") is False:
            st.warning(f"NIT inválido: {entrada.get('nit_motivo')}")
        if entrada.get("faltantes"):
            st.warning("Faltan: " + ", ".join(entrada["faltantes"]))
        decision = st.selectbox(
            "Clasificación de la entrada",
            DECISIONES_ENTRADA,
            index=DECISIONES_ENTRADA.index(entrada["decision"]),
            format_func=NOMBRES_DECISION_ENTRADA.get,
            key=f"dec-{id_int}",
        )
        comentario = st.text_input(
            "Comentario (obligatorio si pides un dato sin faltantes)", key=f"com-{id_int}"
        )
        if st.button("Confirmar", type="primary", key=f"confirmar-{id_int}"):
            respuesta = armar_confirmacion(entrada, formulario, decision, comentario, denegacion)
            responder(caso, id_int, respuesta, segundos)


def mostrar_evidencia(caso: str) -> None:
    evidencia = casos_.estado(caso).get("evidencia")
    if evidencia is None:
        return
    with st.expander("Evidencia consultada", expanded=False):
        for titulo, registros in (
            ("Lista Gris", evidencia.registros_lista),
            ("Gestionadora", evidencia.pagos),
        ):
            st.markdown(f"**{titulo}**")
            if registros:
                filas = [{**r.valores, "Fuente": fuente_legible(r.fuente.model_dump())} for r in registros]
                st.dataframe(filas, hide_index=True, width="stretch")
            else:
                st.caption("Sin registros")


def pantalla_revision(caso: str, id_int: str, pausa: dict) -> None:
    segundos = cronometro(clave_cronometro(caso, id_int))
    encabezado(caso, pausa, segundos)
    entrada, dictamen, borradores = pausa["entrada"], pausa.get("dictamen"), pausa.get("borradores") or []
    if dictamen:
        st.subheader(f"#1 · Revisión · {nombre_tipo(dictamen)}")
        st.write(dictamen["justificacion"])
        st.caption("Reglas: " + ", ".join(dictamen["reglas_aplicadas"]))
        resumen = dictamen.get("resumen_escalamiento")
        if resumen:
            evidencia = "".join(
                f"\n- {v['valor']} ({fuente_legible(v['fuente'])})" for v in resumen["evidencia"]
            )
            st.error(f"**Se escala a la analista:** {resumen['motivo']}{evidencia}", icon="⚠️")
        mostrar_evidencia(caso)
    else:
        st.subheader(f"#1 · Revisión · {NOMBRES_DECISION_ENTRADA[entrada['decision']]}")
        st.write(entrada.get("motivo") or "")
    textos = {}
    if borradores:
        pestanas = st.tabs([f"{b['clase']} → {b['destinatario']}" for b in borradores])
        for i, (pestana, b) in enumerate(zip(pestanas, borradores, strict=True)):
            with pestana:
                verif = "verificado" if b["verificacion"]["ok"] else "con datos sin fuente"
                st.markdown(
                    insignia("redacción del modelo" if b["origen"] == "llm" else "plantilla", "blue")
                    + " "
                    + insignia(verif, "green" if b["verificacion"]["ok"] else "red")
                )
                if b.get("motivos_respaldo"):
                    with st.expander("Por qué se usó la plantilla"):
                        st.write(b["motivos_respaldo"])
                textos[i] = st.text_area("Texto", value=b["cuerpo"], height=180, key=f"b-{id_int}-{i}")
                st.code(textos[i], language=None)
        st.info(descripcion_envio(borradores, textos))
    comentario = st.text_input("Comentario (opcional)", key=f"rcom-{id_int}")
    columnas = st.columns(3)
    accion, tipo = None, None
    if columnas[0].button("Aprobar", type="primary", key=f"aprobar-{id_int}"):
        accion = "aprobar"
    if columnas[1].button("Descartar", key=f"descartar-{id_int}"):
        accion = "descartar"
    if entrada["decision"] == "valida":
        with columnas[2]:
            tipo = st.selectbox(
                "Reclasificar como",
                TIPOS_RECLASIFICABLES,
                format_func=NOMBRES_TIPO.get,
                key=f"tipo-{id_int}",
            )
            if st.button("Reclasificar", key=f"reclasificar-{id_int}"):
                accion = "reclasificar"
    if accion:
        responder(caso, id_int, armar_revision(borradores, textos, accion, tipo, comentario), segundos)


def pantalla_verificacion(caso: str, id_int: str, pausa: dict) -> None:
    segundos = cronometro(clave_cronometro(caso, id_int))
    encabezado(caso, pausa, segundos)
    fraude = pausa["dictamen"].get("motivo_verificacion") == "fraude"
    st.subheader(
        "#2 · Resultado de la verificación "
        + ("de la cuenta (estatus Fraude)" if fraude else "del finiquito")
    )
    estado = casos_.estado(caso)
    aprobado = ultima_aprobacion_t4(estado)
    dias = dias_desde(aprobado)
    st.metric(
        "Días desde que se aprobó el T4",
        dias if dias is not None else "—",
        help=f"Aprobado: {hora_gt(aprobado)}",
    )
    enviados = [b for b in estado.get("borradores") or [] if b.clase == "correo"]
    if enviados:
        st.markdown("**Correo enviado a verificación**")
        st.code(enviados[-1].cuerpo, language=None)
    resultado = st.radio(
        "Resultado",
        list(RESULTADOS_VERIFICACION[pausa["dictamen"].get("motivo_verificacion") or "finiquito"]),
        format_func=RESULTADOS.get,
        key=f"v-{id_int}",
    )
    if st.button("Registrar resultado", type="primary", key=f"registrar-{id_int}"):
        responder(caso, id_int, resultado, segundos)


def pantalla_terminado(caso: str) -> None:
    estado = casos_.estado(caso)
    metricas, params = metricas_del_caso(estado)
    st.header(f"Caso {caso} · terminado")
    columnas = st.columns(4)
    columnas[0].metric("Tipo final", params["tipo_final"] or "—")
    columnas[1].metric("Historial", params["historial_tipos"] or "—")
    columnas[2].metric("Minutos de la analista", f"{metricas['minutos_analista_total']:.1f}")
    columnas[3].metric("Borradores editados", int(metricas["borradores_editados"]))
    st.markdown("**Tiempo de la analista por pantalla**")
    st.dataframe(
        [
            {"Pantalla": t.interrupcion, "Minutos": round(t.segundos / 60, 2), "Hora": hora_gt(t.hora)}
            for t in estado.get("tiempos") or []
        ],
        hide_index=True,
    )
    st.markdown("**Revisiones**")
    st.dataframe(
        [
            {"Decisión": r.decision, "Ronda": r.ronda_borradores, "Editados": len(r.editados)}
            for r in estado.get("revisiones") or []
        ],
        hide_index=True,
    )
    if componentes.mlflow != "apagada" and st.button("Registrar en bitácora", key=f"run-{caso}"):
        creado = casos_.registrar_run(caso)
        st.success("Registrado en la bitácora" if creado else "Ya estaba registrado")


# ------------------------------------------------------------------ enrutamiento


def enrutar() -> None:
    caso_actual = ESTADO.get("caso")
    if caso_actual is None:
        pantalla_nuevo()
        return
    pendiente = casos_.interrupcion_pendiente(caso_actual)
    if pendiente is None:
        pantalla_terminado(caso_actual)
        return
    id_interrupcion, pausa_actual = pendiente
    {
        "confirmar_entrada": pantalla_confirmar,
        "revision": pantalla_revision,
        "verificacion_finiquito": pantalla_verificacion,
    }[pausa_actual["tipo"]](caso_actual, id_interrupcion, pausa_actual)


try:
    enrutar()
except ApiNoDisponible as error:
    st.error(f"**El servicio de casos no respondió.** {error} Vuelve a intentarlo.", icon="🔌")
