"""
Pruebas automáticas del proyecto (no necesitan internet).

Las respuestas de Wikidata y Open-Meteo se SIMULAN con un JSON de ejemplo que tiene el mismo
formato que devuelven los servicios reales, para probar el procesamiento y la integración
sin depender de la conexión. Los valores del ejemplo se tomaron de las páginas de Wikidata.

Ejecutar desde la raíz del repositorio:
    python -m unittest discover -s tests -v
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import clima      # noqa: E402
import grafo      # noqa: E402
import wikidata   # noqa: E402


def _uri(q):
    return {"type": "uri", "value": f"http://www.wikidata.org/entity/{q}"}


def _lit(v, dt=None, lang=None):
    d = {"type": "literal", "value": str(v)}
    if dt:
        d["datatype"] = dt
    if lang:
        d["xml:lang"] = lang
    return d


WKT = "http://www.opengis.net/ont/geosparql#wktLiteral"
RESPUESTA_FICHAS = {"head": {"vars": []}, "results": {"bindings": [
    {"item": _uri("Q572865"), "itemLabel": _lit("Misti", lang="es"),
     "itemDescription": _lit("estratovolcán en Perú", lang="es"),
     "coord": _lit("Point(-71.41056 -16.29639)", WKT),
     "elevacion": _lit("5825", "http://www.w3.org/2001/XMLSchema#decimal"),
     "imagen": {"type": "uri", "value": "http://commons.wikimedia.org/wiki/Special:FilePath/Misti.jpg"}},
    {"item": _uri("Q5857151"), "itemLabel": _lit("Plaza de Armas de Arequipa", lang="es"),
     "coord": _lit("Point(-71.5369 -16.3988)", WKT),
     "patrimonio": _uri("Q_patrimonio_peru"), "patrimonioLabel": _lit("patrimonio cultural del Perú", lang="es")},
    {"item": _uri("Q5857151"), "itemLabel": _lit("Plaza de Armas de Arequipa", lang="es"),
     "coord": _lit("Point(-71.5369 -16.3988)", WKT),
     "imagen": {"type": "uri", "value": "http://commons.wikimedia.org/wiki/Special:FilePath/Plaza.jpg"},
     "articulo": {"type": "uri", "value": "https://es.wikipedia.org/wiki/Plaza_de_Armas_de_Arequipa"}},
]}}


class Respuesta:
    def __init__(self, datos):
        self._datos = datos

    def raise_for_status(self):
        pass

    def json(self):
        return self._datos


class PruebasGrafo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g, cls.resumen = grafo.cargar_grafo(con_wikidata=False)

    def test_carga_y_recursos(self):
        self.assertGreater(self.resumen["triples_propios"], 400)
        self.assertEqual(self.resumen["recursos"], 11)
        self.assertEqual(self.resumen["enlaces_sameas"], 7)

    def test_razonamiento_clase_definida(self):
        df = grafo.consultar(self.g, grafo.PREFIJOS + "SELECT ?r WHERE { ?r a tur:RecursoDeAventura }")
        self.assertEqual(sorted(x.rsplit("#")[-1] for x in df["r"]), ["CanonDelColca", "VolcanMisti"])

    def test_todas_las_consultas_rq(self):
        consultas = grafo.leer_consultas()
        self.assertGreaterEqual(len(consultas), 4)
        for c in consultas:
            with self.subTest(c["archivo"]):
                grafo.consultar(self.g, c["sparql"])          # no debe lanzar error
                self.assertIn("título", c)

    def test_ask_y_construct(self):
        porArchivo = {c["archivo"]: c["sparql"] for c in grafo.leer_consultas()}
        self.assertTrue(grafo.consultar(self.g, porArchivo["q5_ask.rq"]))
        nuevo = grafo.consultar(self.g, porArchivo["q6_construct_schema.rq"])
        self.assertGreater(len(nuevo), 0)

    def test_busqueda_con_filtros(self):
        df = grafo.consultar(self.g, grafo.sparql_busqueda(["Sitio natural"], "Caylloma", "Todas", 100))
        self.assertEqual(set(df["nombre"]), {"Cañón del Colca", "Mirador Cruz del Cóndor", "Baños termales La Calera"})

    def test_recomendacion(self):
        df = grafo.consultar(self.g, grafo.sparql_recomendacion(["Aventura", "Naturaleza"]))
        self.assertEqual(df.iloc[0]["coincidencias"], 2)


class PruebasWikidata(unittest.TestCase):
    def test_procesar_y_convertir_a_rdf(self):
        fichas = wikidata.procesar_fichas(RESPUESTA_FICHAS["results"]["bindings"])
        self.assertEqual(fichas["Q572865"]["elevacion"], 5825.0)
        self.assertEqual(len(fichas["Q5857151"]["imagenes"]), 1)          # filas repetidas se agrupan
        self.assertAlmostEqual(fichas["Q572865"]["coord"][0], -16.29639)  # (lat, lon)
        g = wikidata.a_rdf(fichas)
        self.assertGreater(len(g), 8)

    def test_integracion_con_datos_propios(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.ttl"
            g_base, _ = grafo.cargar_grafo(con_wikidata=False)
            with mock.patch("wikidata.requests.get", return_value=Respuesta(RESPUESTA_FICHAS)) as get:
                fichas, externo, sparql = wikidata.actualizar_cache(g_base, cache)
            self.assertIn("VALUES ?item", sparql)
            self.assertIn("wd:Q572865", get.call_args.kwargs["params"]["query"])
            self.assertTrue(cache.exists())
            g_base.parse(cache, format="turtle")
            integrada = {c["archivo"]: c["sparql"] for c in grafo.leer_consultas()}["q8_integrada_wikidata.rq"]
            df = grafo.consultar(g_base, integrada).dropna(subset=["nombre"])
            misti = df[df["nombre"] == "Volcán Misti"].iloc[0]
            self.assertEqual(float(misti["altitudPropia"]), 5822)
            self.assertEqual(float(misti["elevacionWikidata"]), 5825)

    def test_verificacion_de_enlace_por_distancia(self):
        # La Plaza de Armas propia y la de Wikidata están a menos de 100 m
        self.assertLess(wikidata.distancia_km(-16.3989, -71.5370, -16.3988, -71.5369), 0.1)

    def test_error_de_conexion(self):
        with mock.patch("wikidata.requests.get", side_effect=wikidata.requests.ConnectionError("sin red")):
            with self.assertRaises(wikidata.ErrorWikidata):
                wikidata.ejecutar("ASK {}")


class PruebasClima(unittest.TestCase):
    def test_clima_actual(self):
        datos = {"current_units": {"temperature_2m": "°C"},
                 "current": {"time": "2026-12-10T10:00", "temperature_2m": 18.4, "apparent_temperature": 17.0,
                             "weather_code": 2, "wind_speed_10m": 9.1}}
        with mock.patch("clima.requests.get", return_value=Respuesta(datos)):
            c = clima.clima_actual(-16.39, -71.53)
        self.assertEqual(c["estado"], "Parcialmente nublado")
        self.assertEqual(c["temperatura"], 18.4)


if __name__ == "__main__":
    unittest.main()
