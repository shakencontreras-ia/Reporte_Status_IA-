"""Status IA: tablero del status.md del portafolio (equipo Producto IA).

El status.md se sube desde la barra lateral, protegido con contraseña
(ADMIN_PASSWORD en secrets de Streamlit o STATUS_IA_PASSWORD en el entorno).
"""

from __future__ import annotations

import hmac
import os
import re

import pandas as pd
import streamlit as st

from goes_rd_dashboard import status_ia
from goes_rd_dashboard.status_ia import ESTADO_COLOR, StatusIA, pct
from goes_rd_dashboard.ui.components import page_header
from goes_rd_dashboard.ui.context import DashboardContext


# ---------- carga ----------
@st.cache_data(show_spinner=False)
def _parse(texto: str) -> StatusIA:
    return status_ia.parse(texto)


def _password() -> str:
    try:
        clave = str(st.secrets.get("ADMIN_PASSWORD", "") or "")
    except Exception:  # sin secrets.toml
        clave = ""
    return clave or os.environ.get("STATUS_IA_PASSWORD", "")


def panel_carga() -> None:
    """Barra lateral: publicar un status.md nuevo."""
    with st.sidebar.expander(":material/upload: Cargar status.md", expanded=not status_ia.cargar()):
        clave = _password()
        if not clave:
            st.warning("Falta ADMIN_PASSWORD en los secrets de la app.")
            return
        pwd = st.text_input("Contraseña", type="password", key="sia_pwd")
        archivo = st.file_uploader("status.md del portafolio", type=["md"], key="sia_up")
        if st.button("Publicar", type="primary", width="stretch", disabled=archivo is None):
            if archivo is None:
                return
            if not hmac.compare_digest(pwd.encode(), clave.encode()):
                st.error("Contraseña incorrecta.")
                return
            texto = archivo.getvalue().decode("utf-8", errors="replace")
            if not status_ia.es_status(texto):
                st.error("No parece un status.md del portafolio (falta 'Generado:').")
                return
            status_ia.guardar(texto)
            st.rerun()


def status_actual() -> StatusIA | None:
    """Muestra el panel de carga y devuelve el status publicado (o None)."""
    panel_carga()
    texto = status_ia.cargar()
    if not texto:
        st.info(
            "Aún no hay status cargado. En el portafolio pulsa **⤓ status.md** y súbelo desde "
            "**Cargar status.md** en la barra lateral.",
            icon=":material/info:",
        )
        return None
    return _parse(texto)


def filtros(status: StatusIA) -> tuple[list[str], list[str], str]:
    todas = status.productos()
    with st.sidebar:
        st.markdown("**Filtros Status IA**")
        devs = st.multiselect("Desarrollador", list(status.detalle), key="sia_dev")
        estados = sorted(todas["Estado"].unique()) if not todas.empty else []
        est = st.multiselect("Estado", estados, key="sia_est")
        txt = st.text_input("Buscar producto", key="sia_txt")
    return devs, est, txt


def filtrar(df: pd.DataFrame, devs: list[str], est: list[str], txt: str) -> pd.DataFrame:
    if df.empty:
        return df
    if devs:
        df = df[df["Desarrollador"].isin(devs)]
    if est:
        df = df[df["Estado"].isin(est)]
    if txt:
        df = df[df["Producto"].str.contains(txt, case=False, na=False, regex=False)]
    return df


def kpis(status: StatusIA) -> None:
    prod = status.resumen_valor("Productos asignados")
    activos = re.search(r"activos:\s*(\d+)", prod)
    cols = st.columns(5)
    cols[0].metric("Desarrolladores", status.resumen_valor("Desarrolladores"))
    cols[1].metric("Productos", prod.split(" ")[0] if prod != "—" else "—")
    cols[2].metric("Activos", activos.group(1) if activos else "—")
    cols[3].metric("Avance medio", status.resumen_valor("Avance medio"))
    cols[4].metric("Alertas", sum(len(v) for v in status.atencion.values()))


