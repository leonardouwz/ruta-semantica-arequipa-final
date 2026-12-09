"""
Ruta Semántica Arequipa — aplicación web (Streamlit)

Ejecutar desde la raíz del repositorio:
    streamlit run app/app.py
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clima      # noqa: E402
import grafo      # noqa: E402
import wikidata   # noqa: E402

st.set_page_config(page_title="Ruta Semántica Arequipa", page_icon="🗺️", layout="wide")


@st.cache_resource(show_spinner="Cargando ontología, datos RDF y enlaces…")
def obtener_grafo():
    return grafo.cargar_grafo()


g, resumen = obtener_grafo()


def df_de(sparql):
    """Ejecuta una consulta SELECT y quita filas vacías (RDFLib devuelve una fila vacía
    cuando una agregación no encuentra resultados)."""
    df = grafo.consultar(g, sparql)
    return df.dropna(how="all") if isinstance(df, pd.DataFrame) else df


def ver_sparql(sparql, titulo="Ver la consulta SPARQL ejecutada"):
    with st.expander(titulo):
        st.code(sparql.strip(), language="sparql")


def lista_recursos():
    df = df_de(grafo.PREFIJOS + """SELECT ?r ?nombre WHERE { ?r a tur:RecursoTuristico ; tur:nombre ?nombre } ORDER BY ?nombre""")
    return dict(zip(df["nombre"], df["r"]))


# ---------------------------------------------------------------------
# Barra lateral
# ---------------------------------------------------------------------
with st.sidebar:
    st.title("🗺️ Ruta Semántica Arequipa")
    st.caption("Proyecto final · Web Semántica y Ontologías · Universidad La Salle")
    st.subheader("Grafo cargado")
    c1, c2 = st.columns(2)
    c1.metric("Triples", resumen["triples_total"])
    c2.metric("Recursos", resumen["recursos"])
    c1.metric("Tipos inferidos", resumen["tipos_inferidos"])
    c2.metric("Enlaces sameAs", resumen["enlaces_sameas"])
    st.metric("Triples de Wikidata", resumen["triples_wikidata"])

    st.subheader("Fuente externa")
    st.write("Endpoint SPARQL de **Wikidata** y API REST de **Open-Meteo**.")
    if st.button("🔄 Actualizar datos desde Wikidata", use_container_width=True):
        try:
            with st.spinner("Consultando el endpoint SPARQL de Wikidata…"):
                fichas, externo, consulta = wikidata.actualizar_cache(g, grafo.CACHE_WIKIDATA)
            st.session_state["ultima_consulta_wd"] = consulta
            st.session_state["ultimo_externo"] = externo.serialize(format="turtle")
            st.session_state["mensaje_wd"] = (f"Se descargaron {len(fichas)} ítems ({len(externo)} triples) "
                                              "y se guardaron en datos/cache_wikidata.ttl")
            obtener_grafo.clear()
            st.rerun()
        except wikidata.ErrorWikidata as e:
            st.error(f"{e}\n\nRevisa tu conexión a internet e inténtalo otra vez.")
    if "mensaje_wd" in st.session_state:
        st.success(st.session_state["mensaje_wd"])
    if resumen["triples_wikidata"] == 0:
        st.info("Aún no hay datos de Wikidata. Presiona el botón para descargarlos.")

# ---------------------------------------------------------------------
# Pestañas
# ---------------------------------------------------------------------
t_explorar, t_ficha, t_recom, t_consultas, t_integracion = st.tabs(
    ["🔎 Explorar recursos", "📍 Ficha integrada", "⭐ Recomendación", "🧪 Consultas SPARQL", "🌐 Wikidata y enlaces"])

# ---------- 1. Explorar ----------
with t_explorar:
    st.header("Explorar recursos turísticos")
    st.write("Filtra los recursos por categoría, provincia, actividad y costo. Cada búsqueda arma y ejecuta una consulta SPARQL sobre el grafo RDF.")
    actividades = ["Todas"] + list(df_de(grafo.PREFIJOS + "SELECT ?n WHERE { ?a a tur:Actividad ; tur:nombre ?n } ORDER BY ?n")["n"])
    provincias = ["Todas"] + list(df_de(grafo.PREFIJOS + "SELECT ?n WHERE { ?p a tur:Provincia ; tur:nombre ?n } ORDER BY ?n")["n"])
    f1, f2, f3, f4 = st.columns(4)
    categorias = f1.multiselect("Categoría", list(grafo.CATEGORIAS), default=list(grafo.CATEGORIAS))
    provincia = f2.selectbox("Provincia", provincias)
    actividad = f3.selectbox("Actividad", actividades)
    costo_max = f4.slider("Costo máximo de entrada (S/)", 0, 100, 100, step=5)

    sparql = grafo.sparql_busqueda(categorias, provincia, actividad, costo_max)
    res = df_de(sparql)
    st.write(f"**{len(res)} recursos encontrados**")
    if len(res):
        st.dataframe(res[["nombre", "categoria", "distrito", "provincia", "costo"]].rename(columns={
            "nombre": "Recurso", "categoria": "Categoría", "distrito": "Distrito", "provincia": "Provincia", "costo": "Costo (S/)"}),
            hide_index=True, use_container_width=True)
        mapa = res.dropna(subset=["lat", "lon"]).rename(columns={"lat": "latitude", "lon": "longitude"})
        st.map(mapa[["latitude", "longitude"]], size=300)
    ver_sparql(sparql)

# ---------- 2. Ficha integrada ----------
with t_ficha:
    st.header("Ficha integrada del recurso")
    st.write("Une los **datos propios** (ontología + RDF) con los **datos externos** de Wikidata (endpoint SPARQL) y Open-Meteo (API REST).")
    recursos = lista_recursos()
    nombre = st.selectbox("Recurso", list(recursos), index=list(recursos).index("Volcán Misti"))
    uri = recursos[nombre]
    izq, der = st.columns(2)

    with izq:
        st.subheader("📘 Datos propios (RDF)")
        sp_ficha = grafo.sparql_ficha(uri)
        f = df_de(sp_ficha).iloc[0]
        st.markdown(f"**{f['nombre']}** · {f['categoria']}")
        if f["descripcion"]:
            st.write(f["descripcion"])
        datos = {
            "Ubicación": f"{f['distrito']}, provincia {f['provincia']}",
            "Costo de entrada": f"S/ {f['costo']:.2f}" if pd.notna(f["costo"]) else "—",
            "Jerarquía (MINCETUR)": f["jerarquia"] if pd.notna(f["jerarquia"]) else "—",
            "Altitud": f"{int(f['altitud'])} m s. n. m." if pd.notna(f["altitud"]) else "—",
            "Patrimonio": ("Sí" if f["patrimonio"] else "No") if pd.notna(f["patrimonio"]) else "—",
            "Actividades": f["actividades"] or "—",
            "Intereses": f["intereses"] or "—",
        }
        st.table(pd.DataFrame([(k, str(v)) for k, v in datos.items()], columns=["Dato", "Valor"]).set_index("Dato"))
        cerca = df_de(grafo.sparql_servicios_y_rutas(uri))
        if len(cerca):
            st.markdown("**Servicios cercanos y rutas que lo incluyen**")
            st.dataframe(cerca.astype(object).where(cerca.notna(), "—").rename(columns={"tipo": "Tipo", "nombre": "Nombre", "precio": "Precio prom. (S/)"}),
                         hide_index=True, use_container_width=True)
        ver_sparql(sp_ficha)

    with der:
        st.subheader("🌐 Datos externos")
        enlaces = df_de(grafo.sparql_enlaces_externos(uri))
        same = [e for r, e in zip(enlaces.get("relacion", []), enlaces.get("externo", [])) if r.endswith("sameAs")]
        otros = [(r, e) for r, e in zip(enlaces.get("relacion", []), enlaces.get("externo", [])) if not r.endswith("sameAs")]
        if same:
            wd_uri = same[0]
            st.markdown(f"Enlace **owl:sameAs** → [{wd_uri.rsplit('/', 1)[-1]}]({wd_uri.replace('/entity/', '/wiki/')})")
            ext = df_de(grafo.sparql_wikidata_de(wd_uri))
            if len(ext) and pd.notna(ext.iloc[0]["etiqueta"]):
                e = ext.iloc[0]
                if e["imagen"]:
                    st.image(wikidata.miniatura(e["imagen"]), caption="Imagen de Wikimedia Commons (vía Wikidata)")
                st.markdown(f"**{e['etiqueta']}** — {e['descripcion'] or ''}")
                comparacion = []
                if pd.notna(f["altitud"]) or pd.notna(e["elevacion"]):
                    comparacion.append(["Altitud (m)", f["altitud"] if pd.notna(f["altitud"]) else "—",
                                        e["elevacion"] if pd.notna(e["elevacion"]) else "—"])
                punto = wikidata.leer_punto(e["coord"]) if e["coord"] else None
                if punto and pd.notna(f["lat"]):
                    d = wikidata.distancia_km(f["lat"], f["lon"], *punto)
                    comparacion.append(["Coordenadas", f"{f['lat']:.4f}, {f['lon']:.4f}", f"{punto[0]:.4f}, {punto[1]:.4f}"])
                    comparacion.append(["Distancia entre ambos puntos", "", f"{d:.2f} km"])
                if e["patrimonio"]:
                    comparacion.append(["Patrimonio", "Sí" if f["patrimonio"] else "—", e["patrimonio"]])
                if comparacion:
                    st.markdown("**Comparación: dato propio vs. Wikidata**")
                    st.dataframe(pd.DataFrame(comparacion, columns=["Dato", "Propio", "Wikidata"]).astype(str),
                                 hide_index=True, use_container_width=True)
                if e["articulo"]:
                    st.markdown(f"📖 [Artículo en Wikipedia]({e['articulo']})")
                ver_sparql(grafo.sparql_wikidata_de(wd_uri), "Ver la consulta SPARQL integrada (grafo propio + Wikidata)")
            else:
                st.info("Este recurso está enlazado, pero todavía no se descargaron sus datos. Usa **Actualizar datos desde Wikidata** en la barra lateral.")
        else:
            st.info("Este recurso no tiene un ítem equivalente (owl:sameAs) en Wikidata.")
        for rel, ext_uri in otros:
            etiqueta = "forma parte de" if rel.endswith("containedInPlace") else "ver también"
            st.markdown(f"• Relación *{etiqueta}* (`{rel.rsplit('/', 1)[-1].rsplit('#', 1)[-1]}`) → "
                        f"[{ext_uri.rsplit('/', 1)[-1]}]({ext_uri.replace('/entity/', '/wiki/')})")

        st.markdown("---")
        if pd.notna(f["lat"]):
            if st.button("🌤️ Consultar clima actual (Open-Meteo)"):
                try:
                    c = clima.clima_actual(f["lat"], f["lon"])
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Temperatura", f"{c['temperatura']} °C", help=f"Sensación térmica {c['sensacion']} °C")
                    m2.metric("Estado", c["estado"])
                    m3.metric("Viento", f"{c['viento']} km/h")
                    st.caption(f"Datos de Open-Meteo para {f['lat']}, {f['lon']} · hora local {c['hora']}")
                except Exception as e:  # noqa: BLE001
                    st.error(f"No se pudo consultar Open-Meteo: {e}")
            if st.button("🏛️ Buscar patrimonio cercano en Wikidata (1 km)"):
                try:
                    with st.spinner("Consultando wikibase:around…"):
                        cercanos = wikidata.recursos_cercanos(f["lat"], f["lon"], 1.0)
                    enlazados = set(wikidata.qids_enlazados(g))
                    tabla = pd.DataFrame(cercanos)
                    if len(tabla):
                        tabla["¿Ya está en nuestra ontología?"] = tabla["qid"].map(lambda q: "Sí (owl:sameAs)" if q in enlazados else "No — candidato a agregar")
                        st.dataframe(tabla, hide_index=True, use_container_width=True)
                    else:
                        st.info("Wikidata no tiene lugares con declaración de patrimonio a menos de 1 km.")
                    ver_sparql(wikidata.consulta_cercanos(f["lat"], f["lon"], 1.0), "Ver la consulta enviada a Wikidata")
                except wikidata.ErrorWikidata as e:
                    st.error(str(e))

# ---------- 3. Recomendación ----------
with t_recom:
    st.header("Recomendación según tus intereses")
    intereses = df_de(grafo.PREFIJOS + "SELECT ?i ?n WHERE { ?i a tur:Interes ; tur:nombre ?n } ORDER BY ?n")
    mapa_int = dict(zip(intereses["n"], [u.rsplit("#", 1)[-1] for u in intereses["i"]]))
    elegidos = st.multiselect("¿Qué te interesa?", list(mapa_int), default=["Historia", "Arquitectura"])
    if elegidos:
        sp = grafo.sparql_recomendacion([mapa_int[x] for x in elegidos])
        rec = df_de(sp)
        st.dataframe(rec.rename(columns={"nombre": "Recurso", "coincidencias": "Intereses en común",
                                         "intereses": "Coincide con", "costo": "Costo (S/)"}),
                     hide_index=True, use_container_width=True)
        ver_sparql(sp)
    st.subheader("Clasificados por el razonador")
    st.write("La clase **RecursoDeAventura** está definida en la ontología (`RecursoTuristico and relacionadoCon value Aventura`). "
             "Ningún recurso se registró en ella: el razonador OWL-RL los clasifica al cargar el grafo.")
    sp_av = grafo.PREFIJOS + "SELECT ?nombre WHERE { ?r a tur:RecursoDeAventura ; tur:nombre ?nombre } ORDER BY ?nombre"
    st.dataframe(df_de(sp_av), hide_index=True)
    ver_sparql(sp_av)

# ---------- 4. Consultas ----------
with t_consultas:
    st.header("Consultas SPARQL del proyecto")
    st.write("Las consultas están en la carpeta `consultas/` del repositorio. Elige una y ejecútala sobre el grafo.")
    consultas = grafo.leer_consultas()
    elegida = st.selectbox("Consulta", consultas, format_func=lambda c: f"{c['archivo']} — {c.get('título', '')}")
    st.markdown(f"**Propósito:** {elegida.get('propósito', '')}")
    st.markdown(f"**Técnicas:** {elegida.get('técnicas', '')}")
    st.code(elegida["sparql"], language="sparql")
    if st.button("▶️ Ejecutar consulta", type="primary"):
        r = grafo.consultar(g, elegida["sparql"])
        if isinstance(r, bool):
            st.success(f"Resultado ASK: **{str(r).lower()}**")
        elif isinstance(r, pd.DataFrame):
            r = r.dropna(how="all")
            st.write(f"{len(r)} filas")
            st.dataframe(r, hide_index=True, use_container_width=True)
            if not len(r) and "wikidata" in elegida["archivo"]:
                st.info("Esta consulta usa los datos de Wikidata. Descárgalos primero con el botón de la barra lateral.")
        else:
            st.write(f"Grafo nuevo con {len(r)} triples (el grafo original no cambia):")
            st.code(r.serialize(format="turtle"), language="turtle")

# ---------- 5. Wikidata y enlaces ----------
with t_integracion:
    st.header("Integración con Wikidata y alineación de esquemas")
    st.subheader("1. Enlaces owl:sameAs con Wikidata")
    sp_links = grafo.PREFIJOS + """
