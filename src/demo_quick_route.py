# src/demo_quick_route_simple.py
# Versión simple: solo requests + folium (sin routingpy).
# Folium es una libreria que incorpora Leaflet.js en Python.
# https://python-visualization.github.io/folium/

import requests
import folium

# 1) Define origen y destino en (lat, lon)
origin = (-36.82699, -73.04977)       # Plaza de la Independencia, Concepción
destination = (-36.82014, -73.04439)  # Punto cercano
profile = "driving"                   # "driving" | "walking" | "cycling"

def lonlat_str(lat, lon):
    """Devuelve 'lon,lat' con 6 decimales (formato que OSRM espera)."""
    return f"{lon:.6f},{lat:.6f}"

def pedir_ruta_osrm(origin_latlon, dest_latlon, profile="driving"):
    """
    Llama al servidor público de OSRM y retorna:
    - coords: lista de [lon, lat] que forman la polilínea
    - route: objeto completo de la ruta (para leer steps/maniobras)
    """
    base = "https://router.project-osrm.org"
    coords_param = f"{lonlat_str(*origin_latlon)};{lonlat_str(*dest_latlon)}"
    url = (
        f"{base}/route/v1/{profile}/{coords_param}"
        f"?overview=full&steps=true&geometries=geojson"
    )
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(f"OSRM respondió error: {data}")

    route = data["routes"][0]
    coords = route["geometry"]["coordinates"]  # [[lon, lat], ...]
    return coords, route

def dibujar_mapa(origin, destination, coords, route):
    """Crea el mapa Folium con polilínea, marcadores y maniobras."""
    m = folium.Map(location=[origin[0], origin[1]], zoom_start=15, control_scale=True)

    # Polilínea (Folium usa (lat, lon), por eso invertimos)
    folium.PolyLine([(lat, lon) for (lon, lat) in coords], weight=6, opacity=0.85).add_to(m)

    # Marcadores de inicio/fin
    folium.Marker([origin[0], origin[1]], tooltip="Origen").add_to(m)
    folium.Marker([destination[0], destination[1]], tooltip="Destino").add_to(m)

    # Maniobras (steps)
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            lon, lat = step["maneuver"]["location"]  # [lon, lat]
            typ = step["maneuver"].get("type", "")
            mod = step["maneuver"].get("modifier", "")
            name = step.get("name") or ""
            txt = " ".join(x for x in [typ, mod, name] if x).strip()
            folium.CircleMarker([lat, lon], radius=4, tooltip=txt).add_to(m)

    m.save("output/route_quick.html")
    print("✅ Listo: abre output/route_quick.html")

def main():
    coords, route = pedir_ruta_osrm(origin, destination, profile=profile)
    dibujar_mapa(origin, destination, coords, route)

if __name__ == "__main__":
    main()
