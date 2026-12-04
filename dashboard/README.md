# Tablero de avance I+D (GOES)

Tablero ejecutivo en Streamlit sobre el avance del equipo de Investigación y Desarrollo del
Gobierno de El Salvador, construido desde GitHub: pull requests, revisiones, GitHub Actions y
tags. Descubre solo los repos de las organizaciones configuradas, mide 14 KPIs con meta y
semáforo e incluye un asistente opcional con Grok (xAI).

## Uso

```bash
uv sync
cp .env.example .env                                   # GITHUB_TOKEN y, opcional, XAI_API_KEY
cp config/dashboard.example.yml config/dashboard.yml   # dueños, roster y metas (local, no se versiona)
uv run streamlit run app.py
```

Sin `GITHUB_TOKEN` arranca con datos de demostración. Para usar el token de `gh` sin
escribirlo en disco:

```bash
GITHUB_TOKEN=$(gh auth token --user <tu-cuenta>) uv run streamlit run app.py
```

Calidad: `uv run ruff check . && uv run mypy && uv run pytest`

## Páginas

| Página | Pregunta que responde |
|---|---|
| **Resumen** | ¿Cómo estamos? Semáforo general, 6 KPIs principales con tendencia y qué requiere atención. |
| **Indicadores** | Los 14 KPIs por dimensión (velocidad, calidad, riesgo, entrega), con meta y metodología. |
| **Entregas** | Qué se integró, a qué ambiente, de qué tipo y qué versiones se etiquetaron. |
| **Repositorios** | Todo el portafolio: activos, con cambios sin PR, sin actividad, salud de CI y factor bus. |
| **Equipo** | Cobertura del roster (quién no aparece en GitHub) y flujo por persona, sin ranking. |
| **Asistente** | Preguntas en lenguaje natural a Grok sobre los mismos datos. |

## KPIs

★ = aparece en el Resumen. Tendencia: ventanas móviles de 28 días, un punto por semana.
Las metas se cambian en `targets` del YAML.

| KPI | Dimensión | Meta por defecto | Cómo se calcula |
|---|---|---|---|
| Ritmo de integración ★ | Velocidad | informativo | PRs de trabajo integrados por semana (sin bots ni promociones). |
| Tiempo de ciclo ★ | Velocidad | ≤ 2,0 d (alerta ≤ 5,0 d) | Mediana de días entre abrir un PR e integrarlo. |
| Tiempo de ciclo (p85) | Velocidad | ≤ 5,0 d (alerta ≤ 10,0 d) | El 85 % de los PRs se integra en menos de este tiempo. |
| Espera de primera revisión | Velocidad | ≤ 24 h (alerta ≤ 2,0 d) | Mediana de horas hasta la primera revisión de otra persona (solo PRs que la recibieron). |
| Revisión por pares ★ | Calidad | ≥ 80 % (alerta ≥ 50 %) | % de PRs integrados que alguien distinto al autor revisó. |
| Éxito de CI ★ | Calidad | ≥ 90 % (alerta ≥ 75 %) | % de ejecuciones de GitHub Actions terminadas con éxito. |
| PRs grandes | Calidad | ≤ 20 % (alerta ≤ 35 %) | % de PRs integrados con más líneas cambiadas que el umbral configurado. |
| Proporción de correcciones | Calidad | ≤ 35 % (alerta ≤ 55 %) | Correcciones sobre (funcionalidades + correcciones) integradas. |
| PRs envejecidos ★ | Riesgo | ≤ 3 (alerta ≤ 8) | PRs abiertos al cierre del periodo con más días que el umbral de estancado. |
| Concentración de revisiones | Riesgo | ≤ 50 % (alerta ≤ 70 %) | % de las revisiones que hace la persona que más revisa. |
| Repos de una sola persona | Riesgo | ≤ 0 (alerta ≤ 2) | Repos con ≥3 PRs en 90 días donde una persona hizo ≥80 % del trabajo. |
| Cobertura del equipo ★ | Riesgo | ≥ 90 % (alerta ≥ 70 %) | % de miembros del roster con PRs o revisiones en el periodo. |
| Integraciones a rama principal | Entrega | informativo | PRs integrados en main/master (ramas de producción configuradas). |
| Versiones etiquetadas | Entrega | informativo | Tags con forma de versión (v1.2, lenguaje-v2.0…) creados en el periodo; los de respaldo no cuentan. |

Por qué estos: se inspiran en DORA (velocidad y estabilidad de la entrega) y SPACE (la
productividad no cabe en un número y no se mide persona por persona), adaptados a lo que GitHub
deja ver hoy en este equipo.

## Fuentes y sincronización

- **Descubrimiento:** todos los repos no archivados de `owners` (organizaciones o cuentas) con
  push en `lookback_days`, más `repositories` explícitos, menos `exclude`. Un repo nuevo aparece
  solo.
- **Incremental:** la primera lectura trae toda la ventana. Después, cada repo trae solo lo
  actualizado desde su última sincronización correcta (con 2 h de solape). La copia local vive en
  `.cache/snapshot.json.gz`; si se borra, se hace una lectura completa. Si un repo falla, se
  conservan sus datos y se reintenta.
- **Interpretación** (`config/dashboard.yml`): ambiente = rama destino (`main` → Producción,
  `qa` → QA, `dev` → Desarrollo; se puede ajustar por repo con `environment_overrides`). Las
  promociones entre ambientes cuentan como flujo, no como trabajo de nadie. Los bots y escáneres
  no cuentan como autores ni revisores. Solo los tags con forma de versión cuentan como
  liberación.

## Arquitectura

```
src/goes_rd_dashboard/
  domain.py          Entidades (PR, revisión, repo, ejecución de CI, tag) y enums
  settings.py        Secretos (.env) + reglas (YAML), validados con pydantic
  github_client.py   GraphQL/REST de solo lectura: descubrimiento, PRs, tags, Actions
  sync.py            Sincronización incremental y snapshot JSON en disco
  classify.py        Ambiente, tipo de cambio, persona, bot, roster, agente de IA
  analytics/         Funciones puras sobre DataFrames: dataset, entregas, equipo,
                     portafolio e indicadores (catálogo declarativo de KPIs)
  grok.py            Cliente xAI y contexto agregado para el modelo
  demo.py            Datos sintéticos deterministas
  ui/                Tema, componentes, gráficos y páginas de Streamlit
```

El análisis no depende de Streamlit y se prueba sin interfaz. Agregar un KPI es agregar una
`Indicator` al catálogo de `analytics/indicators.py`.

## Grok y privacidad

A xAI se envía un resumen agregado: indicadores, tablas por repo y persona, y títulos de PR.
Nunca se envía código. La página Asistente muestra exactamente qué se envía. Mandar datos del
equipo a un proveedor externo es una decisión de gobierno de datos que hay que validar.

## Límites conocidos

- **Contar PRs no mide valor.** Las métricas por persona son contexto, no evaluación.
- **El tablero solo ve lo que pasa por PR y lo que el token alcanza.** Los commits directos se
  señalan como "Cambios sin PR"; los repos fuera de los dueños configurados no aparecen.
- **Producción no es rastreable hoy.** Sin Deployments ni releases, "integrado en main" es solo
  una aproximación. Etiquetar cada liberación o registrar deployments en GitHub daría la
  frecuencia de despliegue real.