SELECT ?nombre ?wd ?lat ?lon ?coord ?etiqueta
WHERE {
  ?r owl:sameAs ?wd ; tur:nombre ?nombre .
  FILTER (STRSTARTS(STR(?wd), "http://www.wikidata.org/entity/"))
  OPTIONAL { ?r tur:latitud ?lat ; tur:longitud ?lon . }
  OPTIONAL { ?wd wdt:P625 ?coord . }
  OPTIONAL { ?wd rdfs:label ?etiqueta . }
} ORDER BY ?nombre"""
    links = df_de(sp_links)
    filas = []
    for _, x in links.iterrows():
        punto = wikidata.leer_punto(x["coord"]) if isinstance(x["coord"], str) else None
        if punto and pd.notna(x["lat"]):
            d = wikidata.distancia_km(x["lat"], x["lon"], *punto)
            estado = f"✅ {d:.2f} km" if d <= 1 else f"⚠️ {d:.1f} km (lugar extenso: revisar)" if d <= 50 else f"❌ {d:.0f} km"
        elif pd.isna(x["lat"]):
            estado = "Distrito (sin coordenadas propias)"
        else:
            estado = "Sin datos de Wikidata aún"
        filas.append([x["nombre"], x["wd"].rsplit("/", 1)[-1], x["etiqueta"] if isinstance(x["etiqueta"], str) else "—", estado])
    st.dataframe(pd.DataFrame(filas, columns=["Recurso propio", "Ítem Wikidata", "Nombre en Wikidata", "Verificación por coordenadas"]),
                 hide_index=True, use_container_width=True)
    st.caption("La verificación compara nuestras coordenadas con las de Wikidata. Un lugar extenso, como un cañón de 70 km, puede tener puntos de referencia distintos sin dejar de ser la misma entidad.")

    st.subheader("2. Alineación de esquemas con schema.org")
    sp_al = grafo.PREFIJOS + """
