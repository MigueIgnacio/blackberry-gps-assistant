"""
BlackBerry GPS Assistant Demo Folium
--------------------------------------
1) Consulta a la API (Flotago) para obtener datos de ruta OSRM
2) Decodifica la polyline principal
3) Extrae maniobras (giros)
4) Dibuja mapa y “player” HTML (con JS externo) y colorea por tramos
"""

import os
import json
import requests
import folium
import polyline
import itertools
from branca.element import Element

# =============================================================================
# Configura Rutas/Constantes
# =============================================================================

BASE_URL = "https://flotago.cl"
API_PATH = "/api/gopilot/v1/route-detail/3"

PAYLOAD = {"rut": "13713786-0", "plate": "RXVW75"}
HEADERS = {"Content-Type": "application/json"}

PALETTE = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728",
    "#9467bd", "#8c564b", "#e377c2", "#ee6e6e",
    "#bcbd22", "#17becf"
]

# Carpetas (assets estáticos y salida)
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "..", "assets")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "output")
PLAYER_CSS = os.path.join(ASSETS_DIR, "player.css")
PLAYER_JS  = os.path.join(ASSETS_DIR, "player.js")

# Traducción simple para “modifiers” de OSRM → voz/texto
TURN_TEXT = {
    "left": "Gira a la izquierda",
    "slight left": "Gira levemente a la izquierda",
    "sharp left": "Giro cerrado a la izquierda",
    "right": "Gira a la derecha",
    "slight right": "Gira levemente a la derecha",
    "sharp right": "Giro cerrado a la derecha",
    "uturn": "Haz un retorno",
    "straight": "Sigue recto",
    "merge": "Incorpórate",
    "roundabout": "Entra a la rotonda",
    "fork": "Toma la bifurcación",
    "exit": "Toma la salida",
    "turn": "Sigue recto",
}

# =============================================================================
# 1) API: obtener detalle de ruta
# =============================================================================

def fetch_route_detail():
    url = f"{BASE_URL}{API_PATH}"
    response = requests.post(url, headers=HEADERS, json=PAYLOAD, timeout=30)
    response.raise_for_status()
    data = response.json()

    if data.get("status") != "success":
        raise RuntimeError("La API no devolvió éxito: " + str(data))
    return data

# =============================================================================
# 2) Polyline principal: decodificar puntos
# =============================================================================

def decode_route_points(osrm_data):
    rutas = osrm_data.get("routes", [])
    if not rutas:
        raise ValueError("No se encontraron rutas en la respuesta.")
    ruta_principal = rutas[0]
    puntos = polyline.decode(ruta_principal["geometry"])
    return puntos, ruta_principal

# =============================================================================
# 3) Maniobras (giros) desde OSRM
# =============================================================================

def extract_maneuvers(osrm_route_obj):
    giros = [] 

    for tramo in osrm_route_obj.get("legs", []): 
        for paso in tramo.get("steps", []):        
            maniobra = paso.get("maneuver", {}) or {}
            ubicacion = maniobra.get("location", None)  

            # Validamos que exista ubicación
            if not (isinstance(ubicacion, list) and len(ubicacion) == 2):
                continue

            lon, lat = float(ubicacion[0]), float(ubicacion[1])
            tipo = maniobra.get("type", "")
            direccion = maniobra.get("modifier", "")
            calle = paso.get("name") or ""

            # Texto descriptivo de la maniobra
            descripcion = " ".join(s for s in [tipo, direccion, calle] if s).strip()

            giros.append({
                "lat": lat,
                "lon": lon,
                "descripcion": descripcion,
                "direccion": direccion
            })
    return giros

# =============================================================================
# 4) Waypoints
# =============================================================================

def extract_waypoints(osrm_data):
    wps = osrm_data.get("waypoints", [])
    if len(wps) >= 2:
        start = wps[0]["location"]   # [lon, lat]
        end = wps[-1]["location"]    # [lon, lat]
        return (start[1], start[0]), (end[1], end[0])  # (lat, lon)
    return None

# =============================================================================
# 5) Colorear ruta por segmentos
# =============================================================================

