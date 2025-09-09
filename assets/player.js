// player.js
(function () {
  function start() {
    try {
      const cfg = window.__PLAYER_CONFIG || {};
      const map = window[cfg.mapVarName];
      const coords = cfg.coords || [];
      const moves = (cfg.moves || []).map(m => ({ ...m })); // clonar por seguridad

      if (!map || !coords || coords.length < 2) return;

      // --- Estado ---
      let idx = 0, timer = null, fracCarry = 0;
      const stepMeters = 10.0;   // escala para convertir m -> puntos
      const autoPan = true;

      const startPos = Array.isArray(cfg.startPos) ? cfg.startPos : null; // [lat, lon] opcional
      const SNAP_METERS = 30;     // distancia para considerar “llegué al inicio”
      const SEEK_START_ALWAYS = true; // siempre buscar inicio, no el punto más cercano

      let mode = 'onRoute'; // 'seekStart' | 'onRoute'


      // Umbrales de anuncio (en metros)
      const announceDists = [40, 40, 20];
      // Flags por maniobra (para no repetir avisos)
      for (const m of moves) {
        m._announced = { 200: false, 80: false, 20: false, passed: false };
      }

      // UI
      const prog = document.getElementById('gp_prog');
      const instr = document.getElementById('gp_instr');
      const voiceChk = document.getElementById('gp_voice');
      const volSl = document.getElementById('gp_vol');

      // Si hay startPos y está lejos del inicio de la ruta, arrancamos en seekStart
      const routeStart = coords[0];
      let vehicleLatLng = startPos && distanceMeters(startPos, routeStart) > SNAP_METERS
        ? startPos
        : routeStart;

      // Vehículo ROJO
      const vehicle = L.circleMarker(coords[0], {
        radius: 6, color: 'red', fillColor: 'red', fillOpacity: 1
      }).addTo(map);

      // Si estamos lejos del inicio → modo búsqueda del inicio
      if (distanceMeters(vehicleLatLng, routeStart) > SNAP_METERS && SEEK_START_ALWAYS) {
        mode = 'seekStart';
      }


      let nextTurnMarker = null;
      let popupTimer = null;
      if (prog) prog.textContent = "0 / " + (coords.length - 1);

      // ====== TTS ======
      const tts = { enabled: true, volume: 1, rate: 1, pitch: 1, voice: null, lastUtterance: "" };

      function announceSeekStart(force = false) {
        const d = distanceMeters([vehicle.getLatLng().lat, vehicle.getLatLng().lng], routeStart);
        const msg = `Dirígete al inicio de la ruta a ${Math.round(d)} metros`;
        if (instr) instr.textContent = `Próxima maniobra: ${msg}`;
        setNextTurnMarker(routeStart[0], routeStart[1], "Inicio de la ruta");
        if (force) speak(msg);
      }


      function pickSpanishVoice() {
        const voices = (window.speechSynthesis && window.speechSynthesis.getVoices())
          || [];
        const prefer = voices.find(v => /es-419|es_ES|es-ES/i.test(v.lang))
          || voices.find(v => /^es/i.test(v.lang))
          || voices[0] || null;
        tts.voice = prefer || null;
      }
      if ('speechSynthesis' in window) {
        pickSpanishVoice();
        // algunos navegadores cargan voces asíncronamente
        window.speechSynthesis.onvoiceschanged = pickSpanishVoice;
      }

      function speak(text) {
        if (!('speechSynthesis' in window)) return;
        if (!tts.enabled || !text) return;
        if (text === tts.lastUtterance) return;
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.volume = tts.volume; u.rate = tts.rate; u.pitch = tts.pitch;
        if (tts.voice) u.voice = tts.voice;
        window.speechSynthesis.speak(u);
        tts.lastUtterance = text;
      }

      if (voiceChk) voiceChk.addEventListener('change', () => {
        tts.enabled = !!voiceChk.checked;
        if (!tts.enabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
      });
      if (volSl) volSl.addEventListener('input', () => {
        tts.volume = parseFloat(volSl.value || '1') || 1;
      });

      // ====== Pop-up único con autocierre ======
      function setNextTurnMarker(lat, lon, text) {
        if (typeof lat !== 'number' || typeof lon !== 'number') return;
        if (!nextTurnMarker) {
          nextTurnMarker = L.marker([lat, lon]).addTo(map);
        } else {
          nextTurnMarker.setLatLng([lat, lon]);
        }
        nextTurnMarker.bindPopup(text, { autoClose: true, closeOnClick: false }).openPopup();
        if (popupTimer) clearTimeout(popupTimer);
        popupTimer = setTimeout(() => {
          if (nextTurnMarker) nextTurnMarker.closePopup();
        }, 5000);
      }

      // ====== Lógica por distancia ======
      function haversineMeters(a, b) {
        const R = 6371000;
        const toRad = x => x * Math.PI / 180;
        const [lat1, lon1] = a, [lat2, lon2] = b;
        const dLat = toRad(lat2 - lat1);
        const dLon = toRad(lon2 - lon1);
        const s1 = Math.sin(dLat / 2), s2 = Math.sin(dLon / 2);
        const aa = s1 * s1 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * s2 * s2;
        return 2 * R * Math.atan2(Math.sqrt(aa), Math.sqrt(1 - aa));
      }

      function toRad(x) { return x * Math.PI / 180; }

      function distanceMeters(a, b) {
        const R = 6371000;
        const [lat1, lon1] = a, [lat2, lon2] = b;
        const dLat = toRad(lat2 - lat1);
        const dLon = toRad(lon2 - lon1);
        const s1 = Math.sin(dLat / 2), s2 = Math.sin(dLon / 2);
        const aa = s1 * s1 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * s2 * s2;
        return 2 * R * Math.atan2(Math.sqrt(aa), Math.sqrt(1 - aa));
      }

      function moveTowards(from, to, meters) {
        // avanza en línea recta 'meters' hacia 'to' (aprox, válido para distancias cortas)
        const [lat1, lon1] = from, [lat2, lon2] = to;
        const d = distanceMeters(from, to);
        if (d <= meters || d === 0) return to.slice();
        const frac = meters / d;
        const lat = lat1 + (lat2 - lat1) * frac;
        const lon = lon1 + (lon2 - lon1) * frac;
        return [lat, lon];
      }


      function nextManeuverFromIndex(i) {
        for (const m of moves) if (m.idx >= i) return m;
        return null;
      }

      function updateInstructionByDistance(force = false) {
        const next = nextManeuverFromIndex(idx);
        if (!next) {
          if (instr) instr.textContent = "Próxima maniobra: Llegando al destino";
          return;
        }
        const here = coords[idx];
        const there = [next.lat, next.lon];
        const d = haversineMeters(here, there);

        const phrase = next.voice || next.text || "Sigue recto";
        if (instr) instr.textContent = `Próxima maniobra: ${phrase} (${Math.round(d)} m)`;
        setNextTurnMarker(next.lat, next.lon, phrase);

        if (force) { speak(phrase); return; }

        // Avisos a 200/80/20 m (una sola vez cada uno)
        for (const thr of announceDists) {
          if (d <= thr && !next._announced[thr]) {
            next._announced[thr] = true;
            speak(`${phrase} en ${thr} metros`);
            break;
          }
        }
        // Marcamos pasada al estar <10 m
        if (d < 10 && !next._announced.passed) {
          next._announced.passed = true;
        }
      }

      function step() {
        const speedKmh = parseFloat(document.getElementById('gp_speed').value || '40');
        const tickMs = parseFloat(document.getElementById('gp_tick').value || '100');
        const mPerTick = (speedKmh * 1000 / 3600) * (tickMs / 1000);

        if (mode === 'seekStart') {
          // avanzar el marcador hacia el inicio
          const cur = [vehicle.getLatLng().lat, vehicle.getLatLng().lng];
          const nxt = moveTowards(cur, routeStart, mPerTick);
          vehicle.setLatLng(nxt);
          if (autoPan) map.panTo(nxt, { animate: true });

          const d = distanceMeters(nxt, routeStart);
          announceSeekStart(false);
          if (d <= SNAP_METERS) {
            // alcanzamos el inicio → comenzar ruta
            mode = 'onRoute';
            vehicle.setLatLng(routeStart);
            map.panTo(routeStart, { animate: true });
            speak("Inicio de ruta alcanzado. Comenzando trayecto.");
            // inicializa playback normal
            if (prog) prog.textContent = "0 / " + (coords.length - 1);
            updateInstructionByDistance(true);
          }
          return; // no seguimos con lógica de idx hasta estar en onRoute
        }

        // ======== LÓGICA NORMAL SOBRE LA RUTA ========
        const stepMeters = 10.0;
        const pointsToAdvance = (mPerTick / stepMeters) + fracCarry;
        const adv = Math.floor(pointsToAdvance);
        fracCarry = pointsToAdvance - adv;

        if (adv > 0) {
          idx = Math.min(idx + adv, coords.length - 1);
          vehicle.setLatLng(coords[idx]);
          if (autoPan) map.panTo(coords[idx], { animate: true });
          if (prog) prog.textContent = idx + " / " + (coords.length - 1);
          updateInstructionByDistance(false);
          if (idx >= coords.length - 1) stop();
        }
      }


      function play() {
        if (timer) return;
        const tickMs = parseFloat(document.getElementById('gp_tick').value || '100');
        timer = setInterval(step, tickMs);
      }
      function stop() {
        if (timer) { clearInterval(timer); timer = null; }
      }
      function reset() {
        stop(); idx = 0; fracCarry = 0;
        if (startPos) {
          vehicle.setLatLng(startPos);
          map.panTo(startPos, { animate: true });
          mode = (distanceMeters(startPos, routeStart) > SNAP_METERS && SEEK_START_ALWAYS) ? 'seekStart' : 'onRoute';
        } else {
          vehicle.setLatLng(routeStart);
          map.panTo(routeStart, { animate: true });
          mode = 'onRoute';
        }
        if (prog) prog.textContent = "0 / " + (coords.length - 1);
        tts.lastUtterance = "";
        for (const m of moves) m._announced = { 200: false, 80: false, 20: false, passed: false };
        if (mode === 'seekStart') announceSeekStart(true); else updateInstructionByDistance(true);
      }


      document.getElementById('gp_play').onclick = e => { e.preventDefault(); play(); };
      document.getElementById('gp_pause').onclick = e => { e.preventDefault(); stop(); };
      document.getElementById('gp_reset').onclick = e => { e.preventDefault(); reset(); };

      // Primer mensaje
      updateInstructionByDistance(true);

    } catch (err) {
      console.error('GPS Player error:', err);
    }
  }

  if (document.readyState === 'loading') {
    window.addEventListener('load', start);
  } else {
    start();
  }
})();
