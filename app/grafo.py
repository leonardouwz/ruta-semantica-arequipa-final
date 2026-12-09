"""
Carga del grafo RDF y ejecución de consultas SPARQL con RDFLib.

El grafo de la aplicación se arma así:
  1. datos/turismo_arequipa.ttl        -> ontología + individuos propios
  2. razonamiento OWL-RL (owlrl)       -> se conservan solo los TIPOS inferidos
                                          (ej. Colca es RecursoTuristico y RecursoDeAventura)
  3. alineacion/enlaces_esquema.ttl    -> correspondencias con schema.org
  4. alineacion/enlaces_wikidata.ttl   -> owl:sameAs y relaciones con Wikidata
  5. datos/cache_wikidata.ttl          -> datos descargados de Wikidata (si ya existen)
"""
from pathlib import Path

import owlrl
import pandas as pd
from rdflib import Graph, Namespace, URIRef, Literal, RDF, OWL

BASE = Path(__file__).resolve().parent.parent
DATOS = BASE / "datos" / "turismo_arequipa.ttl"
ENLACES = [BASE / "alineacion" / "enlaces_esquema.ttl", BASE / "alineacion" / "enlaces_wikidata.ttl"]
CACHE_WIKIDATA = BASE / "datos" / "cache_wikidata.ttl"
CONSULTAS = BASE / "consultas"

TUR = Namespace("https://rutasemantica-aqp.org/ontologia#")
SCHEMA = Namespace("https://schema.org/")
WD = Namespace("http://www.wikidata.org/entity/")
WDT = Namespace("http://www.wikidata.org/prop/direct/")

PREFIJOS = """PREFIX tur:    <https://rutasemantica-aqp.org/ontologia#>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:    <http://www.w3.org/2002/07/owl#>
PREFIX schema: <https://schema.org/>
PREFIX wdt:    <http://www.wikidata.org/prop/direct/>
"""


def _tipos_inferidos(g):
    """Aplica OWL-RL sobre una copia y devuelve solo los rdf:type nuevos de nuestros recursos.
    (OWL-RL también genera triples de relleno, como 'x owl:sameAs x', que no sirven aquí.)"""
    copia = Graph()
    for t in g:
        copia.add(t)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(copia)
    nuevos = set()
    for s, o in copia.subject_objects(RDF.type):
        if isinstance(s, URIRef) and str(s).startswith(str(TUR)) and str(o).startswith(str(TUR)) \
                and (s, RDF.type, o) not in g:
            nuevos.add((s, RDF.type, o))
    return nuevos


def cargar_grafo(con_wikidata=True):
    """Devuelve (grafo, resumen) listo para consultar."""
    g = Graph()
    g.parse(DATOS, format="turtle")
    propios = len(g)
    inferidos = _tipos_inferidos(g)
    for t in inferidos:
        g.add(t)
    for f in ENLACES:
        g.parse(f, format="turtle")
    externos = 0
    if con_wikidata and CACHE_WIKIDATA.exists():
        antes = len(g)
        g.parse(CACHE_WIKIDATA, format="turtle")
        externos = len(g) - antes
    for p, ns in [("tur", TUR), ("schema", SCHEMA), ("wd", WD), ("wdt", WDT), ("owl", OWL)]:
        g.bind(p, ns)
    resumen = {
        "triples_total": len(g),
        "triples_propios": propios,
        "tipos_inferidos": len(inferidos),
        "triples_wikidata": externos,
        "recursos": len(set(g.subjects(RDF.type, TUR.RecursoTuristico))),
        "enlaces_sameas": sum(1 for s, o in g.subject_objects(OWL.sameAs) if str(o).startswith(str(WD))),
    }
    return g, resumen


def consultar(g, sparql):
    """Ejecuta una consulta y devuelve un DataFrame (SELECT), un bool (ASK) o un Graph (CONSTRUCT)."""
    res = g.query(sparql)
    if res.type == "ASK":
        return res.askAnswer
    if res.type == "CONSTRUCT":
        nuevo = Graph()
        for t in res:
            nuevo.add(t)
        for p, ns in [("tur", TUR), ("schema", SCHEMA), ("wd", WD)]:
            nuevo.bind(p, ns)
        return nuevo
    columnas = [str(v) for v in res.vars]
    filas = [[_valor(x) for x in fila] for fila in res]
    return pd.DataFrame(filas, columns=columnas)


def _valor(x):
    if x is None:
        return None
    if isinstance(x, Literal):
        v = x.toPython()
        return float(v) if hasattr(v, "as_integer_ratio") and not isinstance(v, (int, bool)) else v
    return str(x)


def leer_consultas():
    """Lee las consultas de la carpeta consultas/ con su título, propósito y técnicas."""
    lista = []
    for f in sorted(CONSULTAS.glob("*.rq")):
        texto = f.read_text(encoding="utf-8")
        meta = {"archivo": f.name, "sparql": texto}
        for linea in texto.splitlines():
            for clave in ("Título", "Propósito", "Técnicas"):
                if linea.startswith(f"# {clave}:"):
                    meta[clave.lower()] = linea.split(":", 1)[1].strip()
        lista.append(meta)
    return lista


# ---------------------------------------------------------------------
# Consultas con parámetros que usa la interfaz
# ---------------------------------------------------------------------
CATEGORIAS = {"Sitio natural": "SitioNatural", "Manifestación cultural": "ManifestacionCultural",
              "Acontecimiento programado": "AcontecimientoProgramado"}


def _lit(texto):
    return '"' + str(texto).replace("\\", "\\\\").replace('"', '\\"') + '"'