def colorize_route_segments(m, osrm_route_obj, latlon_list):
    """Pinta la ruta en tramos: geometry por step si existe, si no corta por maniobras."""
    steps = list(itertools.chain.from_iterable(
        leg.get("steps", []) for leg in osrm_route_obj.get("legs", [])
    ))
    used_step_geoms = False
    segments = []

    # 1) geometry por step
    for st in steps:
        geom = st.get("geometry")
        if geom:
            try:
                seg = polyline.decode(geom)
                if len(seg) >= 2:
                    segments.append(seg)
                    used_step_geoms = True
            except Exception:
                pass

    # 2) cortes por maniobras
    if not used_step_geoms and steps:
        def nearest_index(lat, lon):
            best_i, best_d = 0, float('inf')
            for i, (la, lo) in enumerate(latlon_list):
                d = (la - lat)**2 + (lo - lon)**2
                if d < best_d:
                    best_d, best_i = d, i
            return best_i

        cut_idxs = []
        for st in steps:
            man = (st.get("maneuver") or {})
            loc = man.get("location")
            if isinstance(loc, list) and len(loc) == 2:
                lon, lat = float(loc[0]), float(loc[1])
                cut_idxs.append(nearest_index(lat, lon))

        cut_idxs = sorted(set(cut_idxs))
        if not cut_idxs or cut_idxs[0] != 0:
            cut_idxs = [0] + cut_idxs
        if cut_idxs[-1] != len(latlon_list) - 1:
            cut_idxs.append(len(latlon_list) - 1)

        for a, b in zip(cut_idxs[:-1], cut_idxs[1:]):
            if b - a >= 1:
                segments.append(latlon_list[a:b+1])

    for i, seg in enumerate(segments):
        folium.PolyLine(seg, weight=6, opacity=0.9, color=PALETTE[i % len(PALETTE)]).add_to(m)

    return len(segments)

# =============================================================================
# 6) Assets (CSS/JS) para el player
# =============================================================================

def add_assets_links(m):
    css_rel = os.path.relpath(PLAYER_CSS, OUTPUT_DIR).replace("\\", "/")
    js_rel  = os.path.relpath(PLAYER_JS,  OUTPUT_DIR).replace("\\", "/")

    head_html = f'<link rel="stylesheet" href="{css_rel}"/>'
    m.get_root().header.add_child(Element(head_html))
    return js_rel  

    if not latlon_list:
        raise ValueError("Lista de coordenadas vacía.")

    m = folium.Map(location=latlon_list[0], zoom_start=14, control_scale=True)

    drew_segments = 0
    if route_obj:
        drew_segments = colorize_route_segments(m, route_obj, latlon_list)
    if drew_segments == 0:
        folium.PolyLine(latlon_list, weight=6, opacity=0.9, color="#1f77b4").add_to(m)

    if waypoints_latlon:
        start_latlon, end_latlon = waypoints_latlon
        folium.Marker(start_latlon, tooltip="Inicio").add_to(m)
        folium.Marker(end_latlon, tooltip="Fin").add_to(m)
    else:
        folium.Marker(latlon_list[0], tooltip="Inicio").add_to(m)
        folium.Marker(latlon_list[-1], tooltip="Fin").add_to(m)

    # Maniobras
    for mv in maneuvers:
        folium.CircleMarker([mv["lat"], mv["lon"]], radius=4, tooltip=mv["text"]).add_to(m)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    js_rel = add_assets_links(m)


    outpath = os.path.join(OUTPUT_DIR, os.path.basename(outfile))
    m.save(outpath)

# =============================================================================
# 7) Player HTML (simulación + voz + umbrales + startPos opcional)
# =============================================================================

