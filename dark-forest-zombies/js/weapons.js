/* Der Finsterwald — weapons: viewmodels, shooting, grenades, mystery box, pack-a-punch */
window.G = window.G || {};

/* ---------- shared particle bursts ---------- */
G.particles = (function () {
  const pool = [];
  function burst(pos, color, opts) {
    opts = opts || {};
    const three = window.THREE;
    const n = opts.n || 14;
    const geo = new three.BufferGeometry();
    const positions = new Float32Array(n * 3);
    const vels = [];
    for (let i = 0; i < n; i++) {
      positions[i * 3] = pos.x; positions[i * 3 + 1] = pos.y; positions[i * 3 + 2] = pos.z;
      const a = Math.random() * Math.PI * 2, b = (Math.random() - 0.5) * Math.PI;
      const s = (opts.speed || 3.5) * (0.4 + Math.random() * 0.8);
      vels.push(new three.Vector3(Math.cos(a) * Math.cos(b) * s, Math.sin(b) * s + (opts.up || 1.5), Math.sin(a) * Math.cos(b) * s));
    }
    geo.setAttribute('position', new three.BufferAttribute(positions, 3));
    const mat = new three.PointsMaterial({ color, size: opts.size || 0.09, transparent: true, opacity: 1, depthWrite: false });
    const pts = new three.Points(geo, mat);
    G.scene.add(pts);
    G.world.addFx({
      t: 0, dur: opts.dur || 0.7,
      update(dt, fx) {
        const arr = geo.attributes.position.array;
        for (let i = 0; i < n; i++) {
          vels[i].y -= (opts.gravity === undefined ? 9 : opts.gravity) * dt;
          arr[i * 3] += vels[i].x * dt;
          arr[i * 3 + 1] += vels[i].y * dt;
          arr[i * 3 + 2] += vels[i].z * dt;
        }
        geo.attributes.position.needsUpdate = true;
        mat.opacity = 1 - fx.t / fx.dur;
      },
      onEnd() { G.scene.remove(pts); geo.dispose(); mat.dispose(); }
    });
  }
  return { burst };
})();

