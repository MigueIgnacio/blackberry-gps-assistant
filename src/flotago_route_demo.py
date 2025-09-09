import os
import json
import requests
import folium
import polyline
import itertools
from branca.element import Element

BASE_URL = "https://flotago.cl"
API_PATH = "/api/gopilot/v1/route-detail/3"

PAYLOAD = {"rut": "13713786-0", "plate": "RXVW75"}
HEADERS = {"Content-Type": "application/json"}

PALETTE = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728",
    "#9467bd", "#8c564b", "#e377c2", "#7f7f7f",
    "#bcbd22", "#17becf"
]

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "..", "assets")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "output")
PLAYER_CSS = os.path.join(ASSETS_DIR, "player.css")
PLAYER_JS  = os.path.join(ASSETS_DIR, "player.js")


def fetch_route_detail():
    url = f"{BASE_URL.rstrip('/')}{API_PATH}"
    resp = requests.post(url, headers=HEADERS, json=PAYLOAD, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "success":
        raise RuntimeError(f"API respondió status != success: {data}")
    return data


def decode_route_coords(osrm_data):
    routes = osrm_data.get("routes", [])
    if not routes:
        raise ValueError("No hay rutas en osrm_data['routes'].")
    main = routes[0]
    latlon_list = polyline.decode(main["geometry"])
    return latlon_list, main


def extract_maneuvers(osrm_route_obj):
    maneuvers = []
    for leg in osrm_route_obj.get("legs", []):
        for step in leg.get("steps", []):
            man = step.get("maneuver", {}) or {}
            loc = man.get("location", None)  # [lon, lat]
            if not (isinstance(loc, list) and len(loc) == 2):
                continue
            lon, lat = float(loc[0]), float(loc[1])
            typ = man.get("type", "")
            mod = man.get("modifier", "")
            name = step.get("name") or ""
            text = " ".join(s for s in [typ, mod, name] if s).strip()
            maneuvers.append({
                "lat": lat, "lon": lon, "text": text, "modifier": mod
            })
    return maneuvers


def extract_waypoints(osrm_data):
    wps = osrm_data.get("waypoints", [])
    if len(wps) >= 2:
        start = wps[0]["location"]   # [lon, lat]
        end = wps[-1]["location"]    # [lon, lat]
        return (start[1], start[0]), (end[1], end[0])  # (lat, lon)
    return None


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


def add_assets_links(m):
    """Inserta <link rel=stylesheet> y <script src=...> apuntando a assets locales."""
    # Suponemos que al abrir el HTML, el navegador puede leer archivos relativos.
    css_rel = os.path.relpath(PLAYER_CSS, OUTPUT_DIR).replace("\\", "/")
    js_rel  = os.path.relpath(PLAYER_JS,  OUTPUT_DIR).replace("\\", "/")

    head_html = f'<link rel="stylesheet" href="{css_rel}"/>'
    m.get_root().header.add_child(Element(head_html))

    # player.js espera encontrar window.__PLAYER_CONFIG antes de cargarse
    # (lo inyectamos en cada html específico)
    return js_rel  # lo usamos en cada función para insertar <script src=...>


def build_map(latlon_list, maneuvers, waypoints_latlon=None, route_obj=None, outfile="output/route_flotago.html"):
    if not latlon_list:
        raise ValueError("Lista de coordenadas vacía.")

    m = folium.Map(location=latlon_list[0], zoom_start=14, control_scale=True)

    drew_segments = 0
    if route_obj:
        drew_segments = colorize_route_segments(m, route_obj, latlon_list)
    if drew_segments == 0:
        folium.PolyLine(latlon_list, weight=6, opacity=0.9, color="#1f77b4").add_to(m)

    # Marcadores inicio/fin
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

    # No necesitamos JS del player aquí; solo CSS común si quisieras

    outpath = os.path.join(OUTPUT_DIR, os.path.basename(outfile))
    m.save(outpath)
    print(f"✅ Mapa generado: {outpath}")


def build_player_html(latlon_list, maneuvers=None, route_obj=None, outfile="output/route_player.html"):
    if not latlon_list or len(latlon_list) < 2:
        raise ValueError("Se necesitan al menos 2 puntos para animar.")

    m = folium.Map(location=latlon_list[0], zoom_start=14, control_scale=True)

    drew_segments = 0
    if route_obj:
        drew_segments = colorize_route_segments(m, route_obj, latlon_list)
    if drew_segments == 0:
        folium.PolyLine(latlon_list, weight=6, opacity=0.9, color="#1f77b4").add_to(m)

    # Marcadores inicio/fin
    folium.Marker(latlon_list[0], tooltip="Inicio").add_to(m)
    folium.Marker(latlon_list[-1], tooltip="Fin").add_to(m)
    m.fit_bounds(latlon_list)

    # === Preparar datos para el JS externo ===
    MOD_MAP = {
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

    mv_list = []
    if maneuvers:
        def nearest_index(lat, lon):
            best_i, best_d = 0, float('inf')
            for i, (la, lo) in enumerate(latlon_list):
                d = (la - lat)**2 + (lo - lon)**2
                if d < best_d:
                    best_d, best_i = d, i
            return best_i

        for mv in maneuvers:
            lat = mv.get("lat"); lon = mv.get("lon")
            if lat is None or lon is None:
                continue
            idx = nearest_index(lat, lon)
            mod = (mv.get("modifier") or "").lower()
            voice = MOD_MAP.get(mod) or MOD_MAP.get("turn")
            text = (mv.get("text") or "").strip() or voice
            if not any(abs(idx - e["idx"]) <= 1 for e in mv_list):
                mv_list.append({"idx": idx, "text": text, "voice": voice, "lat": lat, "lon": lon})
        mv_list.sort(key=lambda x: x["idx"])

    map_var   = m.get_name()
    coords_js = json.dumps(latlon_list)
    mvs_js    = json.dumps(mv_list)

    # === Panel (HTML) mínimo – puedes moverlo también a un template si quieres ===
    panel_html = """
    <style>
      #gp_panel {
        position: fixed; top: 12px; right: 12px; z-index: 9999;
        background: white; padding: 10px 12px; border-radius: 10px;
        box-shadow: 0 6px 18px rgba(0,0,0,.2); font: 14px system-ui, sans-serif;
        min-width: 280px;
      }
      #gp_panel button { margin-right: 6px; }
      #gp_panel input[type="number"] { width: 70px; }
      #gp_instr {
        margin-top: 8px; padding: 8px; border-radius: 8px;
        background: #fff7e6; border: 1px solid #ffd591; font-weight: 600;
      }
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

    # === Incluir assets externos ===
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    js_rel = add_assets_links(m)

    # Bootstrap: variables para el JS externo
    bootstrap = f"""
    <script>
      window.__PLAYER_CONFIG = {{
        mapVarName: "{map_var}",
        coords: {coords_js},
        moves: {mvs_js}
      }};
    </script>
    <script src="{js_rel}"></script>
    """
    m.get_root().html.add_child(Element(bootstrap))

    outpath = os.path.join(OUTPUT_DIR, os.path.basename(outfile))
    m.save(outpath)
    print(f"✅ Player generado: {outpath}")


def main():
    data = fetch_route_detail()
    route_obj = data["data"]["route"]
    osrm_data = route_obj["osrm_data"]
    latlon_list, main_route = decode_route_coords(osrm_data)
    maneuvers = extract_maneuvers(main_route)

    build_player_html(
        latlon_list,
        maneuvers,
        route_obj=main_route,
        outfile="output/route_player.html"
    )
    build_map(
        latlon_list,
        maneuvers,
        extract_waypoints(osrm_data),
        route_obj=main_route,
        outfile="output/route_flotago.html"
    )


if __name__ == "__main__":
    main()
