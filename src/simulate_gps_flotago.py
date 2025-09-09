# src/simulate_gps_flotago.py
# Simulación de puntos GPS sobre la ruta de Flotago con geocercas y heading.

import os
import csv
import json
import math
import time
import folium
import polyline
import requests
from datetime import datetime, timedelta, timezone
from typing import List, Tuple, Dict, Any, Optional

BASE_URL = "https://qa.flotago.cl"
API_PATH = "/api/gopilot/v1/route-detail/1"
HEADERS = {"Content-Type": "application/json"}

PAYLOAD = {
    "rut": "13713786-0",
    "plate": "RXVW75",
}

# --------- utilidades geográficas ---------
EARTH_R = 6371000.0  # metros

def haversine_m(lat1, lon1, lat2, lon2) -> float:
    """Distancia haversine en metros."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat/2)**2 +
         math.cos(math.radians(lat1)) *
         math.cos(math.radians(lat2)) *
         math.sin(dlon/2)**2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_R * c

def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    """Rumbo desde punto1 a punto2 en grados [0,360), 0=N."""
    y = math.radians(lon2 - lon1)
    x = math.radians(lat2 - lat1)
    a = math.sin(y) * math.cos(math.radians(lat2))
    b = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) -
         math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(y))
    brng = math.degrees(math.atan2(a, b))
    return (brng + 360.0) % 360.0

def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t

def interpolate_latlon(lat1, lon1, lat2, lon2, t: float) -> Tuple[float, float]:
    """Interpolación lineal simple (suficiente para distancias cortas)."""
    return (lerp(lat1, lat2, t), lerp(lon1, lon2, t))

# --------- API ---------
def fetch_route_detail() -> Dict[str, Any]:
    url = f"{BASE_URL.rstrip('/')}{API_PATH}"
    resp = requests.post(url, headers=HEADERS, json=PAYLOAD, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "success":
        raise RuntimeError(f"API status != success: {data}")
    return data

def decode_route_latlon(osrm_data: Dict[str, Any]) -> Tuple[List[Tuple[float, float]], Dict[str, Any]]:
    routes = osrm_data.get("routes", [])
    if not routes:
        raise ValueError("No hay rutas en osrm_data['routes']")
    main = routes[0]
    latlon_list = polyline.decode(main["geometry"])  # [(lat, lon), ...]
    return latlon_list, main

# --------- geocercas (círculo) ---------
def in_circle(lat: float, lon: float, center_lat: float, center_lon: float, radius_m: float) -> bool:
    return haversine_m(lat, lon, center_lat, center_lon) <= radius_m

# --------- simulación ---------
def build_distance_profile(latlon: List[Tuple[float, float]]) -> List[float]:
    """Acumula distancias a lo largo de la polyline (m)."""
    if len(latlon) < 2:
        return [0.0]
    cum = [0.0]
    total = 0.0
    for i in range(1, len(latlon)):
        d = haversine_m(latlon[i-1][0], latlon[i-1][1], latlon[i][0], latlon[i][1])
        total += d
        cum.append(total)
    return cum

def simulate_track(
    latlon: List[Tuple[float, float]],
    speed_kmh: float = 40.0,
    step_s: int = 2,
    start_time: Optional[datetime] = None
) -> List[Dict[str, Any]]:
    """
    Genera puntos simulados cada 'step_s' segundos.
    - speed_kmh: velocidad constante.
    - heading calculado segmento a segmento.
    """
    if start_time is None:
        start_time = datetime.utcnow()

    # perfil de distancia acumulada
    cum_dist = build_distance_profile(latlon)
    total_m = cum_dist[-1]
    if total_m == 0:
        return []

    # cuántos metros por segundo
    mps = (speed_kmh * 1000) / 3600.0
    results = []
    t = 0
    dist = 0.0

    # índice de segmento actual
    seg_idx = 0

    while dist < total_m:
        # avanza distancia para este timestamp
        dist = t * mps
        if dist > total_m:
            dist = total_m

        # encuentra el segmento donde cae 'dist'
        while seg_idx < len(cum_dist) - 2 and cum_dist[seg_idx+1] < dist:
            seg_idx += 1

        seg_start_d = cum_dist[seg_idx]
        seg_end_d = cum_dist[seg_idx+1]
        seg_len = max(seg_end_d - seg_start_d, 1e-6)  # evita división por cero
        f = (dist - seg_start_d) / seg_len  # [0..1] dentro del segmento

        lat1, lon1 = latlon[seg_idx]
        lat2, lon2 = latlon[seg_idx+1]
        lat, lon = interpolate_latlon(lat1, lon1, lat2, lon2, f)
        heading = bearing_deg(lat1, lon1, lat2, lon2)

        results.append({
            "timestamp": (start_time + timedelta(seconds=t)).isoformat() + "Z",
            "lat": lat,
            "lon": lon,
            "speed_kmh": speed_kmh,
            "heading_deg": round(heading, 2),
            "progress_m": round(dist, 2),
            "total_m": round(total_m, 2),
        })

        t += step_s
        if dist >= total_m:
            break

    return results

def write_csv(rows: List[Dict[str, Any]], path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not rows:
        return

    # Campos que queremos en el CSV (en orden)
    fieldnames = [
        "timestamp",
        "lat",
        "lon",
        "speed_kmh",
        "heading_deg",
        "progress_m",
        "total_m",
        "in_start",
        "in_end",
        "enter_start",
        "exit_start",
        "enter_end",
        "exit_end",
    ]

    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            # Rellenamos faltantes con cadena vacía
            w.writerow({k: r.get(k, "") for k in fieldnames})


def build_map(latlon_route, track_rows, geofence_start, geofence_end, outfile="output/route_simulation.html"):
    os.makedirs(os.path.dirname(outfile), exist_ok=True)
    m = folium.Map(location=latlon_route[0], zoom_start=14, control_scale=True)

    # Ruta
    folium.PolyLine(latlon_route, weight=6, opacity=0.9).add_to(m)

    # Track simulado (marcadores pequeños cada N puntos para no saturar)
    step_vis = max(1, len(track_rows) // 100)  # muestra ~100 puntos máximo
    for i, r in enumerate(track_rows):
        if i % step_vis != 0 and i != len(track_rows) - 1:
            continue
        folium.CircleMarker(
            [r["lat"], r["lon"]],
            radius=3,
            tooltip=f"{i}: {r['timestamp']} | {r['speed_kmh']} km/h | hdg={r['heading_deg']}°",
        ).add_to(m)

    # Inicio / Fin
    folium.Marker(latlon_route[0], tooltip="Inicio").add_to(m)
    folium.Marker(latlon_route[-1], tooltip="Fin").add_to(m)

    # Geocercas (círculos)
    if geofence_start:
        folium.Circle(
            location=[geofence_start["lat"], geofence_start["lon"]],
            radius=geofence_start["radius_m"],
            tooltip="Geocerca START",
            color="#33aa33",
        ).add_to(m)
    if geofence_end:
        folium.Circle(
            location=[geofence_end["lat"], geofence_end["lon"]],
            radius=geofence_end["radius_m"],
            tooltip="Geocerca END",
            color="#aa3333",
        ).add_to(m)

    # Eventos de geocerca
    for r in track_rows:
        if r.get("enter_start"):
            folium.Marker([r["lat"], r["lon"]], icon=folium.Icon(color="green"),
                          tooltip=f"ENTER START {r['timestamp']}").add_to(m)
        if r.get("exit_start"):
            folium.Marker([r["lat"], r["lon"]], icon=folium.Icon(color="darkgreen"),
                          tooltip=f"EXIT START {r['timestamp']}").add_to(m)
        if r.get("enter_end"):
            folium.Marker([r["lat"], r["lon"]], icon=folium.Icon(color="red"),
                          tooltip=f"ENTER END {r['timestamp']}").add_to(m)
        if r.get("exit_end"):
            folium.Marker([r["lat"], r["lon"]], icon=folium.Icon(color="darkred"),
                          tooltip=f"EXIT END {r['timestamp']}").add_to(m)

    m.save(outfile)
    print(f"✅ Mapa con simulación: {outfile}")

def apply_geofences(track_rows, start_circle, end_circle):
    """Marca en cada punto si está dentro/afuera y detecta eventos enter/exit."""
    prev_in_start = None
    prev_in_end = None
    for r in track_rows:
        lat, lon = r["lat"], r["lon"]
        in_start = in_circle(lat, lon, start_circle["lat"], start_circle["lon"], start_circle["radius_m"]) if start_circle else False
        in_end   = in_circle(lat, lon, end_circle["lat"], end_circle["lon"], end_circle["radius_m"]) if end_circle else False

        r["in_start"] = in_start
        r["in_end"] = in_end
        # eventos
        if prev_in_start is not None:
            if not prev_in_start and in_start:
                r["enter_start"] = True
            if prev_in_start and not in_start:
                r["exit_start"] = True
        if prev_in_end is not None:
            if not prev_in_end and in_end:
                r["enter_end"] = True
            if prev_in_end and not in_end:
                r["exit_end"] = True

        prev_in_start = in_start
        prev_in_end = in_end

def main():
    # 1) Obtiene la ruta de Flotago
    data = fetch_route_detail()

    # Guarda crudo por si quieres mirarlo
    os.makedirs("output", exist_ok=True)
    with open("output/route_detail_raw.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    route_obj = data["data"]["route"]
    osrm_data = route_obj["osrm_data"]

    # 2) Decodifica polyline a lista de (lat, lon)
    latlon_route, main_route = decode_route_latlon(osrm_data)

    # 3) Config de simulación (ajusta libremente)
    SPEED_KMH = 100   # velocidad constante
    STEP_S    = 0.5      # cada cuántos segundos emite un punto
    t0 = datetime.now(timezone.utc)  # inicio (UTC con zona)


    # 4) Genera track simulado
    track_rows = simulate_track(latlon_route, speed_kmh=SPEED_KMH, step_s=STEP_S, start_time=t0)

    # 5) Geocercas desde stop_start / stop_end
    start_geo = data["data"].get("stop_start")
    end_geo   = data["data"].get("stop_end")

    geofence_start = None
    geofence_end = None
    if start_geo and start_geo.get("shape") == "circle":
        geofence_start = {
            "lat": float(start_geo["lat"]),
            "lon": float(start_geo["lng"]),
            "radius_m": float(start_geo.get("radius", 0.0)),
        }
    if end_geo and end_geo.get("shape") == "circle":
        geofence_end = {
            "lat": float(end_geo["lat"]),
            "lon": float(end_geo["lng"]),
            "radius_m": float(end_geo.get("radius", 0.0)),
        }

    # 6) Aplica geocercas (marca enter/exit)
    apply_geofences(track_rows, geofence_start, geofence_end)

    # 7) Exporta CSV con el track simulado
    write_csv(track_rows, "output/sim_track.csv")
    print("✅ CSV del track:", "output/sim_track.csv")

    # 8) Genera mapa con ruta + track + geocercas + eventos
    build_map(latlon_route, track_rows, geofence_start, geofence_end, outfile="output/route_simulation.html")

if __name__ == "__main__":
    main()