G.weapons = (function () {
  const T = () => window.THREE;
  let camera = null;

  /* ---------------- gun mesh construction ---------------- */
  const mats = {};
  function gunMats() {
    if (mats.metal) return mats;
    const S = T().MeshStandardMaterial;
    mats.metal = new S({ color: 0x2f3237, roughness: 0.38, metalness: 0.75 });
    mats.darkmetal = new S({ color: 0x1e2023, roughness: 0.45, metalness: 0.7 });
    mats.wood = new S({ color: 0x54391f, roughness: 0.75 });
    mats.papMetal = new S({ color: 0x241418, roughness: 0.35, metalness: 0.8, emissive: 0x3d060c, emissiveIntensity: 0.35 });
    mats.rayRed = new S({ color: 0x7a1a1a, roughness: 0.4, metalness: 0.5 });
    mats.rayGlow = new (T()).MeshBasicMaterial({ color: 0x46ff6a });
    return mats;
  }

  /* guns are built pointing down -z, bore line at local y=0 */
  function buildGunMesh(id, papped) {
    const m = gunMats();
    const metal = papped ? m.papMetal : m.metal;
    const wood = papped ? m.papMetal : m.wood;
    const g = new (T()).Group();
    const add = (geo, mat, x, y, z, rx, ry, rz) => {
      const mesh = new (T()).Mesh(geo, mat);
      mesh.position.set(x, y, z);
      if (rx) mesh.rotation.x = rx; if (ry) mesh.rotation.y = ry; if (rz) mesh.rotation.z = rz;
      g.add(mesh); return mesh;
    };
    const B = (sx, sy, sz) => new (T()).BoxGeometry(sx, sy, sz);
    const C = (r1, r2, h, s) => new (T()).CylinderGeometry(r1, r2, h, s || 8);
    let muzzle = 0.3;

    switch (id) {
      case 'm1911':
        add(B(0.035, 0.055, 0.19), metal, 0, 0, -0.05);                 // slide
        add(B(0.032, 0.09, 0.05), wood, 0, -0.065, 0.02, -0.25);        // grip
        add(B(0.03, 0.03, 0.05), metal, 0, -0.028, -0.03);              // trigger guard
        add(B(0.008, 0.015, 0.01), metal, 0, 0.033, -0.13);             // sight
        muzzle = 0.15; break;
      case 'kar98k':
        add(B(0.045, 0.075, 0.5), wood, 0, -0.03, 0.12);                // stock+forend
        add(B(0.05, 0.05, 0.2), metal, 0, 0, -0.1);                     // receiver
        add(C(0.013, 0.013, 0.46), metal, 0, 0, -0.42, Math.PI / 2);    // barrel
        add(C(0.012, 0.012, 0.07), metal, 0.05, 0.01, -0.06, 0, 0, 1.2);// bolt
        add(B(0.008, 0.02, 0.01), metal, 0, 0.035, -0.6);               // front sight
        add(B(0.04, 0.1, 0.06), wood, 0, -0.1, 0.32, -0.35);            // butt
        muzzle = 0.65; break;
      case 'carbine':
        add(B(0.045, 0.07, 0.44), wood, 0, -0.028, 0.08);
        add(B(0.048, 0.048, 0.18), metal, 0, 0, -0.08);
        add(C(0.012, 0.012, 0.34), metal, 0, 0, -0.33, Math.PI / 2);
        add(B(0.02, 0.09, 0.03), metal, 0, -0.075, -0.02);              // mag
        add(B(0.008, 0.018, 0.01), metal, 0, 0.032, -0.48);
        muzzle = 0.52; break;
      case 'trench':
        add(B(0.045, 0.07, 0.3), wood, 0, -0.02, 0.18);                 // stock
        add(B(0.05, 0.055, 0.2), metal, 0, 0, -0.02);                   // receiver
        add(C(0.015, 0.015, 0.4), metal, 0, 0, -0.3, Math.PI / 2);      // barrel
        add(C(0.018, 0.018, 0.36), metal, 0, -0.035, -0.26, Math.PI / 2);// mag tube
        add(B(0.04, 0.035, 0.11), wood, 0, -0.06, -0.3);                // pump
        muzzle = 0.52; break;
      case 'thompson':
        add(B(0.05, 0.06, 0.22), metal, 0, 0, -0.03);                   // receiver
        add(B(0.04, 0.09, 0.05), wood, 0, -0.07, 0.06, -0.2);           // grip
        add(B(0.045, 0.07, 0.14), wood, 0, -0.02, 0.2);                 // stock
        add(C(0.055, 0.055, 0.045), m.darkmetal, 0, -0.075, -0.12, 0, 0, Math.PI / 2); // drum
        add(C(0.012, 0.012, 0.24), metal, 0, 0, -0.27, Math.PI / 2);    // barrel
        add(B(0.035, 0.045, 0.07), wood, 0, -0.035, -0.24);             // foregrip
        muzzle = 0.42; break;
      case 'bar':
        add(B(0.05, 0.065, 0.3), metal, 0, 0, -0.02);
        add(B(0.045, 0.075, 0.2), wood, 0, -0.02, 0.24);
        add(C(0.013, 0.013, 0.36), metal, 0, 0, -0.34, Math.PI / 2);
        add(B(0.022, 0.11, 0.045), m.darkmetal, 0, -0.085, -0.05);      // mag
        add(C(0.006, 0.006, 0.16), metal, 0.03, -0.07, -0.48, 0.4);     // bipod legs
        add(C(0.006, 0.006, 0.16), metal, -0.03, -0.07, -0.48, 0.4);
        muzzle = 0.54; break;
      case 'mg42':
        add(B(0.055, 0.08, 0.34), m.darkmetal, 0, 0, 0.0);
        add(B(0.05, 0.06, 0.3), metal, 0, 0, -0.3);                     // barrel shroud
        add(C(0.014, 0.014, 0.2), metal, 0, 0, -0.55, Math.PI / 2);
        add(B(0.05, 0.1, 0.06), m.darkmetal, 0, -0.08, 0.12);           // grip
        add(B(0.09, 0.09, 0.05), m.darkmetal, -0.06, -0.03, -0.05);     // drum feed
        muzzle = 0.68; break;
      case 'ppsh':
        add(B(0.045, 0.06, 0.2), metal, 0, 0, 0.0);
        add(B(0.04, 0.08, 0.16), wood, 0, -0.03, 0.16);
        add(C(0.05, 0.05, 0.04), m.darkmetal, 0, -0.07, -0.06, 0, 0, Math.PI / 2); // drum
        add(B(0.036, 0.045, 0.26), metal, 0, 0.005, -0.2);              // shroud
        muzzle = 0.36; break;
      case 'raygun': {
        const red = papped ? m.papMetal : m.rayRed;
        add(C(0.045, 0.055, 0.2, 10), red, 0, 0, -0.02, Math.PI / 2);   // body
        add(C(0.02, 0.03, 0.16, 8), red, 0, 0, -0.19, Math.PI / 2);     // snout
        add(new (T()).SphereGeometry(0.023, 8, 8), m.rayGlow, 0, 0, -0.28);
        add(new (T()).TorusGeometry(0.05, 0.008, 6, 12), m.rayGlow, 0, 0, -0.1);
        add(B(0.035, 0.09, 0.05), red, 0, -0.07, 0.05, -0.3);           // grip
        add(new (T()).SphereGeometry(0.04, 8, 8), m.darkmetal, 0, 0.045, 0.05); // top tank
        muzzle = 0.3; break;
      }
    }
    g.userData.muzzle = new (T()).Vector3(0, 0, -muzzle);
    return g;
  }

  function makeGhostGun(id) {
    const g = buildGunMesh(id, false);
    const ghost = new (T()).MeshBasicMaterial({ color: 0xe8ecef, transparent: true, opacity: 0.55 });
    g.traverse(o => { if (o.isMesh) o.material = ghost; });
    return g;
  }

  /* ---------------- state ---------------- */
  const st = {
    slots: [],        // {def, ammo, reserve, papped, baseId}
    cur: 0,
    viewGroup: null,
    gunMesh: null,
    firing: false,
    nextShot: 0,
    reloading: 0,     // time left
    reloadDur: 0,
    switching: 0,
    kickZ: 0, kickRX: 0,
    bobT: 0,
    ads: false,
    adsLerp: 0,
    knifeT: 0,
    camKick: 0,
    muzzleLight: null, muzzleSprite: null, muzzleT: 0,
    grenades: [],
    projectiles: [],
  };

  function currentSlot() { return st.slots[st.cur]; }

  function makeDef(id, papped) {
    const base = G.WEAPONS[id];
    return papped ? G.papApply(base) : Object.assign({}, base);
  }

  function attachGun() {
    if (st.gunMesh) st.viewGroup.remove(st.gunMesh);
    const s = currentSlot();
    if (!s) return;
    st.gunMesh = buildGunMesh(s.baseId, s.papped);
    st.gunMesh.traverse(o => { if (o.isMesh) { o.castShadow = false; o.frustumCulled = false; } });
    st.viewGroup.add(st.gunMesh);
  }

  function giveWeapon(id, papped) {
    // already own? just refill
    const owned = st.slots.findIndex(s => s.baseId === id);
    if (owned >= 0) {
      const s = st.slots[owned];
      s.ammo = s.def.mag; s.reserve = s.def.reserve;
      st.cur = owned; attachGun(); updateHud();
      return;
    }
    const def = makeDef(id, papped);
    const slot = { baseId: id, def, ammo: def.mag, reserve: def.reserve, papped: !!papped };
    if (st.slots.length < 2) { st.slots.push(slot); st.cur = st.slots.length - 1; }
    else { st.slots[st.cur] = slot; }
    st.reloading = 0; st.switching = 0.35;
    attachGun(); updateHud();
  }

  function papCurrent() {
    const s = currentSlot();
    if (!s || s.papped) return false;
    s.papped = true;
    s.def = makeDef(s.baseId, true);
    s.ammo = s.def.mag; s.reserve = s.def.reserve;
    attachGun(); updateHud();
    return true;
  }

  function updateHud() {
    if (G.ui) G.ui.updateWeapon();
  }

  /* ---------------- firing ---------------- */
  const _ray = { r: null, v1: null, v2: null };
  function ensureTmp() {
    if (!_ray.r) { _ray.r = new (T()).Raycaster(); _ray.v1 = new (T()).Vector3(); _ray.v2 = new (T()).Vector3(); }
  }

  function muzzleFlash() {
    ensureTmp();
    if (!st.muzzleLight) {
      st.muzzleLight = new (T()).PointLight(0xffb45e, 0, 14, 2);
      G.scene.add(st.muzzleLight);
      const tex = (function () {
        const c = document.createElement('canvas'); c.width = c.height = 64;
        const g = c.getContext('2d');
        const grad = g.createRadialGradient(32, 32, 2, 32, 32, 30);
        grad.addColorStop(0, 'rgba(255,240,190,1)');
        grad.addColorStop(0.4, 'rgba(255,180,80,0.8)');
        grad.addColorStop(1, 'rgba(255,120,30,0)');
        g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
        return new (T()).CanvasTexture(c);
      })();
      st.muzzleSprite = new (T()).Sprite(new (T()).SpriteMaterial({ map: tex, transparent: true, blending: (T()).AdditiveBlending, depthWrite: false }));
      st.muzzleSprite.scale.set(0.35, 0.35, 1);
      G.scene.add(st.muzzleSprite);
    }
    const mp = st.gunMesh.userData.muzzle.clone();
    st.gunMesh.localToWorld(mp);
    st.muzzleLight.position.copy(mp);
    st.muzzleSprite.position.copy(mp);
    st.muzzleLight.intensity = 2.2;
    st.muzzleSprite.material.opacity = 1;
    st.muzzleSprite.material.rotation = Math.random() * 6.3;
    st.muzzleT = 0.05;
  }

  function shootRay(def) {
    ensureTmp();
    const spreadBase = def.spread * (st.ads ? 0.35 : 1) * (G.player.moving ? 1.5 : 1);
    const hits = [];
    const targets = G.zombies.hitboxes().concat(G.world.occluders);
    for (let p = 0; p < def.pellets; p++) {
      const dir = _ray.v1.set(
        (Math.random() - 0.5) * 2 * spreadBase,
        (Math.random() - 0.5) * 2 * spreadBase,
        -1
      ).normalize().applyQuaternion(camera.quaternion);
      _ray.r.set(camera.getWorldPosition(_ray.v2.set(0, 0, 0)), dir);
      _ray.r.far = 200;
      const inter = _ray.r.intersectObjects(targets, false);
      // find first zombie hit before first solid
      for (let i = 0; i < inter.length; i++) {
        const o = inter[i].object;
        if (o.userData && o.userData.zombie) {
          const z = o.userData.zombie;
          if (z.dead) continue;
          const head = o.userData.part === 'head';
          let dmg = def.dmg * (head ? def.headMult : 1);
          if (def.range && inter[i].distance > def.range) dmg *= 0.35;
          hits.push({ zombie: z, dmg, head, point: inter[i].point });
          break;
        } else {
          // solid world hit: dust puff
          if (inter[i].distance > 0.6) {
            G.particles.burst(inter[i].point, 0x8a7f6a, { n: 5, speed: 1.5, size: 0.05, dur: 0.4, up: 0.5 });
          }
          break;
        }
      }
    }
    hits.forEach(h => {
      G.zombies.damage(h.zombie, h.dmg, { head: h.head, point: h.point, source: 'bullet' });
    });
  }

  function fireOnce() {
    const s = currentSlot();
    if (!s || st.reloading > 0 || st.switching > 0 || st.knifeT > 0) return;
    if (G.time < st.nextShot) return;
    if (s.ammo <= 0) {
      G.sfx.dryFire();
      st.nextShot = G.time + 0.25;
      if (s.reserve > 0) reload();
      return;
    }
    const def = s.def;
    const dt2 = G.player.perks.doubletap ? 0.7 : 1;
    st.nextShot = G.time + def.delay * dt2;
    s.ammo--;
    G.sfx.shot(def.kind, 1);
    muzzleFlash();
    st.kickZ = Math.min(st.kickZ + (def.kind === 'shotgun' ? 0.09 : def.kind === 'rifle' ? 0.07 : 0.03), 0.14);
    st.kickRX = Math.min(st.kickRX + 0.05, 0.12);
    st.camKick += def.kind === 'shotgun' ? 0.02 : def.kind === 'rifle' ? 0.014 : 0.006;

    if (def.projectile) fireProjectile(def);
    else shootRay(def);

    updateHud();
    if (G.ui) G.ui.pulseCrosshair();
  }

  /* ---------------- ray gun projectile ---------------- */
  function fireProjectile(def) {
    const three = T();
    const mp = st.gunMesh.userData.muzzle.clone();
    st.gunMesh.localToWorld(mp);
    const dir = new three.Vector3(0, 0, -1).applyQuaternion(camera.quaternion);
    const ball = new three.Mesh(new three.SphereGeometry(0.09, 8, 8),
      new three.MeshBasicMaterial({ color: 0x46ff6a }));
    ball.position.copy(mp);
    G.scene.add(ball);
    st.projectiles.push({ mesh: ball, vel: dir.multiplyScalar(46), life: 3, dmg: def.dmg });
  }

  function updateProjectiles(dt) {
    ensureTmp();
    for (let i = st.projectiles.length - 1; i >= 0; i--) {
      const p = st.projectiles[i];
      p.life -= dt;
      const step = _ray.v1.copy(p.vel).multiplyScalar(dt);
      const stepLen = step.length();
      _ray.r.set(p.mesh.position, _ray.v2.copy(p.vel).normalize());
      _ray.r.far = stepLen + 0.1;
      const targets = G.zombies.hitboxes().concat(G.world.occluders);
      const inter = _ray.r.intersectObjects(targets, false);
      let hit = null;
      for (const it of inter) {
        if (it.object.userData && it.object.userData.zombie && it.object.userData.zombie.dead) continue;
        hit = it; break;
      }
      if (hit || p.mesh.position.y < 0.05 || p.life <= 0) {
        const pos = hit ? hit.point : p.mesh.position;
        G.sfx.rayExplode();
        G.particles.burst(pos, 0x46ff6a, { n: 22, speed: 5, size: 0.1, dur: 0.6 });
        flashLight(pos, 0x46ff6a, 3, 0.12);
        G.zombies.explode(pos, 3.2, p.dmg, 'ray');
        G.scene.remove(p.mesh);
        st.projectiles.splice(i, 1);
        continue;
      }
      p.mesh.position.add(step);
    }
  }

  function flashLight(pos, color, intensity, dur) {
    const l = new (T()).PointLight(color, intensity, 18, 2);
    l.position.copy(pos); l.position.y += 0.5;
    G.scene.add(l);
    G.world.addFx({ t: 0, dur, update(dt, fx) { l.intensity = intensity * (1 - fx.t / fx.dur); }, onEnd() { G.scene.remove(l); } });
  }

  /* ---------------- grenades ---------------- */
  function throwGrenade() {
    if (G.player.grenades <= 0 || st.knifeT > 0) return;
    G.player.grenades--;
    if (G.ui) G.ui.updateWeapon();
    const three = T();
    const g = new three.Group();
    const body = new three.Mesh(new three.CylinderGeometry(0.045, 0.045, 0.12, 8),
      new three.MeshStandardMaterial({ color: 0x2f3a22, roughness: 0.7 }));
    g.add(body);
    const handle = new three.Mesh(new three.CylinderGeometry(0.018, 0.018, 0.14, 6),
      new three.MeshStandardMaterial({ color: 0x5a4426, roughness: 0.8 }));
    handle.position.y = -0.12;
    g.add(handle);
    const pos = camera.getWorldPosition(new three.Vector3());
    const dir = new three.Vector3(0, 0, -1).applyQuaternion(camera.quaternion);
    g.position.copy(pos).addScaledVector(dir, 0.5);
    G.scene.add(g);
    const vel = dir.multiplyScalar(13);
    vel.y += 3.5;
    st.grenades.push({ mesh: g, vel, fuse: 2.6, spin: 8 });
  }

  function updateGrenades(dt) {
    for (let i = st.grenades.length - 1; i >= 0; i--) {
      const gr = st.grenades[i];
      gr.fuse -= dt;
      gr.vel.y -= 16 * dt;
      gr.mesh.position.addScaledVector(gr.vel, dt);
      gr.mesh.rotation.x += gr.spin * dt;
      if (gr.mesh.position.y < 0.08 && gr.vel.y < 0) {
        gr.mesh.position.y = 0.08;
        gr.vel.y *= -0.38;
        gr.vel.x *= 0.6; gr.vel.z *= 0.6;
        gr.spin *= 0.6;
        if (Math.abs(gr.vel.y) > 0.8) G.sfx.bounce();
      }
      // keep inside world walls loosely
      const solved = G.world.resolveCircle(gr.mesh.position.x, gr.mesh.position.z, 0.08);
      gr.mesh.position.x = solved.x; gr.mesh.position.z = solved.z;
      if (gr.fuse <= 0) {
        const pos = gr.mesh.position.clone();
        G.scene.remove(gr.mesh);
        st.grenades.splice(i, 1);
        explodeAt(pos);
      }
    }
  }

  function explodeAt(pos) {
    G.sfx.explosion();
    G.particles.burst(pos, 0xffa040, { n: 30, speed: 7, size: 0.14, dur: 0.8, up: 3 });
    G.particles.burst(pos, 0x453a30, { n: 20, speed: 4, size: 0.12, dur: 1.1, up: 4 });
    flashLight(pos, 0xffa860, 5, 0.18);
    const dmg = 280 + G.zombies.round() * 25;
    G.zombies.explode(pos, 6, dmg, 'grenade');
    // hurt player if close
    const d = pos.distanceTo(G.player.pos);
    if (d < 5) G.player.hurt(Math.round(45 * (1 - d / 5)));
    if (G.ui) G.ui.shake(0.5);
  }

  /* ---------------- knife ---------------- */
  function knife() {
    if (st.knifeT > 0 || st.reloading > 0.01) return;
    st.knifeT = 0.42;
    G.sfx.knife();
    setTimeout(() => {
      // proximity melee
      const z = G.zombies.nearestInFront(2.3, 0.75);
      if (z) {
        G.zombies.damage(z, 250, { source: 'melee' });
      }
    }, 130);
  }

  /* ---------------- reload ---------------- */
  function reload() {
    const s = currentSlot();
    if (!s || st.reloading > 0 || s.ammo >= s.def.mag || s.reserve <= 0 || st.switching > 0) return;
    const speed = G.player.perks.speedcola ? 0.55 : 1;
    st.reloadDur = s.def.reloadT * speed;
    st.reloading = st.reloadDur;
    G.sfx.reload(0);
  }

  function finishReload() {
    const s = currentSlot();
    const need = s.def.mag - s.ammo;
    const take = Math.min(need, s.reserve);
    s.ammo += take; s.reserve -= take;
    G.sfx.reload(1);
    updateHud();
  }

  /* ---------------- mystery box ---------------- */
  const boxSt = { state: 'idle', t: 0, weapon: null, displayMesh: null, uses: 0, timeout: 0 };
  function boxUse() {
    if (boxSt.state !== 'idle') return false;
    boxSt.state = 'opening'; boxSt.t = 0;
    boxSt.uses++;
    G.sfx.boxOpen();
    return true;
  }
  function boxTake() {
    if (boxSt.state !== 'ready') return;
    giveWeapon(boxSt.weapon, false);
    clearBoxDisplay();
    boxSt.state = 'closing'; boxSt.t = 0;
  }
  function clearBoxDisplay() {
    if (boxSt.displayMesh) { G.world.box.display.remove(boxSt.displayMesh); boxSt.displayMesh = null; }
  }
  function showBoxGun(id) {
    clearBoxDisplay();
    const mesh = buildGunMesh(id, false);
    mesh.scale.set(1.6, 1.6, 1.6);
    boxSt.displayMesh = mesh;
    G.world.box.display.add(mesh);
  }
  function showTotem() {
    clearBoxDisplay();
    const three = T();
    const grp = new three.Group();
    const mat = new three.MeshStandardMaterial({ color: 0x2b241c, roughness: 1 });
    const mk = (sy, x, y, rz) => {
      const m2 = new three.Mesh(new three.CylinderGeometry(0.025, 0.035, sy, 4), mat);
      m2.position.set(x, y, 0); m2.rotation.z = rz || 0;
      grp.add(m2);
    };
    mk(0.5, 0, 0, 0); mk(0.36, -0.12, 0.08, 1.1); mk(0.36, 0.12, 0.08, -1.1);
    mk(0.3, -0.07, -0.33, 0.3); mk(0.3, 0.07, -0.33, -0.3);
    boxSt.displayMesh = grp;
    G.world.box.display.add(grp);
  }
  function updateBox(dt) {
    const box = G.world.box;
    if (!box) return;
    switch (boxSt.state) {
      case 'opening':
        boxSt.t += dt;
        box.lid.rotation.x = Math.min(boxSt.t / 0.5, 1) * -2.0;
        box.innerGlow.material.opacity = Math.min(boxSt.t / 0.5, 1) * 0.5;
        if (boxSt.t >= 0.5) {
          // teddy?
          const spotCount = G.world.boxSpots.length;
          const teddyChance = boxSt.uses <= 2 ? 0 : Math.min(0.12 + (boxSt.uses - 3) * 0.08, 0.5);
          boxSt.isTeddy = Math.random() < teddyChance;
          boxSt.state = 'cycling'; boxSt.t = 0; boxSt.cycleT = 0;
        }
        break;
      case 'cycling': {
        boxSt.t += dt; boxSt.cycleT -= dt;
        if (boxSt.cycleT <= 0) {
          boxSt.cycleT = 0.22;
          showBoxGun(G.BOX_POOL[Math.floor(Math.random() * G.BOX_POOL.length)]);
        }
        if (boxSt.displayMesh) {
          boxSt.displayMesh.rotation.y += dt * 3;
          boxSt.displayMesh.position.y = 0.15 + Math.sin(boxSt.t * 2.4) * 0.06;
        }
        if (boxSt.t >= 3.6) {
          if (boxSt.isTeddy) {
            showTotem();
            G.sfx.teddy();
            if (G.ui) G.ui.message('The box has moved…');
            G.player.points += G.conf.boxCost; // refund
            if (G.ui) G.ui.updatePoints();
            boxSt.state = 'teddy'; boxSt.t = 0;
          } else {
            boxSt.weapon = G.BOX_POOL[Math.floor(Math.random() * G.BOX_POOL.length)];
            showBoxGun(boxSt.weapon);
            G.sfx.boxSettle();
            boxSt.state = 'ready'; boxSt.timeout = 10;
          }
        }
        break;
      }
      case 'ready':
        boxSt.timeout -= dt;
        if (boxSt.displayMesh) boxSt.displayMesh.rotation.y += dt * 1.2;
        if (boxSt.timeout <= 0) { clearBoxDisplay(); boxSt.state = 'closing'; boxSt.t = 0; }
        break;
      case 'teddy':
        boxSt.t += dt;
        if (boxSt.displayMesh) { boxSt.displayMesh.position.y = 0.2 + boxSt.t * 0.5; boxSt.displayMesh.rotation.y += dt * 2; }
        if (boxSt.t >= 1.6) {
          clearBoxDisplay();
          boxSt.state = 'moving'; boxSt.t = 0;
          // relocate
          let next = Math.floor(Math.random() * G.world.boxSpots.length);
          if (next === G.world.box.spotIndex) next = (next + 1) % G.world.boxSpots.length;
          box.lid.rotation.x = 0;
          box.innerGlow.material.opacity = 0;
          G.world.placeBox(next);
          boxSt.uses = 0;
        }
        break;
      case 'moving':
        boxSt.t += dt;
        if (boxSt.t > 0.5) boxSt.state = 'idle';
        break;
      case 'closing':
        boxSt.t += dt;
        box.lid.rotation.x = -2.0 * Math.max(1 - boxSt.t / 0.4, 0);
        box.innerGlow.material.opacity = 0.5 * Math.max(1 - boxSt.t / 0.4, 0);
        if (boxSt.t >= 0.4) boxSt.state = 'idle';
        break;
    }
  }
  function boxState() { return boxSt; }

  /* ---------------- pack-a-punch ---------------- */
  const papSt = { state: 'idle', t: 0, displayMesh: null };
  function papUse() {
    const s = currentSlot();
    if (!s || s.papped || papSt.state !== 'idle') return false;
    papSt.state = 'working'; papSt.t = 0;
    // show gun on altar
    const mesh = buildGunMesh(s.baseId, false);
    mesh.scale.set(1.6, 1.6, 1.6);
    papSt.displayMesh = mesh;
    G.world.altar.displayGroup.add(mesh);
    st.viewGroup.visible = false;
    G.sfx.papSound();
    return true;
  }
  function updatePap(dt) {
    if (papSt.state !== 'working') return;
    papSt.t += dt;
    if (papSt.displayMesh) {
      papSt.displayMesh.rotation.y += dt * (2 + papSt.t * 2);
      papSt.displayMesh.position.y = 0.1 + Math.sin(papSt.t * 3) * 0.08;
    }
    if (papSt.t > 1.4 && papSt.t < 1.5) {
      G.particles.burst(G.world.altar.displayGroup.position, 0xb03aff, { n: 16, speed: 2.5, size: 0.08, dur: 0.7 });
    }
    if (papSt.t >= 3.2) {
      G.world.altar.displayGroup.remove(papSt.displayMesh);
      papSt.displayMesh = null;
      papSt.state = 'idle';
      st.viewGroup.visible = true;
      papCurrent();
      if (G.ui) G.ui.message('Weapon empowered by the forest…', '#c77dff');
    }
  }
  function papState() { return papSt; }

  /* ---------------- viewmodel update ---------------- */
  function init(cam) {
    camera = cam;
    st.viewGroup = new (T()).Group();
    camera.add(st.viewGroup);
    st.viewGroup.position.set(0, 0, 0);
    giveWeapon('m1911', false);
    // add ghost guns to wall buys
    G.world.wallbuys.forEach(wb => {
      if (!wb.gunAdded) {
        const gm = makeGhostGun(wb.weaponId);
        gm.scale.set(2.2, 2.2, 2.2);
        gm.rotation.y = Math.PI / 2; // side profile
        gm.position.set(0, 0, 0.09);
        wb.group.add(gm);
        wb.gunAdded = true;
      }
    });
  }

  function switchWeapon(idx) {
    if (idx === st.cur || idx >= st.slots.length || st.slots.length < 2) return;
    st.cur = idx;
    st.reloading = 0;
    st.switching = 0.35;
    attachGun();
    updateHud();
  }

  function update(dt) {
    const s = currentSlot();
    if (!s) return;

    // auto fire
    if (st.firing && s.def.auto) fireOnce();

    // reload timing
    if (st.reloading > 0) {
      st.reloading -= dt;
      if (st.reloading <= 0) { st.reloading = 0; finishReload(); }
    }
    if (st.switching > 0) st.switching = Math.max(0, st.switching - dt);
    if (st.knifeT > 0) st.knifeT = Math.max(0, st.knifeT - dt);

    // muzzle flash decay
    if (st.muzzleT > 0) {
      st.muzzleT -= dt;
      if (st.muzzleT <= 0) {
        st.muzzleLight.intensity = 0;
        st.muzzleSprite.material.opacity = 0;
      }
    }

    // ADS lerp + FOV
    const adsTarget = (st.ads && st.reloading <= 0 && st.switching <= 0) ? 1 : 0;
    st.adsLerp += (adsTarget - st.adsLerp) * Math.min(dt * 12, 1);
    const fovTarget = 75 - st.adsLerp * 17;
    if (Math.abs(camera.fov - fovTarget) > 0.05) {
      camera.fov = fovTarget;
      camera.updateProjectionMatrix();
    }

    // bob
    const speed = G.player.speed2d;
    if (speed > 0.5 && G.player.onGround) st.bobT += dt * (G.player.sprinting ? 11 : 7.5);
    const bobA = (G.player.sprinting ? 0.02 : 0.011) * (1 - st.adsLerp * 0.85);
    const bobX = Math.sin(st.bobT) * bobA;
    const bobY = Math.abs(Math.cos(st.bobT)) * bobA * 0.9;

    // recoil decay
    st.kickZ *= Math.pow(0.001, dt); st.kickRX *= Math.pow(0.001, dt);

    // position: hip vs ads
    const hip = { x: 0.26, y: -0.235, z: -0.5 };
    const ads = { x: 0, y: -0.028, z: -0.36 };
    let px = hip.x + (ads.x - hip.x) * st.adsLerp + bobX;
    let py = hip.y + (ads.y - hip.y) * st.adsLerp + bobY;
    let pz = hip.z + (ads.z - hip.z) * st.adsLerp + st.kickZ;
    let rx = st.kickRX;

    // reload dip
    if (st.reloading > 0) {
      const f = 1 - Math.abs((st.reloadDur - st.reloading) / st.reloadDur - 0.5) * 2; // 0..1..0
      py -= f * 0.16; rx -= f * 0.7;
    }
    // switch raise
    if (st.switching > 0) {
      const f = st.switching / 0.35;
      py -= f * 0.28; rx -= f * 0.5;
    }
    // knife lunge
    if (st.knifeT > 0) {
      const f = st.knifeT / 0.42;
      const lunge = Math.sin((1 - f) * Math.PI);
      pz -= lunge * 0.24; px -= lunge * 0.18; rx -= lunge * 0.8;
    }
    // sprint lower
    if (G.player.sprinting && st.adsLerp < 0.5) { rx -= 0.28; px += 0.06; }

    st.viewGroup.position.set(px, py, pz);
    st.viewGroup.rotation.set(rx, 0, bobX * 1.4);

    updateGrenades(dt);
    updateProjectiles(dt);
    updateBox(dt);
    updatePap(dt);
  }

  function consumeCamKick() { const k = st.camKick; st.camKick = 0; return k; }

  return {
    init, update, buildGunMesh, makeGhostGun,
    giveWeapon, switchWeapon, reload, knife, throwGrenade,
    boxUse, boxTake, boxState, papUse, papState,
    consumeCamKick,
    get slots() { return st.slots; },
    get cur() { return st.cur; },
    currentSlot,
    set firing(v) { st.firing = v; if (v) fireOnce(); },
    get firing() { return st.firing; },
    set ads(v) { st.ads = v; },
    get ads() { return st.ads; },
    get busy() { return papSt.state === 'working'; },
    get debug() { return { reloading: st.reloading, switching: st.switching, knifeT: st.knifeT, nextShot: st.nextShot, firing: st.firing, slots: st.slots.length }; },
  };
})();