def build_player_html(puntos, maniobras=None, ruta_osrm=None,
                      outfile="output/route_player.html"):
    """Genera un HTML con el mapa + panel + JS externo (player.js)."""
    if not puntos or len(puntos) < 2:
        raise ValueError("Se necesitan al menos 2 puntos para animar.")

    m = folium.Map(location=puntos[0], zoom_start=14, control_scale=True)

    # Ruta por segmentos si es posible
    dibujados = 0
    if ruta_osrm:
        dibujados = colorize_route_segments(m, ruta_osrm, puntos)
    if dibujados == 0:
        folium.PolyLine(puntos, weight=6, opacity=0.9, color="#1f77b4").add_to(m)

    # Inicio / Fin
    folium.Marker(puntos[0], tooltip="Inicio").add_to(m)
    folium.Marker(puntos[-1], tooltip="Fin").add_to(m)
    m.fit_bounds(puntos)

    # Armar lista de maniobras con índice sobre la polyline (para el player)
    def nearest_index(lat, lon):
        best_i, best_d = 0, float('inf')
        for i, (la, lo) in enumerate(puntos):
            d = (la - lat)**2 + (lo - lon)**2
            if d < best_d:
                best_d, best_i = d, i
        return best_i

    mv_list = []
    if maniobras:
        for mv in maniobras:
            la, lo = mv.get("lat"), mv.get("lon")
            if la is None or lo is None:
                continue
            i = nearest_index(la, lo)

            # usar claves nuevas (descripcion/direccion) con fallback a antiguas
            mod  = (mv.get("direccion")   or mv.get("modifier") or "").lower()
            text = (mv.get("descripcion") or mv.get("text")     or "").strip()

            voice = TURN_TEXT.get(mod) or TURN_TEXT["turn"]
            if not text:
                text = voice

            # evita duplicados muy cercanos
            if not any(abs(i - e["idx"]) <= 1 for e in mv_list):
                mv_list.append({"idx": i, "text": text, "voice": voice, "lat": la, "lon": lo})

        mv_list.sort(key=lambda x: x["idx"])

    # Inyección al HTML
    map_var   = m.get_name()
    coords_js = json.dumps(puntos)
    moves_js  = json.dumps(mv_list)

    # Panel UI
    panel_html = """
    <style>
      #gp_panel { position: fixed; top: 12px; right: 12px; z-index: 9999;
        background: #fff; padding: 10px 12px; border-radius: 10px;
        box-shadow: 0 6px 18px rgba(0,0,0,.2); font: 14px system-ui, sans-serif; min-width: 280px; }
      #gp_panel button { margin-right: 6px; }
      #gp_panel input[type="number"] { width: 70px; }
      #gp_instr { margin-top: 8px; padding: 8px; border-radius: 8px;
        background: #fff7e6; border: 1px solid #ffd591; font-weight: 600; }
      #gp_voice_wrap { display:flex; align-items:center; gap:8px; margin-top:6px; }
      #gp_voice_wrap label { display:flex; align-items:center; gap:6px; }
    </style>
    <div id="gp_panel">
      <div style="font-weight:600; margin-bottom:6px;">Simulador GPS</div>
      <div style="margin-bottom:6px;">
        <button id="gp_play">▶️</button>
        <button id="gp_pause">⏸️</button>
        <button id="gp_reset">⟲</button>
      </div>
      <div style="margin-bottom:6px;">
        Velocidad: <input id="gp_speed" type="number" value="40" step="5" min="1"> km/h
      </div>
      <div style="margin-bottom:6px;">
        Intervalo: <input id="gp_tick" type="number" value="100" step="50" min="16"> ms
      </div>
      <div id="gp_voice_wrap">
        <label><input id="gp_voice" type="checkbox" checked> 🔊 Voz</label>
        <label>Volumen <input id="gp_vol" type="range" min="0" max="1" step="0.1" value="1"></label>
      </div>
      <div>Progreso: <span id="gp_prog">0 / 0</span></div>
      <div id="gp_instr">Próxima maniobra: <em>Sin próximas instrucciones</em></div>
    </div>
    """
    m.get_root().html.add_child(Element(panel_html))

    # Assets + bootstrap JS
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    js_rel = add_assets_links(m)

    # NOTA: puedes cambiar startPos a lo que necesites para simular “arranco fuera de ruta”
    bootstrap = f"""
    <script>
      window.__PLAYER_CONFIG = {{
        mapVarName: "{map_var}",
        coords: {coords_js},
        moves: {moves_js},
        startPos: [-36.8302, -73.0507]  // simula arrancar en otra calle; borra o cambia si no lo quieres
      }};
    </script>
    <script src="{js_rel}"></script>
    """
    m.get_root().html.add_child(Element(bootstrap))

    outpath = os.path.join(OUTPUT_DIR, os.path.basename(outfile))
    m.save(outpath)
    print(f"[OUT] Player: {outpath}")


# =============================================================================
# 8) Main
# =============================================================================

def main():
    # 9.1) API → datos base
    data = fetch_route_detail()
    route_obj = data["data"]["route"]
    osrm_data = route_obj["osrm_data"]

    # 9.2) Polyline principal
    puntos, ruta_principal = decode_route_points(osrm_data)

    # 9.3) Maniobras
    maniobras = extract_maneuvers(ruta_principal)

    # 9.4) Player (con voz y simulación)
    build_player_html(
        puntos,
        maniobras,
        ruta_osrm=ruta_principal,
        outfile="output/route_player.html"
    )


if __name__ == "__main__":
    main()