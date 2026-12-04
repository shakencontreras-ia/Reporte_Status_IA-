"""Lectura del status.md del portafolio (Status IA) y armado del roadmap."""

from __future__ import annotations

import pandas as pd

from goes_rd_dashboard import status_ia

STATUS_MD = """\
# Status — Equipo Producto IA

Generado: 2026-12-04 15:12

## Resumen

- Desarrolladores: 2
- Productos asignados: 3 (activos: 2, en producción/terminados: 1)
- Avance medio: 50%
- Por estado: En desarrollo 2 · Bloqueado 1

## Requiere atención

### Bloqueados (1)

- **Check** — ANA · Bloqueado · 80%

### Fechas vencidas (0)

- Ninguno

## Capacidad

| Desarrollador | Productos | Activos | Cupo | Disponible | Avance medio |
|---|---|---|---|---|---|
| ANA | 2 | 1 | 3 | 2 | 60% |

Con capacidad para tomar algo nuevo: ANA (2 libres).

## Detalle por desarrollador

### ANA

Grafos y RAG

| Producto | Estado | Avance | Inicio | Fin | Pruebas | Último comentario |
|---|---|---|---|---|---|---|
| Grafo | En desarrollo | 40% | 2026-11-01 | — | 2027-01-05 → 2027-01-20 | Avanza |
| Check | Bloqueado | 80% | — | — | — | Bloqueado |

### LUIS

| Producto | Estado | Avance | Inicio | Fin | Pruebas | Último comentario |
|---|---|---|---|---|---|---|
| Portal | En desarrollo | 30% | 2026-10-01 | 2027-02-28 | — | OK |

## Producción y QA

- Ninguno
"""


def test_parse_lee_secciones() -> None:
    s = status_ia.parse(STATUS_MD)
    assert s.generado == "2026-12-04 15:12"
    assert s.resumen_valor("Avance medio") == "50%"
    assert s.atencion == {
        "Bloqueados (1)": ["**Check** — ANA · Bloqueado · 80%"],
        "Fechas vencidas (0)": [],
    }
    assert list(s.detalle) == ["ANA", "LUIS"]
    assert s.detalle["ANA"].desc == "Grafos y RAG"
    assert len(s.productos()) == 3
    assert s.capacidad_nota.startswith("Con capacidad")
    assert s.prodqa == []


def test_roadmap_estima_fin_y_separa_qa() -> None:
    barras, sin_fechas = status_ia.roadmap(status_ia.parse(STATUS_MD))
    grafo = barras[(barras["Producto"] == "Grafo") & (barras["Fase"] == "Desarrollo")].iloc[0]
    assert grafo["Fin"] == pd.Timestamp("2027-02-01")
    assert bool(grafo["Estimado"])
    qa = barras[barras["Fase"] == "QA / Pruebas"].iloc[0]
    assert (qa["Inicio"], qa["Fin"]) == (pd.Timestamp("2027-01-05"), pd.Timestamp("2027-01-20"))
    assert list(sin_fechas["Producto"]) == ["Check"]


def test_es_status() -> None:
    assert status_ia.es_status(STATUS_MD)
    assert not status_ia.es_status("# otro archivo")
