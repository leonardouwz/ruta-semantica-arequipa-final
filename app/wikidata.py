"""
Fuente externa: endpoint SPARQL público de Wikidata (https://query.wikidata.org/sparql).

Qué hace este módulo:
  1. Toma los ítems de Wikidata enlazados con owl:sameAs en alineacion/enlaces_wikidata.ttl.
  2. Envía UNA consulta SPARQL (petición HTTP GET) con todos esos ítems.
  3. Procesa la respuesta JSON (formato estándar SPARQL 1.1 Query Results JSON).
  4. Convierte los resultados a triples RDF y los guarda en datos/cache_wikidata.ttl,
     para unirlos con nuestro grafo y consultarlos con SPARQL junto a los datos propios.
  5. Busca recursos patrimoniales de Wikidata cerca de un punto (servicio wikibase:around),
     para sugerir lugares que aún no están en nuestra ontología.

No requiere clave de acceso. Wikidata pide identificar al cliente con un User-Agent.
"""
import math
import re
from datetime import datetime, timezone

import requests
from rdflib import Graph, Literal, Namespace, URIRef, RDFS, XSD, OWL

ENDPOINT = "https://query.wikidata.org/sparql"
CABECERAS = {
    "User-Agent": "RutaSemanticaArequipa/1.0 (proyecto universitario; https://github.com/leonardouwz/ruta-semantica-arequipa-final)",
    "Accept": "application/sparql-results+json",
}
WD = Namespace("http://www.wikidata.org/entity/")
WDT = Namespace("http://www.wikidata.org/prop/direct/")
SCHEMA = Namespace("https://schema.org/")
GEO = Namespace("http://www.opengis.net/ont/geosparql#")
TUR = Namespace("https://rutasemantica-aqp.org/ontologia#")


class ErrorWikidata(Exception):
    """Error al consultar el endpoint (sin conexión, tiempo agotado o respuesta inválida)."""


def ejecutar(sparql, timeout=40):
    """Envía la consulta al endpoint y devuelve la lista de 'bindings' del JSON."""
    try:
        r = requests.get(ENDPOINT, params={"query": sparql, "format": "json"}, headers=CABECERAS, timeout=timeout)
        r.raise_for_status()
        return r.json()["results"]["bindings"]
    except requests.RequestException as e:
        raise ErrorWikidata(f"No se pudo consultar Wikidata: {e}") from e
    except (ValueError, KeyError) as e:
        raise ErrorWikidata("Wikidata devolvió una respuesta que no es JSON SPARQL válido.") from e


def consulta_fichas(qids):
    """Consulta SPARQL que se envía a Wikidata para traer los datos de nuestros recursos."""
    valores = " ".join(f"wd:{q}" for q in qids)
    return f"""PREFIX wd:       <http://www.wikidata.org/entity/>
PREFIX wdt:      <http://www.wikidata.org/prop/direct/>
PREFIX schema:   <http://schema.org/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd:       <http://www.bigdata.com/rdf#>

SELECT ?item ?itemLabel ?itemDescription ?imagen ?coord ?elevacion ?fundacion
       ?patrimonio ?patrimonioLabel ?articulo
WHERE {{
  VALUES ?item {{ {valores} }}
  OPTIONAL {{ ?item wdt:P18 ?imagen . }}          # imagen
  OPTIONAL {{ ?item wdt:P625 ?coord . }}          # coordenadas
  OPTIONAL {{ ?item wdt:P2044 ?elevacion . }}     # altitud (m s. n. m.)
  OPTIONAL {{ ?item wdt:P571 ?fundacion . }}      # fecha de fundación o inicio
  OPTIONAL {{ ?item wdt:P1435 ?patrimonio . }}    # declaración de patrimonio
  OPTIONAL {{ ?articulo schema:about ?item ;
                       schema:isPartOf <https://es.wikipedia.org/> . }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
}}"""


def consulta_cercanos(lat, lon, radio_km):
    """Consulta SPARQL: ítems con declaración de patrimonio a menos de radio_km del punto."""
    return f"""PREFIX wdt:      <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX bd:       <http://www.bigdata.com/rdf#>
PREFIX geo:      <http://www.opengis.net/ont/geosparql#>

SELECT ?item ?itemLabel ?itemDescription ?distancia ?coord
WHERE {{
  SERVICE wikibase:around {{
    ?item wdt:P625 ?coord .
    bd:serviceParam wikibase:center "Point({lon} {lat})"^^geo:wktLiteral .
    bd:serviceParam wikibase:radius "{radio_km}" .
    bd:serviceParam wikibase:distance ?distancia .
  }}
  ?item wdt:P1435 ?patrimonio .
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
}}
ORDER BY ?distancia
LIMIT 25"""


def _v(fila, campo):
    return fila.get(campo, {}).get("value")


