"""Status IA: lectura del status.md que exporta el portafolio (botón "⤓ status.md").

Funciones puras (sin Streamlit) para convertir el Markdown en estructuras y DataFrames,
más el guardado del último status.md cargado desde la app.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

# dashboard/.cache/status_ia/status.md (.cache no se versiona)
STATUS_PATH = Path(__file__).resolve().parents[2] / ".cache" / "status_ia" / "status.md"

ESTADO_COLOR: dict[str, str] = {
    "Bloqueado": "#dc2626",
    "Freezado": "#64748b",
    "Pendiente": "#a16207",
    "En desarrollo": "#2563eb",
    "Elaborando": "#7c3aed",
    "QA": "#0891b2",
    "Testing": "#0d9488",
    "Fixing bugs": "#ea580c",
    "Producción": "#16a34a",
}

_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_MESES_ESTIMADOS = 3


@dataclass
class Desarrollador:
    desc: str
    ausencias: str
    tabla: pd.DataFrame


@dataclass
class StatusIA:
    generado: str
    resumen: list[str]
    atencion: dict[str, list[str]]
    capacidad: pd.DataFrame
    capacidad_nota: str
    detalle: dict[str, Desarrollador]
    prodqa: list[str] = field(default_factory=list)

    def resumen_valor(self, clave: str) -> str:
        for linea in self.resumen:
            if linea.lower().startswith(clave.lower()):
                return linea.split(":", 1)[1].strip()
        return "—"

    def productos(self) -> pd.DataFrame:
        """Todas las filas de detalle con la columna Desarrollador."""
        partes = [
            d.tabla.assign(Desarrollador=n) for n, d in self.detalle.items() if not d.tabla.empty
        ]
        return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


# ---------- almacenamiento ----------
def cargar() -> str:
    return STATUS_PATH.read_text(encoding="utf-8") if STATUS_PATH.exists() else ""


def guardar(texto: str) -> None:
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(texto, encoding="utf-8")


def es_status(texto: str) -> bool:
    return bool(re.search(r"^Generado:", texto, re.MULTILINE))


# ---------- parser ----------
def secciones(md: str, nivel: int) -> dict[str, str]:
    """Divide el texto por encabezados de un nivel (## o ###)."""
    marca = "#" * nivel + " "
    out: dict[str, str] = {}
    actual: str | None = None
    buf: list[str] = []
    for line in md.splitlines():
        if line.startswith(marca) and not line.startswith(marca + "#"):
            if actual is not None:
                out[actual] = "\n".join(buf).strip()
            actual, buf = line[len(marca) :].strip(), []
        elif actual is not None:
            buf.append(line)
    if actual is not None:
        out[actual] = "\n".join(buf).strip()
    return out


def tabla(texto: str) -> pd.DataFrame:
    filas = [linea.strip() for linea in texto.splitlines() if linea.strip().startswith("|")]
    if len(filas) < 2:
        return pd.DataFrame()

    def celdas(linea: str) -> list[str]:
        return [c.strip() for c in linea.strip("|").split("|")]

    cab = celdas(filas[0])
    datos = [c for c in (celdas(f) for f in filas[2:]) if len(c) == len(cab)]
    return pd.DataFrame(datos, columns=cab)


def vinetas(texto: str) -> list[str]:
    return [linea[2:].strip() for linea in texto.splitlines() if linea.startswith("- ")]


def pct(valor: object) -> int:
    m = re.search(r"-?\d+", str(valor))
    return int(m.group()) if m else 0


def parse(md: str) -> StatusIA:
    g = re.search(r"^Generado:\s*(.+)$", md, re.MULTILINE)
    h2 = secciones(md, 2)
    detalle: dict[str, Desarrollador] = {}
    for dev, cuerpo in secciones(h2.get("Detalle por desarrollador", ""), 3).items():
        lineas = [x for x in cuerpo.splitlines() if x.strip() and not x.startswith("|")]
        aus = next((x.split(":", 1)[1].strip() for x in lineas if x.startswith("Ausencias:")), "")
        desc = " ".join(x for x in lineas if not x.startswith("Ausencias:"))
        detalle[dev] = Desarrollador(desc=desc, ausencias=aus, tabla=tabla(cuerpo))
    cap = h2.get("Capacidad", "")
    return StatusIA(
        generado=g.group(1).strip() if g else "—",
        resumen=vinetas(h2.get("Resumen", "")),
        atencion={
            k: [v for v in vinetas(t) if v != "Ninguno"]
            for k, t in secciones(h2.get("Requiere atención", ""), 3).items()
        },
        capacidad=tabla(cap),
        capacidad_nota=next((x for x in cap.splitlines() if x.startswith("Con capacidad")), ""),
        detalle=detalle,
        prodqa=[v for v in vinetas(h2.get("Producción y QA", "")) if v != "Ninguno"],
    )


# ---------- roadmap ----------
def _fecha(valor: object) -> pd.Timestamp | None:
    m = _FECHA.search(str(valor or ""))
    return pd.Timestamp(m.group()) if m else None


def roadmap(status: StatusIA) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Barras de Desarrollo (Inicio→Fin) y QA (Pruebas), y productos sin fechas.

    Igual que el portafolio: si falta una de las dos fechas se estima ±3 meses.
    """
    barras: list[dict[str, object]] = []
    sin_fechas: list[dict[str, object]] = []
    for dev, d in status.detalle.items():
        for _, r in d.tabla.iterrows():
            ini, fin, est = _fecha(r.get("Inicio")), _fecha(r.get("Fin")), False
            if ini is not None and fin is None:
                fin, est = ini + pd.DateOffset(months=_MESES_ESTIMADOS), True
            elif fin is not None and ini is None:
                ini, est = fin - pd.DateOffset(months=_MESES_ESTIMADOS), True
            base = {
                "Desarrollador": dev,
                "Producto": r["Producto"],
                "Estado": r["Estado"],
                "Avance": pct(r["Avance"]),
            }
            if ini is not None and fin is not None:
                barras.append(
                    {
                        **base,
                        "Fase": "Desarrollo",
                        "Inicio": ini,
                        "Fin": max(fin, ini),
                        "Fechas": f"{ini:%Y-%m-%d} → {fin:%Y-%m-%d}"
                        + (" (estimado)" if est else ""),
                        "Estimado": est,
                    }
                )
            pruebas = _FECHA.findall(str(r.get("Pruebas", "")))
            if pruebas:
                qi, qf = pd.Timestamp(pruebas[0]), pd.Timestamp(pruebas[-1])
                barras.append(
                    {
                        **base,
                        "Fase": "QA / Pruebas",
                        "Inicio": qi,
                        "Fin": max(qf, qi),
                        "Fechas": f"{qi:%Y-%m-%d} → {qf:%Y-%m-%d}",
                        "Estimado": False,
                    }
                )
            if ini is None and not pruebas:
                sin_fechas.append({**base, "Último comentario": r.get("Último comentario", "")})
    return pd.DataFrame(barras), pd.DataFrame(sin_fechas)
