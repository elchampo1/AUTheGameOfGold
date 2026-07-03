/* Der Finsterwald — procedural sound engine (WebAudio, no assets) */
window.G = window.G || {};

G.sfx = (function () {
  let ctx = null, master = null, noiseBuf = null;
  let started = false;

  function init() {
    if (started) return;
    started = true;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    master = ctx.createGain();
    master.gain.value = 0.55;
    master.connect(ctx.destination);
    // white noise buffer, 2s
    noiseBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = noiseBuf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    startAmbience();
  }
  function resume() { if (ctx && ctx.state === 'suspended') ctx.resume(); }

  function now() { return ctx ? ctx.currentTime : 0; }

  function env(g, t0, a, peak, dec, sus) {
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.linearRampToValueAtTime(peak, t0 + a);
    g.gain.exponentialRampToValueAtTime(Math.max(sus || 0.0001, 0.0001), t0 + a + dec);
  }

  function noise(t0, dur, peak, freq, q, type) {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuf; src.loop = true;
    const f = ctx.createBiquadFilter();
    f.type = type || 'lowpass'; f.frequency.value = freq; f.Q.value = q || 0.7;
    const g = ctx.createGain();
    env(g, t0, 0.004, peak, dur);
    src.connect(f); f.connect(g); g.connect(master);
    src.start(t0); src.stop(t0 + dur + 0.15);
    return f;
  }

  function tone(t0, dur, peak, f0, f1, type, dest) {
    const o = ctx.createOscillator();
    o.type = type || 'sine';
    o.frequency.setValueAtTime(f0, t0);
    if (f1 !== undefined && f1 !== null) o.frequency.exponentialRampToValueAtTime(Math.max(f1, 1), t0 + dur);
    const g = ctx.createGain();
    env(g, t0, 0.005, peak, dur);
    o.connect(g); g.connect(dest || master);
    o.start(t0); o.stop(t0 + dur + 0.1);
    return o;
  }

  /* ------------ weapon sounds ------------ */
  function shot(kind, vol) {
    if (!ctx) return;
    const t = now(); vol = vol === undefined ? 1 : vol;
    switch (kind) {
      case 'pistol':
        noise(t, 0.09, 0.5 * vol, 2400); tone(t, 0.07, 0.35 * vol, 190, 60, 'square'); break;
      case 'rifle':
        noise(t, 0.16, 0.7 * vol, 1600); tone(t, 0.13, 0.5 * vol, 130, 40, 'sawtooth');
        noise(t + 0.05, 0.35, 0.12 * vol, 500); break;
      case 'smg':
        noise(t, 0.06, 0.42 * vol, 2800); tone(t, 0.05, 0.3 * vol, 220, 80, 'square'); break;
      case 'shotgun':
        noise(t, 0.22, 0.85 * vol, 1100); tone(t, 0.18, 0.6 * vol, 95, 35, 'sawtooth');
        noise(t + 0.08, 0.4, 0.15 * vol, 400); break;
      case 'mg':
        noise(t, 0.08, 0.55 * vol, 2000); tone(t, 0.06, 0.42 * vol, 150, 55, 'sawtooth'); break;
      case 'ray':
        tone(t, 0.18, 0.4 * vol, 1400, 220, 'sawtooth');
        tone(t, 0.14, 0.25 * vol, 2100, 500, 'square'); break;
    }
  }
  function dryFire() { if (!ctx) return; const t = now(); tone(t, 0.04, 0.25, 900, 500, 'square'); }
  function reload(stage) {
    if (!ctx) return; const t = now();
    if (stage === 0) { noise(t, 0.05, 0.3, 1800, 2, 'bandpass'); tone(t, 0.04, 0.2, 500, 300, 'square'); }
    else { noise(t, 0.06, 0.35, 2400, 2, 'bandpass'); tone(t, 0.05, 0.25, 700, 420, 'square'); }
  }
  function knife() { if (!ctx) return; const t = now(); noise(t, 0.12, 0.35, 3500, 3, 'bandpass'); }
  function explosion() {
    if (!ctx) return; const t = now();
    const f = noise(t, 1.1, 1.0, 3000);
    f.frequency.setValueAtTime(3000, t); f.frequency.exponentialRampToValueAtTime(120, t + 0.9);
    tone(t, 0.7, 0.7, 90, 28, 'sine');
  }
  function bounce() { if (!ctx) return; tone(now(), 0.05, 0.18, 320, 180, 'square'); }
  function rayExplode() {
    if (!ctx) return; const t = now();
    tone(t, 0.4, 0.5, 900, 90, 'sawtooth'); noise(t, 0.5, 0.5, 1500);
  }

  /* ------------ zombie / hit sounds ------------ */
  function moan(dist) {
    if (!ctx) return;
    const t = now();
    const v = Math.max(0.02, 0.5 * (1 - Math.min(dist / 42, 1)));
    const base = 68 + Math.random() * 60;
    const dur = 0.9 + Math.random() * 1.1;
    const f = ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 520; f.connect(master);
    const g = ctx.createGain(); env(g, t, 0.22, v, dur); g.connect(f);
    const o1 = ctx.createOscillator(); o1.type = 'sawtooth';
    o1.frequency.setValueAtTime(base, t);
    o1.frequency.linearRampToValueAtTime(base * (0.6 + Math.random() * 0.3), t + dur);
    const o2 = ctx.createOscillator(); o2.type = 'sawtooth'; o2.frequency.value = base * 1.02;
    o1.connect(g); o2.connect(g);
    o1.start(t); o2.start(t); o1.stop(t + dur + 0.3); o2.stop(t + dur + 0.3);
  }
  function attackGrowl(dist) {
    if (!ctx) return; const t = now();
    const v = Math.max(0.05, 0.6 * (1 - Math.min(dist / 20, 1)));
    tone(t, 0.35, v, 180, 60, 'sawtooth');
    noise(t, 0.3, v * 0.7, 900, 1.5, 'bandpass');
  }
  function fleshHit() { if (!ctx) return; const t = now(); noise(t, 0.08, 0.4, 700, 1.2, 'bandpass'); tone(t, 0.05, 0.2, 160, 70, 'sine'); }
  function headPop() { if (!ctx) return; const t = now(); noise(t, 0.15, 0.55, 500, 1, 'bandpass'); tone(t, 0.1, 0.3, 120, 40, 'sine'); }
  function playerHurt() {
    if (!ctx) return; const t = now();
    noise(t, 0.2, 0.5, 600, 1, 'bandpass'); tone(t, 0.25, 0.4, 200, 70, 'sawtooth');
  }
  function heartbeat() {
    if (!ctx) return; const t = now();
    tone(t, 0.09, 0.5, 55, 40, 'sine'); tone(t + 0.16, 0.08, 0.35, 50, 38, 'sine');
  }

  /* ------------ purchases / systems ------------ */
  function cash() { if (!ctx) return; const t = now(); tone(t, 0.07, 0.3, 950, null, 'square'); tone(t + 0.08, 0.12, 0.3, 1420, null, 'square'); }
  function deny() { if (!ctx) return; const t = now(); tone(t, 0.16, 0.3, 220, 150, 'square'); }
  function board() { if (!ctx) return; const t = now(); noise(t, 0.06, 0.45, 1400, 2, 'bandpass'); tone(t, 0.05, 0.3, 240, 150, 'square'); noise(t + 0.07, 0.05, 0.3, 1800, 2, 'bandpass'); }
  function boardRip() { if (!ctx) return; const t = now(); noise(t, 0.2, 0.4, 800, 1.4, 'bandpass'); tone(t, 0.15, 0.25, 300, 90, 'sawtooth'); }
  function perkJingle() {
    if (!ctx) return; const t = now();
    const seq = [523, 659, 784, 1047];
    seq.forEach((f, i) => tone(t + i * 0.13, 0.22, 0.25, f, null, 'triangle'));
    tone(t, 0.6, 0.12, 130, null, 'sine');
  }
  function powerOn() {
    if (!ctx) return; const t = now();
    tone(t, 1.4, 0.35, 40, 90, 'sawtooth');
    noise(t, 0.4, 0.3, 300);
    [220, 330, 440].forEach((f, i) => tone(t + 0.5 + i * 0.18, 0.3, 0.18, f, null, 'triangle'));
  }
  function boxOpen() {
    if (!ctx) return; const t = now();
    noise(t, 0.3, 0.3, 700, 2, 'bandpass');
    for (let i = 0; i < 8; i++) tone(t + 0.1 + i * 0.28, 0.24, 0.13, 700 + Math.random() * 900, null, 'triangle');
  }
  function boxSettle() { if (!ctx) return; const t = now(); tone(t, 0.3, 0.25, 880, null, 'triangle'); tone(t + 0.14, 0.4, 0.25, 1320, null, 'triangle'); }
  function teddy() {
    if (!ctx) return; const t = now();
    [660, 550, 440, 330].forEach((f, i) => tone(t + i * 0.22, 0.35, 0.22, f, f * 0.94, 'triangle'));
    // eerie laugh-ish gliss
    tone(t + 1.0, 1.2, 0.15, 900, 240, 'sawtooth');
  }
  function papSound() {
    if (!ctx) return; const t = now();
    noise(t, 0.4, 0.3, 500, 1.5, 'bandpass');
    tone(t, 2.4, 0.15, 70, 130, 'sawtooth');
    for (let i = 0; i < 6; i++) tone(t + 0.3 + i * 0.35, 0.25, 0.14, 300 + i * 130, null, 'square');
    tone(t + 2.4, 0.5, 0.3, 523, null, 'triangle'); tone(t + 2.55, 0.6, 0.3, 784, null, 'triangle');
  }
  function roundStart(r) {
    if (!ctx) return; const t = now();
    tone(t, 2.2, 0.3, 55, 38, 'sawtooth');
    tone(t + 0.2, 1.6, 0.16, 110, 82, 'sawtooth');
    noise(t, 1.8, 0.1, 240);
  }
  function roundEnd() {
    if (!ctx) return; const t = now();
    [392, 311, 262].forEach((f, i) => tone(t + i * 0.5, 0.9, 0.16, f, null, 'triangle'));
  }
  function gameOverSting() {
    if (!ctx) return; const t = now();
    tone(t, 3.2, 0.35, 90, 30, 'sawtooth');
    tone(t + 0.3, 2.6, 0.2, 135, 45, 'sawtooth');
    noise(t, 2.5, 0.15, 300);
  }

  /* ------------ ambience ------------ */
  let ambNodes = [];
  function startAmbience() {
    // wind: looped noise through slowly-wobbling lowpass
    const src = ctx.createBufferSource(); src.buffer = noiseBuf; src.loop = true;
    const f = ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 260; f.Q.value = 0.6;
    const g = ctx.createGain(); g.gain.value = 0.06;
    const lfo = ctx.createOscillator(); lfo.frequency.value = 0.07;
    const lfoG = ctx.createGain(); lfoG.gain.value = 130;
    lfo.connect(lfoG); lfoG.connect(f.frequency);
    src.connect(f); f.connect(g); g.connect(master);
    src.start(); lfo.start();
    ambNodes = [src, lfo];
    scheduleCreepy();
  }
  function scheduleCreepy() {
    if (!ctx) return;
    const wait = 6 + Math.random() * 14;
    setTimeout(() => {
      if (!ctx) return;
      const t = now(); const pick = Math.random();
      if (pick < 0.4) { // distant crow / owl
        tone(t, 0.18, 0.05, 700 + Math.random() * 300, 500, 'square');
        tone(t + 0.25, 0.15, 0.04, 750, 520, 'square');
      } else if (pick < 0.7) { // branch crack
        noise(t, 0.05, 0.12, 2600, 3, 'bandpass');
      } else { // low forest groan
        tone(t, 2.2, 0.05, 70, 48, 'sawtooth');
      }
      scheduleCreepy();
    }, wait * 1000);
  }

  return {
    init, resume, shot, dryFire, reload, knife, explosion, bounce, rayExplode,
    moan, attackGrowl, fleshHit, headPop, playerHurt, heartbeat,
    cash, deny, board, boardRip, perkJingle, powerOn,
    boxOpen, boxSettle, teddy, papSound, roundStart, roundEnd, gameOverSting
  };
})();