def procesar_fichas(bindings):
    """Agrupa las filas por ítem (un ítem puede venir en varias filas si tiene varias imágenes
    o patrimonios) y devuelve un diccionario {qid: datos}."""
    fichas = {}
    for fila in bindings:
        qid = _v(fila, "item").rsplit("/", 1)[-1]
        f = fichas.setdefault(qid, {"qid": qid, "etiqueta": _v(fila, "itemLabel"),
                                    "descripcion": _v(fila, "itemDescription"), "imagenes": [],
                                    "coord": None, "elevacion": None, "fundacion": None,
                                    "patrimonio": {}, "articulo": None})
        if _v(fila, "imagen") and _v(fila, "imagen") not in f["imagenes"]:
            f["imagenes"].append(_v(fila, "imagen"))
        if _v(fila, "coord") and not f["coord"]:
            f["coord"] = leer_punto(_v(fila, "coord"))
        if _v(fila, "elevacion") and f["elevacion"] is None:
            f["elevacion"] = float(_v(fila, "elevacion"))
        if _v(fila, "fundacion") and not f["fundacion"]:
            f["fundacion"] = _v(fila, "fundacion")
        if _v(fila, "patrimonio"):
            f["patrimonio"][_v(fila, "patrimonio")] = _v(fila, "patrimonioLabel")
        if _v(fila, "articulo") and not f["articulo"]:
            f["articulo"] = _v(fila, "articulo")
    return fichas


def a_rdf(fichas):
    """Convierte las fichas a triples RDF con el vocabulario de Wikidata y schema.org."""
    g = Graph()
    for p, ns in [("wd", WD), ("wdt", WDT), ("schema", SCHEMA), ("geo", GEO)]:
        g.bind(p, ns)
    for qid, f in fichas.items():
        item = WD[qid]
        if f["etiqueta"]:
            g.add((item, RDFS.label, Literal(f["etiqueta"], lang="es")))
        if f["descripcion"]:
            g.add((item, SCHEMA.description, Literal(f["descripcion"], lang="es")))
        for img in f["imagenes"]:
            g.add((item, WDT.P18, URIRef(img)))
        if f["coord"]:
            lon, lat = f["coord"][1], f["coord"][0]
            g.add((item, WDT.P625, Literal(f"Point({lon} {lat})", datatype=GEO.wktLiteral)))
        if f["elevacion"] is not None:
            v = f["elevacion"]
            g.add((item, WDT.P2044, Literal(str(int(v)) if v.is_integer() else str(v), datatype=XSD.decimal)))
        if f["fundacion"]:
            g.add((item, WDT.P571, Literal(f["fundacion"], datatype=XSD.dateTime)))
        for uri, etiqueta in f["patrimonio"].items():
            g.add((item, WDT.P1435, URIRef(uri)))
            if etiqueta:
                g.add((URIRef(uri), RDFS.label, Literal(etiqueta, lang="es")))
        if f["articulo"]:
            g.add((URIRef(f["articulo"]), SCHEMA.about, item))
    return g


def qids_enlazados(grafo):
    """QIDs que nuestro grafo enlaza con owl:sameAs."""
    return sorted({str(o).rsplit("/", 1)[-1] for o in grafo.objects(None, OWL.sameAs) if str(o).startswith(str(WD))})


def actualizar_cache(grafo, ruta_cache):
    """Consulta Wikidata, guarda el resultado como Turtle y devuelve (fichas, grafo_externo, consulta)."""
    qids = qids_enlazados(grafo)
    sparql = consulta_fichas(qids)
    fichas = procesar_fichas(ejecutar(sparql))
    externo = a_rdf(fichas)
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    encabezado = f"# Datos descargados del endpoint SPARQL de Wikidata ({ENDPOINT}) el {fecha}.\n" \
                 f"# Generado automáticamente por app/wikidata.py. Licencia de los datos: CC0.\n"
    ruta_cache.write_text(encabezado + externo.serialize(format="turtle"), encoding="utf-8")
    return fichas, externo, sparql


def recursos_cercanos(lat, lon, radio_km=1.0):
    filas = ejecutar(consulta_cercanos(lat, lon, radio_km))
    return [{"qid": _v(f, "item").rsplit("/", 1)[-1], "nombre": _v(f, "itemLabel"),
             "descripcion": _v(f, "itemDescription"),
             "distancia_km": round(float(_v(f, "distancia")), 2)} for f in filas]


# ---------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------
def leer_punto(wkt):
    """'Point(-71.53 -16.39)' -> (lat, lon)"""
    m = re.search(r"Point\(\s*(-?[\d.]+)\s+(-?[\d.]+)\s*\)", str(wkt))
    return (float(m.group(2)), float(m.group(1))) if m else None


def distancia_km(lat1, lon1, lat2, lon2):
    """Distancia entre dos coordenadas (fórmula de Haversine)."""
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + \
        math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def miniatura(url_imagen, ancho=640):
    """Las imágenes de Wikidata apuntan a Special:FilePath; se pide una versión reducida."""
    if not url_imagen:
        return None
    url = url_imagen.replace("http://", "https://")
    return f"{url}?width={ancho}"
