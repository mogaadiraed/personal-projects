// Beep + spoken alert, once per alert id. Runs in the page itself (not an iframe), so the tap on "Start trip"
// (or any tap) unlocks audio, as browsers require. core/ui.py signal() writes the markers this script watches.
(function(){
  if (window.__alamaAudio) return; window.__alamaAudio = true;
  var ctx = null, spoken = {};
  try { (JSON.parse(sessionStorage.getItem('alamaSpoken') || '[]')).forEach(function(i){ spoken[i] = 1; }); } catch(e) {}
  function ac(){ var C = window.AudioContext || window.webkitAudioContext; if (!C) return null;
    if (!ctx) ctx = new C(); if (ctx.state === 'suspended') ctx.resume(); return ctx; }
  document.addEventListener('pointerdown', function(){ ac(); }, {passive:true});
  function beep(level){ var c = ac(); if (!c) return;
    var n = level === 'critical' ? 3 : level === 'warning' ? 2 : 1, f = level === 'critical' ? 1040 : level === 'warning' ? 880 : 660;
    for (var i = 0; i < n; i++){ var o = c.createOscillator(), g = c.createGain(), t = c.currentTime + i * 0.22;
      o.frequency.value = f; o.connect(g); g.connect(c.destination);
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.15, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
      o.start(t); o.stop(t + 0.2); } }
  function say(text){ if (!('speechSynthesis' in window)) return; var u = new SpeechSynthesisUtterance(text); u.lang = 'en-GB'; window.speechSynthesis.speak(u); }
  window.__alamaPlayed = 0;
  setInterval(function(){
    document.querySelectorAll('[data-alama-alert]').forEach(function(el){
      var id = el.getAttribute('data-id'); if (!id || spoken[id]) return; spoken[id] = 1;
      try { sessionStorage.setItem('alamaSpoken', JSON.stringify(Object.keys(spoken).slice(-300))); } catch(e) {}
      if (Date.now() - (+el.getAttribute('data-ts') || 0) > 6000) return;          // too old: do not replay
      window.__alamaPlayed++;
      if (el.getAttribute('data-sound') === '1') beep(el.getAttribute('data-level'));
      var s = el.getAttribute('data-say');
      if (el.getAttribute('data-voice') === '1' && s) setTimeout(function(){ say(s); }, 450);
    });
  }, 300);
})();
