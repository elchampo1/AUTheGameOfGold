/* Der Finsterwald — zombies: procedural bodies, red eyes, AI, round director */
window.G = window.G || {};

G.zombies = (function () {
  const T = () => window.THREE;

  const zombies = [];
  let hitboxCache = [];
  let hitboxDirty = true;

  /* ---------------- shared materials ---------------- */
  const shared = {};
  function initShared() {
    if (shared.skin) return;
    const S = T().MeshStandardMaterial;
    shared.skin = new S({ color: 0x76806a, roughness: 0.9 });
    shared.cloth = [
      new S({ color: 0x3a3630, roughness: 1 }),
      new S({ color: 0x40342a, roughness: 1 }),
      new S({ color: 0x33383d, roughness: 1 }),
      new S({ color: 0x443a44, roughness: 1 }),
    ];
    shared.pants = new S({ color: 0x2b2a26, roughness: 1 });
    shared.eye = new (T()).MeshBasicMaterial({ color: 0xff2211 });
    // eye glow sprite texture
    const c = document.createElement('canvas'); c.width = c.height = 64;
    const g = c.getContext('2d');
    const grad = g.createRadialGradient(32, 32, 2, 32, 32, 30);
    grad.addColorStop(0, 'rgba(255,40,20,0.95)');
    grad.addColorStop(0.35, 'rgba(255,30,10,0.45)');
    grad.addColorStop(1, 'rgba(255,20,0,0)');
    g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
    shared.glowTex = new (T()).CanvasTexture(c);
    shared.hitMat = new (T()).MeshBasicMaterial({ color: 0xff0000 });
  }

  /* ---------------- zombie factory ---------------- */
  function buildZombie() {
    initShared();
    const three = T();
    const grp = new three.Group();
    const cloth = shared.cloth[Math.floor(Math.random() * shared.cloth.length)];
    const s = 0.94 + Math.random() * 0.16;
    grp.scale.set(s, s, s);

    const parts = {};
    // legs (pivot at hip)
    ['legL', 'legR'].forEach((k, i) => {
      const pivot = new three.Group();
      pivot.position.set(i === 0 ? -0.11 : 0.11, 0.92, 0);
      const leg = new three.Mesh(new three.BoxGeometry(0.16, 0.92, 0.17), shared.pants);
      leg.position.y = -0.46;
      leg.castShadow = true;
      pivot.add(leg);
      grp.add(pivot);
      parts[k] = pivot;
    });
    // torso
    const torso = new three.Mesh(new three.BoxGeometry(0.46, 0.62, 0.26), cloth);
    torso.position.y = 1.23;
    torso.castShadow = true;
    grp.add(torso);
    parts.torso = torso;
    // rips: darker patch
    const patch = new three.Mesh(new three.BoxGeometry(0.2, 0.18, 0.02), shared.pants);
    patch.position.set((Math.random() - 0.5) * 0.2, 1.15 + Math.random() * 0.2, 0.135);
    grp.add(patch);
    // arms (pivot at shoulder), zombie reach pose
    ['armL', 'armR'].forEach((k, i) => {
      const pivot = new three.Group();
      pivot.position.set(i === 0 ? -0.29 : 0.29, 1.45, 0);
      const arm = new three.Mesh(new three.BoxGeometry(0.12, 0.66, 0.12), cloth);
      arm.position.y = -0.28;
      arm.castShadow = true;
      pivot.add(arm);
      const hand = new three.Mesh(new three.BoxGeometry(0.09, 0.12, 0.09), shared.skin);
      hand.position.y = -0.62;
      pivot.add(hand);
      grp.add(pivot);
      parts[k] = pivot;
    });
    // head
    const headPivot = new three.Group();
    headPivot.position.y = 1.6;
    const skull = new three.Mesh(new three.BoxGeometry(0.25, 0.29, 0.26), shared.skin);
    skull.position.y = 0.15;
    skull.castShadow = true;
    headPivot.add(skull);
    // hair scrap
    const hair = new three.Mesh(new three.BoxGeometry(0.26, 0.07, 0.27), shared.pants);
    hair.position.y = 0.3;
    headPivot.add(hair);
    // eyes + glow sprites (face +z)
    [-0.062, 0.062].forEach(ex => {
      const eye = new three.Mesh(new three.SphereGeometry(0.032, 6, 6), shared.eye);
      eye.position.set(ex, 0.17, 0.13);
      headPivot.add(eye);
      const glow = new three.Sprite(new three.SpriteMaterial({
        map: shared.glowTex, transparent: true, blending: three.AdditiveBlending, depthWrite: false
      }));
      glow.scale.set(0.17, 0.17, 1);
      glow.position.set(ex, 0.17, 0.16);
      headPivot.add(glow);
    });
    headPivot.rotation.z = (Math.random() - 0.5) * 0.25; // creepy tilt
    grp.add(headPivot);
    parts.head = headPivot;

    // hitboxes (invisible, raycast still hits)
    const hitBody = new three.Mesh(new three.BoxGeometry(0.6, 1.5, 0.45), shared.hitMat);
    hitBody.position.y = 0.8;
    hitBody.visible = false;
    grp.add(hitBody);
    const hitHead = new three.Mesh(new three.BoxGeometry(0.34, 0.36, 0.34), shared.hitMat);
    hitHead.position.y = 1.76;
    hitHead.visible = false;
    grp.add(hitHead);

    return { grp, parts, hitBody, hitHead, scale: s };
  }

  /* ---------------- spawning ---------------- */
  function pickSpawnBarrier() {
    const unlocked = G.world.unlockedZones();
    const cands = G.world.barriers.filter(b => b.type === 'entry' && unlocked[b.zone]);
    if (!cands.length) return null;
    const pp = G.player.pos;
    let total = 0;
    const weights = cands.map(b => {
      const d = b.pos.distanceTo(pp);
      const w = 1 / (6 + d);
      total += w;
      return w;
    });
    let r = Math.random() * total;
    for (let i = 0; i < cands.length; i++) {
      r -= weights[i];
      if (r <= 0) return cands[i];
    }
    return cands[cands.length - 1];
  }

  function spawnZombie(round) {
    const barrier = pickSpawnBarrier();
    if (!barrier) return null;
    const b = buildZombie();
    const jx = (Math.random() - 0.5) * 1.6, jz = (Math.random() - 0.5) * 1.6;
    b.grp.position.set(barrier.outside.x + jx - barrier.dir.x * 2, 0, barrier.outside.z + jz - barrier.dir.z * 2);
    G.scene.add(b.grp);

    // speed tier
    const pSprint = round >= 6 ? Math.min((round - 5) * 0.045, 0.35) : 0;
    const pRun = Math.min(0.08 + round * 0.055, 0.72);
    const roll = Math.random();
    let speed;
    if (roll < pSprint) speed = 4.4 + Math.random() * 0.5;
    else if (roll < pSprint + pRun) speed = 2.7 + Math.random() * 0.5;
    else speed = 1.25 + Math.min(round * 0.04, 0.7) + Math.random() * 0.25;

    const z = {
      grp: b.grp, parts: b.parts, hitBody: b.hitBody, hitHead: b.hitHead,
      pos: b.grp.position,
      hp: G.conf.zombieHealth(round),
      maxHp: G.conf.zombieHealth(round),
      speed,
      state: 'toBarrier',
      barrier,
      barrierFrom: null, barrierTo: null,
      climbT: 0,
      tearTimer: 0.6 + Math.random() * 0.8,
      attackT: 0,
      animT: Math.random() * 6,
      moanT: 1 + Math.random() * 5,
      path: null, pathT: 0,
      dead: false, deadT: 0, headGone: false,
      r: 0.38,
    };
    b.hitBody.userData = { zombie: z, part: 'body' };
    b.hitHead.userData = { zombie: z, part: 'head' };
    zombies.push(z);
    hitboxDirty = true;
    return z;
  }

  /* ---------------- damage / death ---------------- */
  function damage(z, dmg, opts) {
    if (z.dead) return;
    opts = opts || {};
    z.hp -= dmg;
    G.player.addPoints(G.POINTS.hit);
    if (opts.point) G.particles.burst(opts.point, 0x7a0d0d, { n: 8, speed: 2.2, size: 0.07, dur: 0.5 });
    else G.particles.burst(z.pos.clone().setY(1.2), 0x7a0d0d, { n: 8, speed: 2.2, size: 0.07, dur: 0.5 });
    G.sfx.fleshHit();
    const killed = z.hp <= 0;
    if (killed) kill(z, opts);
    if (G.ui && opts.source !== 'grenade' && opts.source !== 'ray') G.ui.hitmarker(killed);
  }

  function kill(z, opts) {
    z.dead = true;
    z.state = 'dying';
    z.deadT = 0;
    hitboxDirty = true;
    let bonus = G.POINTS.kill;
    if (opts.source === 'melee') bonus = G.POINTS.meleeKill;
    else if (opts.source === 'grenade' || opts.source === 'ray') bonus = G.POINTS.grenadeKill;
    else if (opts.head) bonus = G.POINTS.headshotKill;
    G.player.addPoints(bonus);
    G.player.kills++;
    if (opts.head && !z.headGone) {
      z.headGone = true;
      z.parts.head.visible = false;
      G.sfx.headPop();
      const hp = z.pos.clone(); hp.y = 1.7 * z.grp.scale.y;
      G.particles.burst(hp, 0x8a1111, { n: 18, speed: 3.2, size: 0.09, dur: 0.8 });
    }
    // release barrier claim
    if (z.barrier && z.barrier.climber === z) z.barrier.climber = null;
    director.onKill();
  }

  function explode(pos, radius, dmg, source) {
    zombies.forEach(z => {
      if (z.dead) return;
      const zc = z.pos.clone(); zc.y = 1;
      const d = zc.distanceTo(pos);
      if (d < radius) {
        const fall = 1 - (d / radius) * 0.55;
        damage(z, dmg * fall, { source: source || 'grenade' });
      }
    });
  }

  function nearestInFront(range, minDot) {
    const cam = G.camera;
    const fwd = new (T()).Vector3(0, 0, -1).applyQuaternion(cam.quaternion);
    fwd.y = 0; fwd.normalize();
    let best = null, bestD = range;
    zombies.forEach(z => {
      if (z.dead) return;
      const to = z.pos.clone().sub(G.player.pos); to.y = 0;
      const d = to.length();
      if (d > range) return;
      to.normalize();
      if (to.dot(fwd) < minDot && d > 0.7) return;
      if (d < bestD) { bestD = d; best = z; }
    });
    return best;
  }

  function hitboxes() {
    if (hitboxDirty) {
      hitboxCache = [];
      zombies.forEach(z => { if (!z.dead) { hitboxCache.push(z.hitBody, z.hitHead); } });
      hitboxDirty = false;
    }
    return hitboxCache;
  }

  /* ---------------- AI ---------------- */
  const _v1 = {}, _v2 = {};
  function tmpV() {
    if (!_v1.a) { _v1.a = new (T()).Vector3(); _v2.a = new (T()).Vector3(); }
  }

  function faceToward(z, tx, tz, dt) {
    const dx = tx - z.pos.x, dz = tz - z.pos.z;
    const target = Math.atan2(dx, dz);
    let diff = target - z.grp.rotation.y;
    while (diff > Math.PI) diff -= Math.PI * 2;
    while (diff < -Math.PI) diff += Math.PI * 2;
    z.grp.rotation.y += diff * Math.min(dt * 8, 1);
  }

  function moveToward(z, tx, tz, dt, collide) {
    const dx = tx - z.pos.x, dz = tz - z.pos.z;
    const d = Math.sqrt(dx * dx + dz * dz);
    if (d < 0.01) return d;
    const sp = z.speed;
    let nx = z.pos.x + (dx / d) * sp * dt;
    let nz = z.pos.z + (dz / d) * sp * dt;
    if (collide) {
      const solved = G.world.resolveCircle(nx, nz, z.r);
      nx = solved.x; nz = solved.z;
    }
    z.pos.x = nx; z.pos.z = nz;
    faceToward(z, tx, tz, dt);
    return d;
  }

  function separation(dt) {
    for (let i = 0; i < zombies.length; i++) {
      const a = zombies[i];
      if (a.dead || a.state === 'climbing') continue;
      for (let j = i + 1; j < zombies.length; j++) {
        const b = zombies[j];
        if (b.dead || b.state === 'climbing') continue;
        const dx = b.pos.x - a.pos.x, dz = b.pos.z - a.pos.z;
        const d2 = dx * dx + dz * dz;
        const min = 0.62;
        if (d2 < min * min && d2 > 1e-6) {
          const d = Math.sqrt(d2);
          const push = (min - d) * 0.5;
          const px = (dx / d) * push, pz = (dz / d) * push;
          a.pos.x -= px; a.pos.z -= pz;
          b.pos.x += px; b.pos.z += pz;
        }
      }
    }
  }

  function startClimb(z, barrier, reverse) {
    if (barrier.climber && barrier.climber !== z) return false;
    barrier.climber = z;
    z.state = 'climbing';
    z.climbT = 0;
    z.barrier = barrier;
    z.barrierFrom = reverse ? barrier.inside.clone() : barrier.outside.clone();
    z.barrierTo = reverse ? barrier.outside.clone() : barrier.inside.clone();
    return true;
  }

  function animWalk(z, dt, mult) {
    z.animT += dt * z.speed * 2.4 * (mult || 1);
    const sw = Math.sin(z.animT);
    z.parts.legL.rotation.x = sw * 0.55;
    z.parts.legR.rotation.x = -sw * 0.55;
    // reaching arms with shamble sway
    z.parts.armL.rotation.x = -1.25 + Math.sin(z.animT * 0.9) * 0.18;
    z.parts.armR.rotation.x = -1.25 + Math.cos(z.animT * 1.1) * 0.18;
    z.parts.armL.rotation.z = 0.12 + Math.sin(z.animT * 0.7) * 0.08;
    z.parts.armR.rotation.z = -0.12 - Math.cos(z.animT * 0.8) * 0.08;
    z.parts.torso.rotation.z = Math.sin(z.animT * 0.5) * 0.06;
    z.grp.position.y = Math.abs(Math.sin(z.animT)) * 0.03;
  }

  function updateZombie(z, dt) {
    if (z.dead) {
      z.deadT += dt;
      if (z.deadT < 0.5) {
        // fall over
        const f = z.deadT / 0.5;
        z.grp.rotation.x = -f * Math.PI / 2 * 0.94;
        z.grp.position.y = f * 0.15;
      } else if (z.deadT > 2.2) {
        z.grp.position.y = 0.15 - (z.deadT - 2.2) * 0.5;
      }
      return z.deadT > 3.2; // remove
    }

    // moans
    z.moanT -= dt;
    if (z.moanT <= 0) {
      z.moanT = 3 + Math.random() * 7;
      G.sfx.moan(z.pos.distanceTo(G.player.pos));
    }

    const player = G.player;
    const distToPlayer = z.pos.distanceTo(player.pos);

    switch (z.state) {
      case 'toBarrier': {
        const d = moveToward(z, z.barrier.outside.x, z.barrier.outside.z, dt, false);
        animWalk(z, dt);
        if (d < 0.55) {
          if (z.barrier.boards > 0) { z.state = 'tearing'; }
          else if (!startClimb(z, z.barrier, false)) z.state = 'waitClimb';
        }
        break;
      }
      case 'waitClimb':
        faceToward(z, z.barrier.pos.x, z.barrier.pos.z, dt);
        if (z.barrier.boards > 0) z.state = 'tearing';
        else if (startClimb(z, z.barrier, z.reverseClimb)) { /* claimed */ }
        break;
      case 'tearing': {
        faceToward(z, z.barrier.pos.x, z.barrier.pos.z, dt);
        // frantic arm swings
        z.animT += dt * 9;
        z.parts.armL.rotation.x = -1.1 + Math.sin(z.animT) * 0.7;
        z.parts.armR.rotation.x = -1.1 - Math.sin(z.animT) * 0.7;
        z.tearTimer -= dt;
        if (z.tearTimer <= 0) {
          z.tearTimer = 0.9 + Math.random() * 0.7;
          if (z.barrier.boards > 0) G.world.tearBoard(z.barrier);
        }
        if (z.barrier.boards <= 0) {
          if (!startClimb(z, z.barrier, z.reverseClimb)) z.state = 'waitClimb';
        }
        break;
      }
      case 'climbing': {
        z.climbT += dt;
        const f = Math.min(z.climbT / 1.25, 1);
        z.pos.x = z.barrierFrom.x + (z.barrierTo.x - z.barrierFrom.x) * f;
        z.pos.z = z.barrierFrom.z + (z.barrierTo.z - z.barrierFrom.z) * f;
        z.grp.position.y = Math.sin(f * Math.PI) * 0.55;
        z.grp.rotation.x = Math.sin(f * Math.PI) * -0.5;
        z.parts.armL.rotation.x = -1.6; z.parts.armR.rotation.x = -1.6;
        if (f >= 1) {
          z.grp.rotation.x = 0;
          z.grp.position.y = 0;
          z.barrier.climber = null;
          z.reverseClimb = false;
          z.state = 'hunt';
        }
        break;
      }
      case 'hunt': {
        const myZone = G.world.zoneOf(z.pos.x, z.pos.z);
        const pZone = G.world.zoneOf(player.pos.x, player.pos.z);
        let tx = player.pos.x, tz = player.pos.z;
        if (myZone !== pZone) {
          z.pathT -= dt;
          if (!z.path || z.pathT <= 0 || z.pathZone !== pZone || z.pathFrom !== myZone) {
            z.path = G.world.zonePath(myZone, pZone, true);
            z.pathZone = pZone; z.pathFrom = myZone;
            z.pathT = 1.2;
          }
          if (z.path && z.path.length) {
            const via = z.path[0];
            if (via.type === 'gate') {
              tx = via.gate.pos.x; tz = via.gate.pos.z;
              const dGate = Math.hypot(z.pos.x - tx, z.pos.z - tz);
              if (dGate < 1.0) {
                // push through gate center then re-path
                z.path = null;
              }
            } else if (via.type === 'window') {
              const b = via.barrier;
              const iAmOutside = myZone === b.zone;
              const standPos = iAmOutside ? b.outside : b.inside;
              const d = moveToward(z, standPos.x, standPos.z, dt, true);
              animWalk(z, dt);
              if (d < 0.6) {
                z.barrier = b;
                z.reverseClimb = !iAmOutside;
                if (b.boards > 0) z.state = 'tearing';
                else if (!startClimb(z, b, z.reverseClimb)) z.state = 'waitClimb';
              }
              break;
            }
          }
        }
        const d = moveToward(z, tx, tz, dt, true);
        animWalk(z, dt);
        if (myZone === pZone && distToPlayer < 1.7) {
          z.state = 'attack';
          z.attackT = 0;
          z.attackHit = false;
          G.sfx.attackGrowl(distToPlayer);
        }
        break;
      }
      case 'attack': {
        z.attackT += dt;
        faceToward(z, player.pos.x, player.pos.z, dt);
        // lunge swing
        const f = z.attackT / 0.85;
        const swing = Math.sin(Math.min(f, 1) * Math.PI);
        z.parts.armL.rotation.x = -1.2 - swing * 1.1;
        z.parts.armR.rotation.x = -1.2 - swing * 1.1;
        if (!z.attackHit && z.attackT > 0.38) {
          z.attackHit = true;
          if (z.pos.distanceTo(player.pos) < 2.2) {
            player.hurt(G.conf.zombieHitDamage);
          }
        }
        if (z.attackT >= 0.85) {
          z.state = 'hunt';
          if (z.pos.distanceTo(player.pos) < 1.7) { z.state = 'attack'; z.attackT = 0; z.attackHit = false; }
        }
        break;
      }
    }
    return false;
  }

  /* ---------------- round director ---------------- */
  const director = {
    round: 0,
    state: 'idle',        // idle | intermission | active
    toSpawn: 0,
    alive: 0,
    spawnTimer: 0,
    intermissionT: 0,
    start() {
      director.round = 0;
      director.state = 'intermission';
      director.intermissionT = 3.5;
    },
    beginRound() {
      director.round++;
      director.state = 'active';
      director.toSpawn = G.conf.zombiesInRound(director.round);
      director.spawnTimer = 1.2;
      G.sfx.roundStart(director.round);
      if (G.ui) {
        G.ui.setRound(director.round);
        G.ui.roundBanner('Round ' + director.round);
      }
      // grenade restock
      G.player.grenades = Math.min(G.conf.grenadeMax, G.player.grenades + G.conf.grenadesPerRound);
      if (G.ui) G.ui.updateWeapon();
    },
    onKill() {
      director.alive--;
      if (director.state === 'active' && director.toSpawn <= 0 && director.alive <= 0) {
        director.state = 'intermission';
        director.intermissionT = 8;
        G.sfx.roundEnd();
        if (G.ui) G.ui.roundBanner('Round ' + (director.round + 1) + ' approaches…', true);
      }
    },
    update(dt) {
      if (director.state === 'intermission') {
        director.intermissionT -= dt;
        if (director.intermissionT <= 0) director.beginRound();
      } else if (director.state === 'active' && director.toSpawn > 0) {
        director.spawnTimer -= dt;
        if (director.spawnTimer <= 0 && director.alive < G.conf.maxZombiesAlive) {
          if (spawnZombie(director.round)) {
            director.toSpawn--;
            director.alive++;
          }
          director.spawnTimer = G.conf.spawnDelay(director.round) * (0.7 + Math.random() * 0.6);
        }
      }
    },
  };

  function onWorldChanged() {
    zombies.forEach(z => { z.path = null; z.pathT = 0; });
  }

  function update(dt) {
    director.update(dt);
    for (let i = zombies.length - 1; i >= 0; i--) {
      if (updateZombie(zombies[i], dt)) {
        G.scene.remove(zombies[i].grp);
        zombies.splice(i, 1);
        hitboxDirty = true;
      }
    }
    separation(dt);
  }

  function reset() {
    zombies.forEach(z => G.scene.remove(z.grp));
    zombies.length = 0;
    hitboxDirty = true;
    director.round = 0;
    director.state = 'idle';
    director.alive = 0;
    director.toSpawn = 0;
    G.world.barriers.forEach(b => { b.climber = null; });
  }

  return {
    update, damage, explode, hitboxes, nearestInFront, onWorldChanged, reset,
    start: () => director.start(),
    round: () => director.round,
    get list() { return zombies; },
    get alive() { return director.alive; },
    get roundState() { return director.state; },
  };
})();
