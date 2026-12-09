"""
Segunda fuente externa (API REST): Open-Meteo (https://open-meteo.com), sin clave de acceso.
Usa las coordenadas (tur:latitud, tur:longitud) de nuestros recursos para mostrar el clima actual
del lugar, un dato útil al planificar la visita.
"""
import requests

URL = "https://api.open-meteo.com/v1/forecast"

# Códigos de tiempo WMO que usa Open-Meteo (resumidos)
CODIGOS_WMO = {
    0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Niebla", 48: "Niebla con escarcha", 51: "Llovizna ligera", 53: "Llovizna", 55: "Llovizna intensa",
    61: "Lluvia ligera", 63: "Lluvia", 65: "Lluvia intensa", 71: "Nevada ligera", 73: "Nevada",
    75: "Nevada intensa", 80: "Chubascos ligeros", 81: "Chubascos", 82: "Chubascos fuertes",
    95: "Tormenta", 96: "Tormenta con granizo", 99: "Tormenta fuerte con granizo",
}


def clima_actual(lat, lon, timeout=20):
    """Devuelve el clima actual en el punto, o lanza requests.RequestException si falla."""
    params = {"latitude": lat, "longitude": lon, "timezone": "America/Lima",
              "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m"}
    r = requests.get(URL, params=params, timeout=timeout)
    r.raise_for_status()
    datos = r.json()
    actual = datos["current"]
    return {
        "hora": actual.get("time"),
        "temperatura": actual.get("temperature_2m"),
        "sensacion": actual.get("apparent_temperature"),
        "viento": actual.get("wind_speed_10m"),
        "estado": CODIGOS_WMO.get(actual.get("weather_code"), f"Código {actual.get('weather_code')}"),
        "unidades": datos.get("current_units", {}),
    }
