# src/simulate_gps_player.py
# Player interactivo (Play/Pause/Reset) que mueve un marcador por la ruta.

import os
import json
import requests
import folium
import polyline

BASE_URL = "https://qa.flotago.cl"
API_PATH = "/api/gopilot/v1/route-detail/1"
HEADERS = {"Content-Type": "application/json"}
PAYLOAD = {"rut": "13713786-0", "plate": "RXVW75"}

OUTFILE = "output/route_player.html"

def fetch_route():
    url = f"{BASE_URL.rstrip('/')}{API_PATH}"
    print(f"[INFO] Llamando API: {url}")
    r = requests.post(url, headers=HEADERS, json=PAYLOAD, timeout=30)
    r.raise_for_status()
    data = r.json()
    if data.get("status") != "success":
        raise RuntimeError(f"API status != success: {data}")
    print("[OK] API respondió success")
    return data

def main():
    try:
        data = fetch_route()

        route_obj = data["data"]["route"]
        osrm_data = route_obj["osrm_data"]
        routes = osrm_data.get("routes", [])
        if not routes:
            raise ValueError("No hay rutas en osrm_data['routes'].")

        main_route = routes[0]
        poly = main_route["geometry"]  # polyline codificada
        latlon = polyline.decode(poly)  # [(lat, lon), ...]

        if len(latlon) < 2:
            raise ValueError("La ruta tiene menos de 2 puntos.")

        # Waypoints inicio/fin (si existen)
        wps = osrm_data.get("waypoints", [])
        start_latlon = (wps[0]["location"][1], wps[0]["location"][0]) if len(wps) >= 1 else latlon[0]
        end_latlon   = (wps[-1]["location"][1], wps[-1]["location"][0]) if len(wps) >= 2 else latlon[-1]

        print(f"[OK] Decodificados {len(latlon)} puntos")

        # --- Mapa Folium ---
        m = folium.Map(location=start_latlon, zoom_start=14, control_scale=True)
        folium.PolyLine(latlon, weight=6, opacity=0.9, tooltip="Ruta").add_to(m)
        folium.Marker(start_latlon, tooltip="Inicio").add_to(m)
        folium.Marker(end_latlon, tooltip="Fin").add_to(m)
        m.fit_bounds(latlon)

        map_var = m.get_name()  # p.ej. "map_1234567890abcdef"
        coords_js = json.dumps(latlon)  # [[lat, lon], ...]

        # Controles + lógica de animación (usa el nombre concreto del mapa)
        script = f"""
        <script>
        (function() {{
          console.log("[Player] Cargando script del player...");
          var map = {map_var};  // mapa Folium
          var coords = {coords_js};
          if (!coords || coords.length < 2) {{
            console.error("[Player] Sin coords suficientes");
            return;
          }}

          // Estado
          var idx = 0;
          var timer = null;
          var fracCarry = 0;
          var stepMeters = 10.0;  // virtual, para relacionar km/h con "saltos"

          // Crea marcador de vehículo
          var vehicle = L.circleMarker(coords[0], {{radius: 6}}).addTo(map);

          // Crea panel UI
          var ctrl = L.control({{position:'topright'}});
          ctrl.onAdd = function(map) {{
            var div = L.DomUtil.create('div', 'leaflet-bar');
            div.style.background = 'white';
            div.style.padding = '8px';
            div.style.font = '14px system-ui, sans-serif';
            div.innerHTML = `
              <div style="display:flex; flex-direction:column; gap:6px;">
                <strong>Simulador GPS</strong>
                <div style="display:flex; gap:6px;">
                  <button id="gp_play">▶️</button>
                  <button id="gp_pause">⏸️</button>
                  <button id="gp_reset">⏮️</button>
                </div>
                <label>Velocidad: <input id="gp_speed" type="number" value="40" step="5" min="1" style="width:70px;"> km/h</label>
                <label>Intervalo: <input id="gp_tick" type="number" value="100" step="50" min="16" style="width:70px;"> ms</label>
                <div>Progreso: <span id="gp_prog">0 / ${{coords.length-1}}</span></div>
              </div>`;
            return div;
          }};
          ctrl.addTo(map);

          // Haversine y helpers en JS
          function toRad(x) {{ return x*Math.PI/180; }}
          function haversine(a, b) {{
            var R=6371000, dLat=toRad(b[0]-a[0]), dLon=toRad(b[1]-a[1]);
            var la1=toRad(a[0]), la2=toRad(b[0]);
            var h = Math.sin(dLat/2)**2 + Math.cos(la1)*Math.cos(la2)*Math.sin(dLon/2)**2;
            return 2*R*Math.asin(Math.sqrt(h));
          }}

          function step() {{
            var speedKmh = parseFloat(document.getElementById('gp_speed').value || '40');
            var tickMs   = parseFloat(document.getElementById('gp_tick').value || '100');
            // m/tick
            var mPerTick = (speedKmh*1000/3600) * (tickMs/1000);
            var pointsToAdvance = (mPerTick/stepMeters) + fracCarry;

            var adv = Math.floor(pointsToAdvance);
            fracCarry = pointsToAdvance - adv;

            idx += adv;
            if (idx >= coords.length) {{
              idx = coords.length-1;
              stop();
            }}
            vehicle.setLatLng(coords[idx]);
            var prog = document.getElementById('gp_prog');
            if (prog) prog.textContent = idx + " / " + (coords.length-1);
          }}

          function play() {{
            if (timer) return;
            var tickMs   = parseFloat(document.getElementById('gp_tick').value || '100');
            timer = setInterval(step, tickMs);
            console.log("[Player] ▶️ Play");
          }}
          function stop() {{
            if (timer) {{ clearInterval(timer); timer=null; console.log("[Player] ⏸️ Pause"); }}
          }}
          function reset() {{
            stop();
            idx=0; fracCarry=0;
            vehicle.setLatLng(coords[0]);
            var prog = document.getElementById('gp_prog');
            if (prog) prog.textContent = "0 / " + (coords.length-1);
            console.log("[Player] ⏮️ Reset");
          }}

          // engancha botones
          setTimeout(function() {{
            var bPlay  = document.getElementById('gp_play');
            var bPause = document.getElementById('gp_pause');
            var bReset = document.getElementById('gp_reset');
            if (bPlay)  bPlay.onclick  = function(e) {{ e.preventDefault(); play(); }};
            if (bPause) bPause.onclick = function(e) {{ e.preventDefault(); stop(); }};
            if (bReset) bReset.onclick = function(e) {{ e.preventDefault(); reset(); }};
            console.log("[Player] Controles listos");
          }}, 0);
        }})();
        </script>
        """

        # Inserta el script/HTML al documento
        folium.Element(script).add_to(m.get_root())

        os.makedirs("output", exist_ok=True)
        m.save(OUTFILE)
        print(f"[OK] Archivo generado: {OUTFILE}")

    except Exception as e:
        print("[ERROR]", repr(e))
        raise

if __name__ == "__main__":
    main()
