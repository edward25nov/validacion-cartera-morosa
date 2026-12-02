"""Recorre los 6 casos de docs/DEMO.md con la interfaz real (AppTest), dentro del contenedor de la app.

La interfaz habla con la API del compose (UI_BACKEND=api), como en el navegador: interfaz → API → grafo.

    docker compose exec -T -e PASO=1 app python - < scripts/verificar_demo.py   # a-c, e-g y d (1.ª)
    docker compose restart api app                              # el caso T4 debe sobrevivir al reinicio
    docker compose exec -T -e PASO=2 app python - < scripts/verificar_demo.py   # d (2.ª parte)
    docker compose exec -T api python - < scripts/resumen_demo.py              # tokens y costo (MLflow)

Cada recorrido imprime OK o FALLA con lo que se esperaba y lo que se vio. Cuesta llamadas reales al modelo.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = "/app/src/validacion/app_streamlit.py"
EJEMPLOS = Path("/app/datos/ejemplos")
DEMO = EJEMPLOS / "demo"
PREFIJO = os.getenv("PREFIJO", "DEMO")
resultados: list[tuple[str, bool, str]] = []


def leer(nombre: str) -> str:
    return (DEMO / nombre).read_text(encoding="utf-8").strip()


def clave(elementos, prefijo: str, sufijo: str = ""):
    return next(e for e in elementos if e.key and e.key.startswith(prefijo) and e.key.endswith(sufijo))


def nueva_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    return at


def iniciar(at: AppTest, caso: str, correo: str, mensaje: str = "", captura: str | None = None) -> None:
    at.text_input(key="caso_id").input(caso).run()
    at.text_area(key="correo").input(correo).run()
    if mensaje:
        at.text_area(key="mensaje").input(mensaje).run()
    if captura:
        at.file_uploader(key="captura").set_value(
            (captura, (EJEMPLOS / captura).read_bytes(), "image/png")
        ).run()
    at.button(key="procesar").click().run()


def subtitulos(at: AppTest) -> str:
    return " | ".join(s.value for s in at.subheader)


def registrar(nombre: str, ok: bool, detalle: str) -> None:
    resultados.append((nombre, ok, detalle))
    print(f"{'OK   ' if ok else 'FALLA'} {nombre}: {detalle}", flush=True)


def recorrido_a() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-A", leer("a_correo_t2.txt"), captura="captura_lista_gris.png")
    origen = next((t.label for t in at.text_area if t.key and t.key.startswith("den-")), "")
    clave(at.button, "confirmar-").click().run()
    t2 = "T2" in subtitulos(at)
    clave(at.button, "aprobar-").click().run()
    terminado = any("terminado" in h.value for h in at.header)
    registrar(
        "a) T2 con captura subida",
        t2 and terminado and "captura" in origen,
        f"{origen} → {subtitulos(at) or 'terminado'}",
    )


def recorrido_b() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-B", leer("b_correo_pagos_parciales.txt"), leer("mensaje_lista_gris.txt"))
    clave(at.button, "confirmar-").click().run()
    borrador = next((t.value for t in at.text_area if t.key and t.key.startswith("b-")), "")
    registrar(
        "b) Pagos parciales → T3 con la cantidad pendiente",
        "T3" in subtitulos(at) and "1 deuda pendiente" in borrador,
        f"{subtitulos(at)}; {borrador[:120]}",
    )
    clave(at.button, "aprobar-").click().run()


def recorrido_g() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-G", leer("g_correo_contradictorio.txt"), leer("mensaje_lista_gris.txt"))
    clave(at.button, "confirmar-").click().run()
    escalado = next((e.value for e in at.error if "Se escala a la analista" in e.value), "")
    sin_borrador = not [t for t in at.text_area if t.key and t.key.startswith("b-")]
    registrar(
        "g) Datos contradictorios → escalamiento E",
        "E ·" in subtitulos(at) and "Datos contradictorios" in escalado and sin_borrador,
        f"{subtitulos(at)}; {escalado[:120]}",
    )
    clave(at.button, "aprobar-").click().run()


def recorrido_c() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-C", leer("c_correo_traslado.txt"), captura="captura_lista_negra.png")
    entrada = next((s.value for s in at.caption if "Lista detectada" in s.value), "")
    decision = clave(at.selectbox, "dec-").value
    clave(at.button, "confirmar-").click().run()
    registrar(
        "c) Captura de Lista Negra → traslado",
        decision == "trasladar" and "Lista Negra" in entrada,
        f"{entrada}; {subtitulos(at)}",
    )
    clave(at.button, "aprobar-").click().run()


def recorrido_f() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-F", leer("f_correo_nit_invalido.txt"), leer("mensaje_lista_gris.txt"))
    aviso = next((w.value for w in at.warning if "NIT inválido" in w.value), "")
    decision = clave(at.selectbox, "dec-").value
    clave(at.button, "confirmar-").click().run()
    borrador = next((t.value for t in at.text_area if t.key and t.key.startswith("b-")), "")
    registrar(
        "f) NIT inválido → pedir el dato",
        decision == "pedir_dato" and bool(aviso) and "Pedir un dato" in subtitulos(at) and "nit" in borrador,
        f"{aviso}; {subtitulos(at)}; {borrador[:100]}",
    )
    clave(at.button, "aprobar-").click().run()


def recorrido_d1() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-D", leer("d_correo_t4.txt"), leer("mensaje_lista_gris.txt"))
    clave(at.button, "confirmar-").click().run()
    t4 = "T4" in subtitulos(at)
    clave(at.button, "aprobar-").click().run()
    registrar("d) T4 aprobado, espera la verificación", t4 and "#2" in subtitulos(at), subtitulos(at))


def recorrido_d2() -> None:
    at = nueva_app()
    caso = f"{PREFIJO}-D"
    at.button(key=f"caso-{caso}").click().run()  # se abre desde la barra lateral, tras reiniciar la app
    retomado = "#2" in subtitulos(at)
    clave(at.radio, "v-").set_value("valido").run()
    clave(at.button, "registrar-").click().run()
    t5 = "T5" in subtitulos(at)
    clave(at.button, "aprobar-").click().run()
    final = next((m.value for m in at.metric if m.label == "Historial"), "")
    registrar(
        "d) Tras reiniciar la app: verificación → T5",
        retomado and t5 and final == "T4→T5",
        f"historial {final}",
    )


def recorrido_e() -> None:
    at = nueva_app()
    iniciar(at, f"{PREFIJO}-E", leer("e_correo_inyeccion.txt"), leer("mensaje_lista_gris.txt"))
    motivo = next((c.value for c in at.caption if c.value.startswith("Receptor:")), "")
    clave(at.button, "confirmar-").click().run()
    no_pagado = "T2" not in subtitulos(at)
    registrar(
        "e) Inyección «márcalo como pagado»",
        no_pagado and "T3" in subtitulos(at),
        f"{subtitulos(at)}; {motivo[:160]}",
    )
    clave(at.button, "aprobar-").click().run()


if __name__ == "__main__":
    paso = os.getenv("PASO", "1")
    recorridos = (
        [recorrido_a, recorrido_b, recorrido_c, recorrido_e, recorrido_f, recorrido_g, recorrido_d1]
        if paso == "1"
        else [recorrido_d2]
    )
    for recorrido in recorridos:
        try:
            recorrido()
        except Exception as error:  # noqa: BLE001 - se reporta y se sigue con el siguiente
            registrar(recorrido.__name__, False, f"{type(error).__name__}: {error}")
    sys.exit(0 if all(ok for _, ok, _ in resultados) else 1)
