// player.js
(function () {
  function start() {
    try {
      const cfg = window.__PLAYER_CONFIG || {};
      const map = window[cfg.mapVarName];
      const coords = cfg.coords || [];
      const moves = cfg.moves || [];

      if (!map || !coords || coords.length < 2) return;

      let idx = 0, timer = null, fracCarry = 0;
      const stepMeters = 10.0;
      const autoPan = true;

      const prog = document.getElementById('gp_prog');
      const instr = document.getElementById('gp_instr');
      const voiceChk = document.getElementById('gp_voice');
      const volSl = document.getElementById('gp_vol');

      // Vehículo ROJO
      const vehicle = L.circleMarker(coords[0], {
        radius: 6, color: 'red', fillColor: 'red', fillOpacity: 1
      }).addTo(map);

      let nextTurnMarker = null;
      let popupTimer = null;
      if (prog) prog.textContent = "0 / " + (coords.length - 1);

      // ====== TTS ======
      const tts = { enabled: true, volume: 1, rate: 1, pitch: 1, voice: null, lastUtterance: "" };

      function pickSpanishVoice() {
        const voices = window.speechSynthesis.getVoices() || [];
        const prefer = voices.find(v => /es-419|es_ES|es-ES/i.test(v.lang))
          || voices.find(v => /^es/i.test(v.lang))
          || voices[0] || null;
        tts.voice = prefer || null;
      }
      if ('speechSynthesis' in window) {
        pickSpanishVoice();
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

      // Popup único con autocierre
      function setNextTurnMarker(lat, lon, text) {
        if (!lat || !lon) return;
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

      function updateInstruction(force = false) {
        if (!moves || moves.length === 0) {
          if (instr) instr.innerHTML = "Próxima maniobra: <em>Sin próximas instrucciones</em>";
          return;
        }
        const next = moves.find(m => m.idx >= idx + 1) || moves.find(m => m.idx > idx);
        if (next) {
          const phrase = next.voice || next.text || "Sigue recto";
          if (instr) instr.textContent = "Próxima maniobra: " + phrase;
          setNextTurnMarker(next.lat, next.lon, phrase);
          if (force) speak(phrase);
        } else {
          if (instr) instr.textContent = "Próxima maniobra: Llegando al destino";
          if (nextTurnMarker) nextTurnMarker.closePopup();
        }
      }

      function step() {
        const speedKmh = parseFloat(document.getElementById('gp_speed').value || '40');
        const tickMs = parseFloat(document.getElementById('gp_tick').value || '100');
        const mPerTick = (speedKmh * 1000 / 3600) * (tickMs / 1000);
        const pointsToAdvance = (mPerTick / stepMeters) + fracCarry;

        const adv = Math.floor(pointsToAdvance);
        fracCarry = pointsToAdvance - adv;

        if (adv > 0) {
          const prevIdx = idx;
          idx = Math.min(idx + adv, coords.length - 1);
          vehicle.setLatLng(coords[idx]);
          if (autoPan) map.panTo(coords[idx], { animate: true });
          if (prog) prog.textContent = idx + " / " + (coords.length - 1);

          if (moves && moves.some(m => idx >= m.idx && prevIdx < m.idx)) {
            updateInstruction(true);
          } else {
            updateInstruction(false);
          }

          if (idx >= coords.length - 1) stop();
        }
      }

      function play() {
        if (timer) return;
        const tickMs = parseFloat(document.getElementById('gp_tick').value || '100');
        timer = setInterval(step, tickMs);
      }
      function stop() { if (timer) { clearInterval(timer); timer = null; } }
      function reset() {
        stop(); idx = 0; fracCarry = 0;
        vehicle.setLatLng(coords[0]);
        map.panTo(coords[0], { animate: true });
        if (prog) prog.textContent = "0 / " + (coords.length - 1);
        tts.lastUtterance = "";
        updateInstruction(true);
      }

      document.getElementById('gp_play').onclick = e => { e.preventDefault(); play(); };
      document.getElementById('gp_pause').onclick = e => { e.preventDefault(); stop(); };
      document.getElementById('gp_reset').onclick = e => { e.preventDefault(); reset(); };

      updateInstruction(true);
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