def sparql_busqueda(categorias, provincia, actividad, costo_max):
    tipos = " ".join(f"tur:{CATEGORIAS[c]}" for c in categorias) or "tur:RecursoTuristico"
    f_prov = f"?p tur:nombre {_lit(provincia)} ." if provincia != "Todas" else ""
    f_act = f"?recurso tur:permiteActividad ?a . ?a tur:nombre {_lit(actividad)} ." if actividad != "Todas" else ""
    return PREFIJOS + f"""
SELECT ?recurso ?nombre ?categoria ?distrito ?provincia ?costo ?lat ?lon
WHERE {{
  VALUES ?tipo {{ {tipos} }}
  ?recurso a ?tipo ; tur:nombre ?nombre ; tur:costoEntrada ?costo ;
           tur:ubicadoEn ?d .
  ?d tur:nombre ?distrito ; tur:perteneceA ?p .
  ?p tur:nombre ?provincia .
  ?tipo rdfs:label ?categoria .
  OPTIONAL {{ ?recurso tur:latitud ?lat ; tur:longitud ?lon . }}
  {f_prov}
  {f_act}
  FILTER (?costo <= {float(costo_max)})
}}
ORDER BY ?costo ?nombre"""


def sparql_ficha(uri):
    return PREFIJOS + f"""
SELECT ?nombre ?descripcion ?categoria ?distrito ?provincia ?costo ?jerarquia ?altitud ?patrimonio ?lat ?lon
       (GROUP_CONCAT(DISTINCT ?act; separator=", ") AS ?actividades)
       (GROUP_CONCAT(DISTINCT ?int; separator=", ") AS ?intereses)
WHERE {{
  BIND(<{uri}> AS ?r)
  ?r tur:nombre ?nombre ; a ?tipo ; tur:ubicadoEn ?d .
  VALUES ?tipo {{ tur:SitioNatural tur:ManifestacionCultural tur:AcontecimientoProgramado }}
  ?tipo rdfs:label ?categoria .
  ?d tur:nombre ?distrito ; tur:perteneceA/tur:nombre ?provincia .
  OPTIONAL {{ ?r tur:descripcion ?descripcion . }}
  OPTIONAL {{ ?r tur:costoEntrada ?costo . }}
  OPTIONAL {{ ?r tur:jerarquia ?jerarquia . }}
  OPTIONAL {{ ?r tur:altitud ?altitud . }}
  OPTIONAL {{ ?r tur:esPatrimonio ?patrimonio . }}
  OPTIONAL {{ ?r tur:latitud ?lat ; tur:longitud ?lon . }}
  OPTIONAL {{ ?r tur:permiteActividad/tur:nombre ?act . }}
  OPTIONAL {{ ?r tur:relacionadoCon/tur:nombre ?int . }}
}}
GROUP BY ?nombre ?descripcion ?categoria ?distrito ?provincia ?costo ?jerarquia ?altitud ?patrimonio ?lat ?lon"""


def sparql_servicios_y_rutas(uri):
    return PREFIJOS + f"""
SELECT ?tipo ?nombre ?precio
WHERE {{
  {{ ?s tur:cercaDe <{uri}> ; tur:nombre ?nombre ; a ?c .
     VALUES ?c {{ tur:Alojamiento tur:Restaurante }}
     ?c rdfs:label ?tipo .
     OPTIONAL {{ ?s tur:precioPromedio ?precio . }} }}
  UNION
  {{ ?ruta tur:incluyeRecurso <{uri}> ; tur:nombre ?nombre .
     BIND("Ruta turística" AS ?tipo) }}
}}
ORDER BY ?tipo ?nombre"""


def sparql_enlaces_externos(uri):
    return PREFIJOS + f"""
SELECT ?relacion ?externo
WHERE {{
  VALUES ?relacion {{ owl:sameAs schema:containedInPlace rdfs:seeAlso }}
  <{uri}> ?relacion ?externo .
  FILTER (STRSTARTS(STR(?externo), "http://www.wikidata.org/entity/"))
}}"""


def sparql_wikidata_de(uri_wd):
    return PREFIJOS + f"""
SELECT ?etiqueta ?descripcion ?imagen ?coord ?elevacion ?fundacion ?articulo
       (GROUP_CONCAT(DISTINCT COALESCE(?pat, ""); separator=", ") AS ?patrimonio)
WHERE {{
  BIND(<{uri_wd}> AS ?wd)
  OPTIONAL {{ ?wd rdfs:label ?etiqueta . }}
  OPTIONAL {{ ?wd schema:description ?descripcion . }}
  OPTIONAL {{ ?wd wdt:P18 ?imagen . }}
  OPTIONAL {{ ?wd wdt:P625 ?coord . }}
  OPTIONAL {{ ?wd wdt:P2044 ?elevacion . }}
  OPTIONAL {{ ?wd wdt:P571 ?fundacion . }}
  OPTIONAL {{ ?articulo schema:about ?wd . }}
  OPTIONAL {{ ?wd wdt:P1435 ?h . ?h rdfs:label ?pat . }}
}}
GROUP BY ?etiqueta ?descripcion ?imagen ?coord ?elevacion ?fundacion ?articulo"""


def sparql_recomendacion(intereses):
    valores = " ".join(f"tur:{i}" for i in intereses)
    return PREFIJOS + f"""
SELECT ?nombre (COUNT(DISTINCT ?i) AS ?coincidencias)
       (GROUP_CONCAT(DISTINCT ?ni; separator=", ") AS ?intereses) ?costo
WHERE {{
  VALUES ?i {{ {valores} }}
  ?r tur:relacionadoCon ?i ; tur:nombre ?nombre .
  ?i tur:nombre ?ni .
  OPTIONAL {{ ?r tur:costoEntrada ?costo . }}
}}
GROUP BY ?nombre ?costo
ORDER BY DESC(?coincidencias) ?costo ?nombre"""