SELECT ?nuestro ?relacion ?externo WHERE {
  VALUES ?relacion { owl:equivalentClass owl:equivalentProperty rdfs:subClassOf }
  ?nuestro ?relacion ?externo .
  FILTER (STRSTARTS(STR(?externo), "https://schema.org/"))
} ORDER BY ?relacion ?nuestro"""
    al = df_de(sp_al)
    for col in al.columns:
        al[col] = al[col].str.replace("https://rutasemantica-aqp.org/ontologia#", "tur:").str.replace(
            "https://schema.org/", "schema:").str.replace("http://www.w3.org/2002/07/owl#", "owl:").str.replace(
            "http://www.w3.org/2000/01/rdf-schema#", "rdfs:")
    st.dataframe(al, hide_index=True, use_container_width=True)

    st.subheader("3. Última descarga desde el endpoint")
    if "ultima_consulta_wd" in st.session_state:
        st.code(st.session_state["ultima_consulta_wd"], language="sparql")
        with st.expander("Triples RDF generados a partir de la respuesta JSON"):
            st.code(st.session_state["ultimo_externo"], language="turtle")
    elif grafo.CACHE_WIKIDATA.exists():
        st.write("Datos guardados en `datos/cache_wikidata.ttl`. Vista previa:")
        st.code(grafo.CACHE_WIKIDATA.read_text(encoding="utf-8")[:3000], language="turtle")
        with st.expander("Consulta que se envía a Wikidata"):
            st.code(wikidata.consulta_fichas(wikidata.qids_enlazados(g)), language="sparql")
    else:
        st.code(wikidata.consulta_fichas(wikidata.qids_enlazados(g)), language="sparql")
        st.info("Esta es la consulta que se enviará al presionar **Actualizar datos desde Wikidata**.")