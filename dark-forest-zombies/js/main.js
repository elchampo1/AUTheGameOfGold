/* Der Finsterwald — main: player, input, HUD, interaction, game loop */
window.G = window.G || {};

(function () {
  const three = window.THREE;

  /* ================= renderer / scene / camera ================= */
  const renderer = new three.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = three.PCFSoftShadowMap;
  // linear pipeline: canvas-authored dark palette renders as authored (keeps the night truly dark)
  renderer.domElement.id = 'glcanvas';
  document.body.appendChild(renderer.domElement);

  const scene = new three.Scene();
  const camera = new three.PerspectiveCamera(75, window.innerWidth / window.innerHeight, 0.05, 800);
  scene.add(camera);

  G.scene = scene;
  G.camera = camera;
  G.renderer = renderer;
  G.time = 0;

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  /* flashlight */
  const flash = new three.SpotLight(0xfff0c8, 1.9, 60, 0.5, 0.5, 1.2);
  camera.add(flash);
  flash.position.set(0.12, -0.08, 0.05);
  const flashTarget = new three.Object3D();
  flashTarget.position.set(0, 0, -10);
  camera.add(flashTarget);
  flash.target = flashTarget;

  /* ================= player ================= */
  const player = {
    pos: new three.Vector3(0, 0, 19),
    vel: new three.Vector3(),
    yVel: 0,
    onGround: true,
    yaw: 0, pitch: 0,
    health: G.conf.maxHealth,
    maxHealth: G.conf.maxHealth,
    points: G.conf.startPoints,
    totalEarned: 0,
    kills: 0,
    grenades: 2,
    perks: {},            // id -> true
    qrCharges: 0,
    qrBought: 0,
    lastHitT: -99,
    invulnT: 0,
    moving: false,
    speed2d: 0,
    sprinting: false,
    dead: false,
    addPoints(n) {
      player.points += n;
      player.totalEarned += n;
      ui.updatePoints();
      ui.pointPop('+' + n);
    },
    spend(n) {
      if (player.points < n) return false;
      player.points -= n;
      ui.updatePoints();
      ui.pointPop('-' + n, true);
      return true;
    },
    hurt(dmg) {
      if (player.dead || player.invulnT > 0) return;
      player.health -= dmg;
      player.lastHitT = G.time;
      G.sfx.playerHurt();
      ui.hurtFlash();
      ui.shake(0.35);
      if (player.health <= 0) {
        if (player.qrCharges > 0) {
          player.qrCharges--;
          if (player.qrCharges <= 0) { delete player.perks.quickrevive; ui.renderPerks(); }
          player.health = player.maxHealth;
          player.invulnT = 2.5;
          ui.message('Quick Revive drags you back…', '#5ec7e8');
          G.sfx.perkJingle();
        } else {
          gameOver();
        }
      }
    },
  };
  G.player = player;

  /* ================= input ================= */
  const keys = {};
  let locked = false;
  let started = false;
  let paused = false;
  let fDown = false;

  const canvas = renderer.domElement;

  document.addEventListener('pointerlockchange', () => {
    locked = document.pointerLockElement === canvas;
    if (!locked && started && !player.dead) {
      paused = true;
      show('paused', true);
    } else if (locked) {
      paused = false;
      show('paused', false);
    }
  });

  function requestLock() { canvas.requestPointerLock(); }

  document.addEventListener('mousemove', (e) => {
    if (!locked || player.dead) return;
    const sens = 0.0021;
    player.yaw -= e.movementX * sens;
    player.pitch -= e.movementY * sens;
    player.pitch = Math.max(-1.45, Math.min(1.45, player.pitch));
  });

  document.addEventListener('mousedown', (e) => {
    if (!locked || player.dead || !started) return;
    if (e.button === 0) G.weapons.firing = true;
    if (e.button === 2) G.weapons.ads = true;
  });
  document.addEventListener('mouseup', (e) => {
    if (e.button === 0) G.weapons.firing = false;
    if (e.button === 2) G.weapons.ads = false;
  });
  document.addEventListener('contextmenu', (e) => e.preventDefault());
  document.addEventListener('wheel', () => {
    if (!locked || player.dead) return;
    if (G.weapons.slots.length > 1) G.weapons.switchWeapon(1 - G.weapons.cur);
  });

  document.addEventListener('keydown', (e) => {
    keys[e.code] = true;
    if (!locked || player.dead) return;
    switch (e.code) {
      case 'KeyR': G.weapons.reload(); break;
      case 'KeyV': G.weapons.knife(); break;
      case 'KeyG': G.weapons.throwGrenade(); break;
      case 'Digit1': G.weapons.switchWeapon(0); break;
      case 'Digit2': G.weapons.switchWeapon(1); break;
      case 'KeyF': if (!fDown) { fDown = true; interactPress(); } break;
    }
  });
  document.addEventListener('keyup', (e) => {
    keys[e.code] = false;
    if (e.code === 'KeyF') fDown = false;
  });

  /* ================= UI ================= */
  const $ = (id) => document.getElementById(id);
  function show(id, on) { $(id).style.display = on ? 'flex' : 'none'; }

  const ui = {
    hurtT: 0,
    shakeT: 0,
    updatePoints() { $('points').textContent = player.points; },
    pointPop(text, neg) {
      const el = document.createElement('div');
      el.className = 'pop' + (neg ? ' neg' : '');
      el.textContent = text;
      el.style.left = (Math.random() * 60) + 'px';
      $('pointPops').appendChild(el);
      setTimeout(() => el.remove(), 900);
    },
    updateWeapon() {
      const s = G.weapons.currentSlot();
      if (!s) return;
      $('weaponName').textContent = s.def.name;
      $('ammo').innerHTML = s.ammo + ' <span class="reserve">/ ' + s.reserve + '</span>';
      $('ammo').className = (s.ammo === 0 ? 'low' : '');
      $('grenades').textContent = '✸ ×' + player.grenades;
    },
    setRound(r) {
      const tally = $('tally'), num = $('roundNum');
      if (r <= 5) {
        num.style.display = 'none';
        tally.style.display = 'flex';
        tally.innerHTML = '';
        for (let i = 1; i <= r; i++) {
          const t = document.createElement('div');
          t.className = 'tick' + (i === 5 ? ' slash' : '');
          tally.appendChild(t);
        }
      } else {
        tally.style.display = 'none';
        num.style.display = 'block';
        num.textContent = r;
      }
    },
    roundBanner(text, soft) {
      const b = $('roundBanner');
      b.textContent = text;
      b.style.opacity = soft ? 0.7 : 1;
      clearTimeout(ui._bt);
      ui._bt = setTimeout(() => { b.style.opacity = 0; }, soft ? 2600 : 3400);
    },
    message(text, color) {
      const m = $('message');
      m.textContent = text;
      m.style.color = color || '#ff5a4e';
      m.style.opacity = 1;
      clearTimeout(ui._mt);
      ui._mt = setTimeout(() => { m.style.opacity = 0; }, 2200);
    },
    prompt(html) {
      $('prompt').innerHTML = html || '';
    },
    hitmarker(kill) {
      const h = $('hitmarker');
      h.className = kill ? 'kill' : '';
      h.style.opacity = 1;
      clearTimeout(ui._ht);
      ui._ht = setTimeout(() => { h.style.opacity = 0; }, 90);
    },
    crossSpread: 8,
    pulseCrosshair() { ui.crossSpread = Math.min(ui.crossSpread + 7, 34); },
    updateCrosshair(dt) {
      const base = player.moving ? 13 : 8;
      ui.crossSpread += (base - ui.crossSpread) * Math.min(dt * 8, 1);
      const s = ui.crossSpread;
      const ads = G.weapons.ads ? 0.4 : 1;
      $('xh-t').style.top = (-9 - s * ads) + 'px';
      $('xh-b').style.top = (s * ads) + 'px';
      $('xh-l').style.left = (-9 - s * ads) + 'px';
      $('xh-r').style.left = (s * ads) + 'px';
      $('crosshair').style.opacity = G.weapons.ads ? 0.25 : 1;
    },
    hurtFlash() { ui.hurtT = 1; },
    shake(n) { ui.shakeT = Math.max(ui.shakeT, n); },
    renderPerks() {
      const wrap = $('perks');
      wrap.innerHTML = '';
      Object.keys(player.perks).forEach(id => {
        const p = G.PERKS[id];
        const d = document.createElement('div');
        d.className = 'perkIcon';
        d.style.background = p.color;
        d.textContent = p.letter;
        d.title = p.name;
        wrap.appendChild(d);
      });
    },
    updateOverlays(dt) {
      ui.hurtT = Math.max(0, ui.hurtT - dt * 2.2);
      const frac = player.health / player.maxHealth;
      const lowHealth = frac < 0.55 ? (1 - frac / 0.55) : 0;
      const pulse = lowHealth > 0 ? (0.75 + Math.sin(G.time * 5) * 0.25) : 0;
      $('damageVignette').style.opacity = Math.min(1, lowHealth * pulse + ui.hurtT * 0.4);
      $('hurtFlash').style.opacity = ui.hurtT * 0.85;
    },
  };
  G.ui = ui;

  /* heartbeat at low health */
  let heartT = 0;

  /* ================= interaction ================= */
  let repairT = 0;
  let currentInteract = null;

  function gatherInteract() {
    const list = [];
    const pp = player.pos;
    const maxD = G.conf.interactDist;

    G.world.gates.forEach(g2 => {
      if (g2.open) return;
      const d = Math.hypot(pp.x - g2.pos.x, pp.z - g2.pos.z);
      if (d < maxD + 0.6) list.push({
        d, prompt: `Press F to ${g2.kind === 'door' ? 'open the Door' : 'clear the Debris'} <span class="cost">[${g2.cost}]</span>`,
        act() {
          if (player.spend(g2.cost)) G.world.openGate(g2);
          else denied();
        }
      });
    });

    G.world.wallbuys.forEach(wb => {
      const d = Math.hypot(pp.x - wb.pos.x, pp.z - wb.pos.z);
      if (d >= maxD) return;
      const def = G.WEAPONS[wb.weaponId];
      const owned = G.weapons.slots.find(s => s.baseId === wb.weaponId);
      if (owned) {
        const ammoCost = owned.papped ? 4500 : Math.round(wb.cost / 2 / 10) * 10;
        if (owned.reserve >= owned.def.reserve) return;
        list.push({
          d, prompt: `Press F to buy ${def.name} Ammo <span class="cost">[${ammoCost}]</span>`,
          act() {
            if (player.spend(ammoCost)) { owned.reserve = owned.def.reserve; G.sfx.cash(); ui.updateWeapon(); }
            else denied();
          }
        });
      } else {
        list.push({
          d, prompt: `Press F to buy ${def.name} <span class="cost">[${wb.cost}]</span>`,
          act() {
            if (player.spend(wb.cost)) { G.weapons.giveWeapon(wb.weaponId, false); G.sfx.cash(); }
            else denied();
          }
        });
      }
    });

    /* grenade crate */
    const gc = G.world.grenadeCrate;
    if (gc) {
      const d = Math.hypot(pp.x - gc.pos.x, pp.z - gc.pos.z);
      if (d < maxD && player.grenades < G.conf.grenadeMax) {
        list.push({
          d, prompt: `Press F to buy Grenades <span class="cost">[${gc.cost}]</span>`,
          act() {
            if (player.spend(gc.cost)) { player.grenades = G.conf.grenadeMax; G.sfx.cash(); ui.updateWeapon(); }
            else denied();
          }
        });
      }
    }

    /* perk machines */
    G.world.perkMachines.forEach(m => {
      if (player.perks[m.perkId]) return;
      const d = Math.hypot(pp.x - m.pos.x, pp.z - m.pos.z);
      if (d >= maxD + 0.4) return;
      if (!G.world.power) {
        list.push({ d, prompt: `<span style="opacity:.75">${m.perk.name} — requires Power</span>`, act() { ui.message('The power is still off…'); G.sfx.deny(); } });
        return;
      }
      list.push({
        d, prompt: `Press F to drink ${m.perk.name} <span class="cost">[${m.perk.cost}]</span>`,
        act() {
          if (player.spend(m.perk.cost)) {
            player.perks[m.perkId] = true;
            if (m.perkId === 'juggernog') { player.maxHealth = G.conf.jugHealth; player.health = player.maxHealth; }
            if (m.perkId === 'quickrevive') { player.qrCharges = 1; player.qrBought++; }
            G.sfx.perkJingle();
            ui.renderPerks();
            ui.message(m.perk.name + '!', m.perk.color);
          } else denied();
        }
      });
    });

    /* power switch */
    const ps = G.world.powerSwitch;
    if (ps && !ps.used) {
      const d = Math.hypot(pp.x - ps.pos.x, pp.z - ps.pos.z);
      if (d < maxD) list.push({
        d, prompt: 'Press F to restore the Power',
        act() {
          G.world.setPower();
          ui.message('Power restored. The machines hum to life…', '#ffd75e');
        }
      });
    }

    /* mystery box */
    const box = G.world.box;
    if (box) {
      const bs = G.weapons.boxState();
      const bp = box.group.position;
      const d = Math.hypot(pp.x - bp.x, pp.z - bp.z);
      if (d < maxD + 0.7) {
        if (bs.state === 'idle') {
          list.push({
            d, prompt: `Press F to play the Mystery Box <span class="cost">[${G.conf.boxCost}]</span>`,
            act() {
              if (player.points >= G.conf.boxCost) { player.spend(G.conf.boxCost); G.weapons.boxUse(); }
              else denied();
            }
          });
        } else if (bs.state === 'ready') {
          const def = G.WEAPONS[bs.weapon];
          list.push({
            d, prompt: `Press F to take ${def.name} <span class="cost">[${Math.ceil(bs.timeout)}s]</span>`,
            act() { G.weapons.boxTake(); }
          });
        }
      }
    }

    /* pack-a-punch altar */
    const altar = G.world.altar;
    if (altar) {
      const d = Math.hypot(pp.x - altar.pos.x, pp.z - altar.pos.z);
      if (d < maxD + 0.8) {
        const s = G.weapons.currentSlot();
        if (!G.world.power) {
          list.push({ d, prompt: '<span style="opacity:.75">The Ancient Altar sleeps — requires Power</span>', act() { ui.message('The stones are silent…'); G.sfx.deny(); } });
        } else if (s && !s.papped && G.weapons.papState().state === 'idle') {
          list.push({
            d, prompt: `Press F to offer your ${s.def.name} to the Altar <span class="cost">[${G.conf.papCost}]</span>`,
            act() {
              if (player.spend(G.conf.papCost)) G.weapons.papUse();
              else denied();
            }
          });
        }
      }
    }

    /* barrier repair — hold F */
    G.world.barriers.forEach(b => {
      if (b.boards >= b.max) return;
      const d = Math.hypot(pp.x - b.inside.x, pp.z - b.inside.z);
      const d2 = Math.hypot(pp.x - b.pos.x, pp.z - b.pos.z);
      const dd = Math.min(d, d2);
      if (dd < maxD) list.push({
        d: dd + 0.3, // slightly deprioritized vs purchases
        prompt: 'Hold F to rebuild the barrier <span class="cost">[+' + G.POINTS.board + ']</span>',
        hold: true,
        barrier: b,
      });
    });

    list.sort((a, b) => a.d - b.d);
    return list[0] || null;
  }

  function denied() { G.sfx.deny(); ui.message("You don't have enough points"); }

  function interactPress() {
    if (currentInteract && currentInteract.act) currentInteract.act();
  }

  function updateInteract(dt) {
    currentInteract = started && !player.dead ? gatherInteract() : null;
    ui.prompt(currentInteract ? currentInteract.prompt : '');
    // hold-F repair
    if (currentInteract && currentInteract.hold && fDown) {
      repairT += dt;
      if (repairT >= 0.45) {
        repairT = 0;
        if (G.world.repairBoard(currentInteract.barrier)) {
          player.addPoints(G.POINTS.board);
        }
      }
    } else repairT = 0;
  }

  /* ================= movement ================= */
  function updatePlayer(dt) {
    const conf = G.conf;
    if (player.invulnT > 0) player.invulnT -= dt;

    // regen
    if (player.health < player.maxHealth && G.time - player.lastHitT > conf.regenDelay && !player.dead) {
      player.health = Math.min(player.maxHealth, player.health + conf.regenRate * dt);
    }

    // heartbeat
    if (player.health / player.maxHealth < 0.45 && !player.dead) {
      heartT -= dt;
      if (heartT <= 0) { G.sfx.heartbeat(); heartT = 0.9; }
    }

    // move input
    let fx2 = 0, fz = 0;
    if (keys['KeyW']) fz -= 1;
    if (keys['KeyS']) fz += 1;
    if (keys['KeyA']) fx2 -= 1;
    if (keys['KeyD']) fx2 += 1;
    const len = Math.hypot(fx2, fz);
    player.sprinting = !!(keys['ShiftLeft'] || keys['ShiftRight']) && fz < 0 && len > 0 && !G.weapons.ads;
    let speed = player.sprinting ? conf.sprintSpeed : conf.walkSpeed;
    if (G.weapons.ads) speed *= conf.adsSpeedMult;

    let vx = 0, vz = 0;
    if (len > 0) {
      fx2 /= len; fz /= len;
      const sin = Math.sin(player.yaw), cos = Math.cos(player.yaw);
      vx = (fx2 * cos - fz * sin) * speed;
      vz = (fx2 * sin + fz * cos) * speed;
    }
    // smooth accel
    player.vel.x += (vx - player.vel.x) * Math.min(dt * 10, 1);
    player.vel.z += (vz - player.vel.z) * Math.min(dt * 10, 1);

    // jump / gravity
    if (keys['Space'] && player.onGround) { player.yVel = conf.jumpVel * 0.65; player.onGround = false; }
    if (!player.onGround) {
      player.yVel -= conf.gravity * dt;
      player.pos.y += player.yVel * dt;
      if (player.pos.y <= 0) { player.pos.y = 0; player.yVel = 0; player.onGround = true; }
    }

    let nx = player.pos.x + player.vel.x * dt;
    let nz = player.pos.z + player.vel.z * dt;
    const solved = G.world.resolveCircle(nx, nz, conf.playerRadius);
    player.pos.x = solved.x; player.pos.z = solved.z;

    player.speed2d = Math.hypot(player.vel.x, player.vel.z);
    player.moving = player.speed2d > 0.6;

    // camera
    const kick = G.weapons.consumeCamKick();
    player.pitch = Math.min(1.45, player.pitch + kick);
    camera.position.set(player.pos.x, player.pos.y + conf.playerHeight, player.pos.z);
    // subtle head bob
    if (player.moving && player.onGround) {
      camera.position.y += Math.abs(Math.sin(G.time * (player.sprinting ? 11 : 7.5))) * 0.035;
    }
    // shake
    if (ui.shakeT > 0) {
      ui.shakeT = Math.max(0, ui.shakeT - dt * 1.6);
      camera.position.x += (Math.random() - 0.5) * ui.shakeT * 0.14;
      camera.position.y += (Math.random() - 0.5) * ui.shakeT * 0.14;
    }
    camera.rotation.order = 'YXZ';
    camera.rotation.set(player.pitch, player.yaw, 0);
  }

  /* ================= game flow ================= */
  function startGame() {
    G.sfx.init();
    G.sfx.resume();
    show('menu', false);
    $('hud').style.display = 'block';
    started = true;
    requestLock();
    G.zombies.start();
    ui.updatePoints();
    ui.updateWeapon();
    ui.setRound(1);
  }

  function gameOver() {
    player.dead = true;
    G.sfx.gameOverSting();
    document.exitPointerLock();
    const round = G.zombies.round();
    const best = Math.max(round, parseInt(localStorage.getItem('dfz_best') || '0', 10));
    localStorage.setItem('dfz_best', String(best));
    $('goStats').innerHTML =
      `You survived to <b>Round ${round}</b><br>` +
      `Kills: <b>${player.kills}</b> &nbsp;·&nbsp; Points earned: <b>${player.totalEarned}</b><br>` +
      `Best: <b>Round ${best}</b>`;
    setTimeout(() => { show('gameover', true); $('hud').style.display = 'none'; }, 1200);
  }

  $('menuStart').addEventListener('click', startGame);
  $('goRestart').addEventListener('click', () => location.reload());
  $('resumeBtn').addEventListener('click', () => { requestLock(); });

  const best0 = parseInt(localStorage.getItem('dfz_best') || '0', 10);
  if (best0 > 0) $('bestRound').textContent = 'BEST: ROUND ' + best0;

  /* ================= boot & loop ================= */
  G.world.build(scene);
  G.weapons.init(camera);
  $('loading').style.display = 'none';

  let last = performance.now();
  function loop(now) {
    requestAnimationFrame(loop);
    let dt = (now - last) / 1000;
    last = now;
    dt = Math.min(dt, 0.05);

    if (started && !paused && !player.dead) {
      G.time += dt;
      updatePlayer(dt);
      G.weapons.update(dt);
      G.zombies.update(dt);
      updateInteract(dt);
      ui.updateCrosshair(dt);
      ui.updateOverlays(dt);
    } else if (!started) {
      // menu idle: slow cinematic drift around the cabin
      G.time += dt;
      const t = G.time * 0.08;
      camera.position.set(Math.sin(t) * 20, 3.2, Math.cos(t) * 20 + 4);
      camera.lookAt(0, 1.5, 0);
    }
    G.world.update(dt, G.time);
    renderer.render(scene, camera);
  }
  requestAnimationFrame(loop);
})();
