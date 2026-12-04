# Tablero de avance I+D (GOES)

Tablero ejecutivo en Streamlit que muestra el avance del equipo de Investigación y Desarrollo
del Gobierno de El Salvador a partir de sus pull requests de GitHub. Incluye un asistente
opcional con Grok (xAI).

## Uso

```bash
uv sync
cp .env.example .env                                   # GITHUB_TOKEN y, opcional, XAI_API_KEY
cp config/dashboard.example.yml config/dashboard.yml   # repos reales (archivo local, no se versiona)
uv run streamlit run app.py
```

Sin `GITHUB_TOKEN` arranca con datos de demostración (personas ficticias). Para usar el token
de `gh` sin escribirlo en disco:

```bash
GITHUB_TOKEN=$(gh auth token --user <tu-cuenta>) uv run streamlit run app.py
```

Calidad: `uv run ruff check . && uv run mypy && uv run pytest`

## Páginas

| Página | Pregunta que responde |
|---|---|
| **Resumen** | ¿Cuánto entregamos, qué tan rápido, con qué calidad de revisión y qué está trabado? |
| **Entregas** | ¿Qué se integró, a qué ambiente (prod / QA / dev / rama de trabajo) y de qué tipo? |
| **Equipo** | ¿Cómo fluye el trabajo de cada persona? Sirve de contexto para conversaciones 1:1. |
| **Asistente** | Preguntas en lenguaje natural a Grok sobre los mismos datos. |

## Cómo se interpretan los datos (`config/dashboard.yml`)

Plantilla: `config/dashboard.example.yml`.


- **Ambiente** = rama destino del PR: `main`/`master` → Producción, `qa` → QA, `dev` → Desarrollo.
  Cualquier otra rama es una "rama de trabajo" (un PR apilado sobre otro).
- **Promoción** = PR de una rama de ambiente a otra (`dev → qa`, `qa → main`). Cuenta para el
  flujo hacia producción, pero **no** como trabajo de una persona.
- **Tipo de cambio**, en este orden: etiquetas de GitHub, prefijo de la rama (`feat/`, `fix/`…)
  o título convencional (`fix(api): …`).
- **Bots**: Dependabot, escáneres como Wiz, etc. No cuentan como autores ni como revisores.
- **Revisión de pares**: una revisión de alguien distinto al autor.

## Definición de métricas

| Métrica | Definición |
|---|---|
| Integrados | PRs integrados en el periodo, sin bots ni promociones |
| A producción | PRs integrados en una rama de producción (incluye promociones) |
| Tiempo de ciclo | Mediana de horas entre abrir e integrar |
| Primera revisión | Mediana de horas hasta la primera revisión de otra persona |
| Revisados por pares | % de PRs integrados que alguien distinto al autor revisó |
| Estancado | PR abierto más de `stale_after_days` días |

Cada cifra se compara con el periodo anterior de igual duración.

## Arquitectura

```
src/goes_rd_dashboard/
  domain.py         PullRequest, Review y enums (sin dependencias)
  settings.py       Secretos (.env) + reglas del tablero (YAML), validados con pydantic
  github_client.py  GraphQL paginado, reintentos, varios repos en paralelo; un repo que falla no tumba el tablero
  classify.py       Ambiente, tipo, persona, bot y si lo hizo un agente de IA
  metrics.py        Funciones puras sobre DataFrames (probadas)
  grok.py           Cliente xAI (SDK de OpenAI) y contexto agregado para el modelo
  demo.py           Datos sintéticos deterministas
  ui/               Tema, gráficos Plotly, tablas y páginas de Streamlit
```

La lógica no depende de Streamlit: `metrics`, `classify` y `grok` se prueban sin interfaz.

## Grok y privacidad

A xAI se envía un resumen agregado: cifras, nombres de repositorios y personas, y títulos de PR.
Nunca se envía código. La página Asistente muestra exactamente qué se envía. Mandar datos del
equipo GOES a un proveedor externo es una decisión de gobierno de datos que hay que validar.

## Límites conocidos

- Contar PRs no mide valor: un PR de arquitectura vale lo mismo que uno de una línea. Las
  métricas individuales son contexto, no evaluación.
- Solo ve lo que pasa por PR. Los commits directos a una rama y el trabajo fuera de GitHub
  (diseño, investigación, reuniones) no aparecen.
- No incluye despliegues reales (GitHub Actions o Cloud Run). "A producción" significa
  "integrado en main", no "desplegado".