# ---------- vista ----------
def _chip(estado: str) -> str:
    c = ESTADO_COLOR.get(estado, "#475569")
    return (
        f'<span style="background:{c}1a;color:{c};border:1px solid {c};'
        f'padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700">{estado}</span>'
    )


def _md(texto: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto)


def _lista(items: list[str]) -> None:
    if not items:
        st.caption("Ninguno ✅")
    for it in items:
        st.markdown(
            f"<div style='font-size:14px;margin:4px 0'>• {_md(it)}</div>", unsafe_allow_html=True
        )


def _atencion(status: StatusIA) -> None:
    por_estado = status.resumen_valor("Por estado")
    if por_estado != "—":
        chips = []
        for parte in por_estado.split("·"):
            nombre = re.sub(r"\s+\d+$", "", parte.strip())
            chips.append(f"{_chip(nombre)} <b>{pct(parte.split()[-1])}</b>&nbsp;")
        st.markdown(" ".join(chips), unsafe_allow_html=True)
    cols = st.columns(2)
    for i, (titulo, items) in enumerate(status.atencion.items()):
        with cols[i % 2].container(border=True):
            st.markdown(f"**{titulo}**")
            _lista(items)
    with st.container(border=True):
        st.markdown(f"**Producción y QA ({len(status.prodqa)})**")
        _lista(status.prodqa)


def _detalle(status: StatusIA, devs: list[str], est: list[str], txt: str) -> None:
    for dev, d in status.detalle.items():
        if d.tabla.empty or (devs and dev not in devs):
            continue
        t = filtrar(d.tabla.assign(Desarrollador=dev), [], est, txt).drop(columns="Desarrollador")
        if t.empty:
            continue
        t = t.assign(Avance=t["Avance"].map(pct))
        prom = round(d.tabla["Avance"].map(pct).mean())
        with st.expander(f"**{dev}** · {len(d.tabla)} productos · {prom}% promedio", expanded=True):
            if d.desc:
                st.caption(d.desc)
            if d.ausencias:
                st.info(f"Ausencias: {d.ausencias}")
            st.dataframe(
                t,
                hide_index=True,
                width="stretch",
                column_config={
                    "Avance": st.column_config.ProgressColumn(
                        "Avance", min_value=0, max_value=100, format="%d%%"
                    ),
                    "Último comentario": st.column_config.TextColumn(width="large"),
                },
            )


def _capacidad(status: StatusIA) -> None:
    cap = status.capacidad.copy()
    if not cap.empty:
        for c in ["Productos", "Activos", "Cupo", "Disponible", "Avance medio"]:
            cap[c] = cap[c].map(pct)
        st.bar_chart(cap.set_index("Desarrollador")[["Activos", "Cupo"]], stack=False, height=300)
        st.dataframe(
            cap,
            hide_index=True,
            width="stretch",
            column_config={
                "Avance medio": st.column_config.ProgressColumn(
                    min_value=0, max_value=100, format="%d%%"
                )
            },
        )
    if status.capacidad_nota:
        st.success(status.capacidad_nota)


def render(ctx: DashboardContext) -> None:
    del ctx  # Status IA no depende de los datos de GitHub
    status = status_actual()
    page_header(
        "Status IA — Equipo Producto IA",
        f"Generado: {status.generado}" if status else "Status del portafolio de productos IA",
    )
    if status is None:
        return
    devs, est, txt = filtros(status)
    kpis(status)
    tab_res, tab_det, tab_cap = st.tabs(
        [
            ":material/warning: Requiere atención",
            ":material/list: Detalle",
            ":material/groups: Capacidad",
        ]
    )
    with tab_res:
        _atencion(status)
    with tab_det:
        _detalle(status, devs, est, txt)
    with tab_cap:
        _capacidad(status)
