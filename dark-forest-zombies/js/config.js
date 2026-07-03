/* Der Finsterwald — game configuration */
window.G = window.G || {};

G.conf = {
  playerHeight: 1.7,
  playerRadius: 0.35,
  walkSpeed: 5.0,
  sprintSpeed: 7.6,
  adsSpeedMult: 0.55,
  gravity: 22,
  jumpVel: 7.0,
  maxHealth: 100,
  jugHealth: 250,
  regenDelay: 3.6,   // seconds after last hit
  regenRate: 55,     // hp per second
  zombieHitDamage: 30,
  startPoints: 500,
  maxZombiesAlive: 24,
  boardRepairPoints: 10,
  boardsPerBarrier: 6,
  grenadeMax: 4,
  grenadesPerRound: 2,
  boxCost: 950,
  papCost: 5000,
  interactDist: 2.6,
};

/* round scaling — WaW-flavoured */
G.conf.zombieHealth = function (round) {
  if (round < 10) return 100 + round * 50;            // 150 @1 … 550 @9
  return Math.round(550 * Math.pow(1.1, round - 9));
};
G.conf.zombiesInRound = function (round) {
  return Math.min(120, Math.round(5 + round * 3.2 + Math.pow(round, 1.45) * 0.35));
};
G.conf.spawnDelay = function (round) {
  return Math.max(0.55, 2.4 - round * 0.12);
};

/* ---------------- weapons ---------------- */
/* kind: pistol|rifle|smg|shotgun|mg|ray  (drives sound + viewmodel) */
G.WEAPONS = {
  m1911:    { id:'m1911',  name:'M1911',        kind:'pistol',  auto:false, dmg:30,  headMult:3.0, mag:8,  reserve:32,  delay:0.16, reloadT:1.3, pellets:1, spread:0.012, papName:'Hexed M1911' },
  kar98k:   { id:'kar98k', name:'Kar98k',       kind:'rifle',   auto:false, dmg:110, headMult:4.0, mag:5,  reserve:50,  delay:1.05, reloadT:2.6, pellets:1, spread:0.004, papName:'Hexed Kar98k' },
  carbine:  { id:'carbine',name:'M1 Carbine',   kind:'rifle',   auto:false, dmg:45,  headMult:2.8, mag:15, reserve:120, delay:0.14, reloadT:1.9, pellets:1, spread:0.009, papName:'Hexed Carbine' },
  trench:   { id:'trench', name:'Trench Gun',   kind:'shotgun', auto:false, dmg:22,  headMult:1.6, mag:6,  reserve:54,  delay:0.85, reloadT:2.8, pellets:8, spread:0.05,  papName:'Hexed Trench Gun', range:18 },
  thompson: { id:'thompson',name:'Thompson',    kind:'smg',     auto:true,  dmg:32,  headMult:2.5, mag:20, reserve:200, delay:0.095,reloadT:2.2, pellets:1, spread:0.02,  papName:'Hexed Thompson' },
  bar:      { id:'bar',    name:'BAR',          kind:'mg',      auto:true,  dmg:48,  headMult:2.5, mag:20, reserve:160, delay:0.12, reloadT:2.6, pellets:1, spread:0.018, papName:'Hexed BAR' },
  mg42:     { id:'mg42',   name:'MG42',         kind:'mg',      auto:true,  dmg:42,  headMult:2.2, mag:50, reserve:200, delay:0.055,reloadT:3.6, pellets:1, spread:0.03,  papName:'Hexed MG42' },
  ppsh:     { id:'ppsh',   name:'PPSh-41',      kind:'smg',     auto:true,  dmg:26,  headMult:2.5, mag:71, reserve:284, delay:0.05, reloadT:3.0, pellets:1, spread:0.026, papName:'Hexed PPSh-41' },
  raygun:   { id:'raygun', name:'Ray Gun',      kind:'ray',     auto:false, dmg:1000,headMult:1.0, mag:20, reserve:160, delay:0.24, reloadT:2.8, pellets:1, spread:0.004, papName:'Witchfire Ray Gun', projectile:true },
};

/* wall buys: weapon id -> cost (placed by world.js) */
G.WALLBUYS = {
  kar98k: 200,
  carbine: 600,
  trench: 1200,
  thompson: 1500,
  bar: 1800,
};

/* mystery box pool */
G.BOX_POOL = ['kar98k','carbine','trench','thompson','bar','mg42','ppsh','raygun'];

/* pack-a-punch transform */
G.papApply = function (w) {
  return Object.assign({}, w, {
    name: w.papName || ('Hexed ' + w.name),
    dmg: Math.round(w.dmg * 2.5),
    mag: Math.round(w.mag * 1.5),
    reserve: w.reserve * 2,
    papped: true,
  });
};

/* ---------------- perks ---------------- */
G.PERKS = {
  quickrevive: { id:'quickrevive', name:'Quick Revive',  cost:1500, color:'#5ec7e8', letter:'Q' },
  juggernog:   { id:'juggernog',   name:'Juggernog',     cost:2500, color:'#d43a2f', letter:'J' },
  speedcola:   { id:'speedcola',   name:'Speed Cola',    cost:3000, color:'#3fae49', letter:'S' },
  doubletap:   { id:'doubletap',   name:'Double Tap',    cost:2000, color:'#e8a33d', letter:'D' },
};

/* points */
G.POINTS = { hit:10, kill:60, headshotKill:100, meleeKill:130, grenadeKill:50, board:10 };
