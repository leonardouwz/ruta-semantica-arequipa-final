# Ruta Semántica Arequipa — Proyecto Final

Aplicación de **Web Semántica** que representa, consulta e integra información turística de la
región Arequipa (Perú) usando una ontología OWL, datos RDF, consultas SPARQL y datos externos de
**Wikidata** (endpoint SPARQL) y **Open-Meteo** (API REST).

Curso **Web Semántica y Ontologías** · Universidad La Salle · 2026-VIII

**Integrantes:**
- Lozano Vega Nicolle Andrea
- Pachari Gomez Leonardo Raphael
- Saico Ccahuana Katherine Naomi

> Este repositorio es exclusivo del examen final. Los avances del proyecto (diseño inicial y
> Avance 2: diseño semántico y enlaces RDF) están en
> [leonardouwz/ruta-semantica-arequipa](https://github.com/leonardouwz/ruta-semantica-arequipa).

---

## ¿Qué problema resuelve?

La información turística de Arequipa está repartida en fuentes que no se relacionan entre sí.
La aplicación une en un solo grafo los recursos turísticos, su ubicación, actividades, servicios
cercanos, rutas e intereses, y los enlaza con Wikidata para completar cada ficha con datos
externos (imagen, elevación, declaración de patrimonio, artículo de Wikipedia).

## Estructura

| Carpeta / archivo | Contenido |
|---|---|
| `ontologia/turismo_arequipa.owl` | Ontología completa (clases, propiedades, restricciones, individuos y enlaces) para abrir en **Protégé** |
| `datos/turismo_arequipa.ttl` | Ontología y datos propios en **Turtle** |
| `datos/cache_wikidata.ttl` | Datos descargados de Wikidata (se crea/actualiza desde la aplicación) |
| `alineacion/enlaces_esquema.ttl` | Alineación con **schema.org** (`owl:equivalentClass`, `owl:equivalentProperty`, `rdfs:subClassOf`) |
| `alineacion/enlaces_wikidata.ttl` | Vinculación con **Wikidata** (`owl:sameAs`, `schema:containedInPlace`, `rdfs:seeAlso`) |
| `consultas/*.rq` | Las 8 consultas SPARQL del proyecto (SELECT, FILTER, OPTIONAL, GROUP BY, ASK, CONSTRUCT) |
| `app/app.py` | Interfaz web en **Streamlit** |
| `app/grafo.py` | Carga del grafo, razonamiento OWL-RL y consultas con **RDFLib** |
| `app/wikidata.py` | Cliente del endpoint SPARQL de Wikidata y conversión de la respuesta JSON a RDF |
| `app/clima.py` | Cliente de la API REST de Open-Meteo |
| `tests/test_proyecto.py` | Pruebas automáticas (simulan las respuestas externas, no necesitan internet) |

## Cómo ejecutar

Requisitos: **Python 3.10 o superior** y conexión a internet (para Wikidata y Open-Meteo).

```bash
git clone https://github.com/leonardouwz/ruta-semantica-arequipa-final.git
cd ruta-semantica-arequipa-final

python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/Mac: source .venv/bin/activate

pip install -r requirements.txt
streamlit run app/app.py
```

Se abre en el navegador en `http://localhost:8501`. En la barra lateral, presiona
**“Actualizar datos desde Wikidata”** para descargar los datos externos (quedan guardados en
`datos/cache_wikidata.ttl`, así la aplicación también funciona sin conexión después).

### Pruebas

```bash
python -m unittest discover -s tests -v
```

### Ontología en Protégé

Abrir `ontologia/turismo_arequipa.owl` y ejecutar **Reasoner → HermiT → Start reasoner**.
La ontología es consistente y el razonador clasifica `CanonDelColca` y `VolcanMisti` en la clase
definida `RecursoDeAventura`.

## Fuentes externas

| Fuente | Tipo | Uso | Clave |
|---|---|---|---|
| Wikidata — `https://query.wikidata.org/sparql` | Endpoint SPARQL | Datos de los recursos enlazados con `owl:sameAs`; patrimonio cercano (`wikibase:around`) | No requiere |
| Open-Meteo — `https://api.open-meteo.com/v1/forecast` | API REST (JSON) | Clima actual en las coordenadas de cada recurso | No requiere |

Ninguna fuente necesita clave de acceso, por lo que el repositorio no contiene credenciales.

## Notas sobre los datos

Los recursos turísticos y los identificadores de Wikidata son reales. Los costos de entrada,
precios y algunas coordenadas son **valores referenciales**; los nombres de hoteles y restaurantes
son genéricos (“dato de prueba”).
