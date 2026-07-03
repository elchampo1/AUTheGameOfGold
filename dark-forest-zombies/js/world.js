/* Der Finsterwald — world builder: forest, cabin, barriers, gates, machines */
window.G = window.G || {};

G.world = (function () {
  const W = {
    scene: null,
    boxColliders: [],      // {minX,minZ,maxX,maxZ, id?}
    circleColliders: [],   // {x,z,r}
    occluders: [],         // meshes bullets can hit
    barriers: [],          // window/fence-gap barricades
    gates: [],             // buyable doors / debris
    perkMachines: [],
    wallbuys: [],
    boxSpots: [],
    box: null,             // mystery box refs
    altar: null,
    powerSwitch: null,
    power: false,
    fx: [],                // transient animations
    flames: [],
    mists: [],
    campfirePos: null,
  };

  const T = () => window.THREE;

  /* ============ canvas texture helpers ============ */
  function makeCanvas(w, h, fn) {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    fn(c.getContext('2d'), w, h);
    const tex = new (T()).CanvasTexture(c);
    tex.wrapS = tex.wrapT = T().RepeatWrapping;
    return tex;
  }
  function rand(a, b) { return a + Math.random() * (b - a); }
  function randi(a, b) { return Math.floor(rand(a, b + 1)); }

  function woodTex(horiz, tint) {
    return makeCanvas(256, 256, (g) => {
      g.fillStyle = tint || '#4a3a26'; g.fillRect(0, 0, 256, 256);
      const rows = 6;
      for (let r = 0; r < rows; r++) {
        const y = r * (256 / rows);
        g.fillStyle = `rgba(0,0,0,${rand(0.06, 0.16)})`;
        g.fillRect(0, y, 256, 3);
        for (let i = 0; i < 40; i++) {
          g.strokeStyle = `rgba(${randi(20, 60)},${randi(14, 40)},${randi(6, 20)},${rand(0.15, 0.4)})`;
          g.lineWidth = rand(0.5, 1.6);
          const yy = y + rand(4, 256 / rows - 4);
          g.beginPath(); g.moveTo(rand(-20, 40), yy); g.lineTo(rand(200, 290), yy + rand(-3, 3)); g.stroke();
        }
        if (Math.random() < 0.8) { // knot
          g.fillStyle = 'rgba(20,12,4,0.55)';
          g.beginPath(); g.arc(rand(20, 236), y + 256 / rows / 2, rand(2, 5), 0, 7); g.fill();
        }
      }
      // weathering
      for (let i = 0; i < 500; i++) {
        g.fillStyle = `rgba(0,0,0,${rand(0.02, 0.1)})`;
        g.fillRect(rand(0, 256), rand(0, 256), rand(1, 3), rand(1, 3));
      }
    });
  }

  function groundTex() {
    return makeCanvas(512, 512, (g) => {
      g.fillStyle = '#171812'; g.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 2600; i++) {
        const shade = Math.random();
        if (shade < 0.5) g.fillStyle = `rgba(${randi(24, 44)},${randi(22, 36)},${randi(10, 20)},${rand(0.2, 0.55)})`;
        else if (shade < 0.8) g.fillStyle = `rgba(${randi(14, 26)},${randi(20, 34)},${randi(8, 16)},${rand(0.2, 0.5)})`;
        else g.fillStyle = `rgba(${randi(40, 62)},${randi(34, 48)},${randi(18, 26)},${rand(0.12, 0.3)})`;
        const s = rand(2, 9);
        g.beginPath(); g.ellipse(rand(0, 512), rand(0, 512), s, s * rand(0.4, 1), rand(0, 3), 0, 7); g.fill();
      }
      // twigs
      for (let i = 0; i < 120; i++) {
        g.strokeStyle = `rgba(${randi(30, 55)},${randi(22, 40)},${randi(10, 20)},${rand(0.3, 0.6)})`;
        g.lineWidth = rand(0.6, 1.6);
        const x = rand(0, 512), y = rand(0, 512), a = rand(0, 6.3), l = rand(6, 22);
        g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l); g.stroke();
      }
    });
  }

  function barkTex() {
    return makeCanvas(128, 256, (g) => {
      g.fillStyle = '#2e2620'; g.fillRect(0, 0, 128, 256);
      for (let i = 0; i < 90; i++) {
        g.strokeStyle = `rgba(${randi(10, 30)},${randi(8, 24)},${randi(4, 14)},${rand(0.3, 0.7)})`;
        g.lineWidth = rand(1, 4);
        const x = rand(0, 128);
        g.beginPath(); g.moveTo(x, -10); g.bezierCurveTo(x + rand(-8, 8), 80, x + rand(-8, 8), 170, x + rand(-10, 10), 270); g.stroke();
      }
      for (let i = 0; i < 60; i++) {
        g.fillStyle = `rgba(60,55,45,${rand(0.05, 0.18)})`;
        g.fillRect(rand(0, 128), rand(0, 256), rand(1, 3), rand(4, 14));
      }
    });
  }

  function roofTex() {
    return makeCanvas(256, 256, (g) => {
      g.fillStyle = '#241d16'; g.fillRect(0, 0, 256, 256);
      for (let r = 0; r < 8; r++) {
        const y = r * 32;
        for (let c = 0; c < 8; c++) {
          const x = c * 32 + (r % 2 ? 16 : 0);
          g.fillStyle = `rgba(${randi(28, 46)},${randi(22, 36)},${randi(14, 24)},1)`;
          g.fillRect(x - 16, y, 30, 30);
          g.fillStyle = 'rgba(0,0,0,0.35)'; g.fillRect(x - 16, y + 28, 30, 3);
        }
      }
    });
  }

  function perkLabelTex(perk) {
    return makeCanvas(128, 256, (g) => {
      g.fillStyle = '#101014'; g.fillRect(0, 0, 128, 256);
      g.fillStyle = perk.color; g.globalAlpha = 0.85;
      g.fillRect(8, 8, 112, 176);
      g.globalAlpha = 1;
      g.fillStyle = '#0b0b0e'; g.beginPath(); g.arc(64, 80, 42, 0, 7); g.fill();
      g.fillStyle = perk.color; g.font = 'bold 58px Georgia'; g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText(perk.letter, 64, 84);
      g.fillStyle = '#e8e4da'; g.font = 'bold 17px Trebuchet MS';
      const words = perk.name.split(' ');
      words.forEach((w2, i) => g.fillText(w2.toUpperCase(), 64, 205 + i * 20));
    });
  }

  /* ============ material cache ============ */
  const M = {};
  function initMaterials() {
    const S = T().MeshStandardMaterial;
    M.wall   = new S({ map: woodTex(true, '#453424'), roughness: 0.92 });
    M.wallIn = new S({ map: woodTex(true, '#57452f'), roughness: 0.92 });
    M.plank  = new S({ map: woodTex(true, '#4e3d28'), roughness: 0.95 });
    M.board  = new S({ color: 0x6b5638, map: woodTex(true, '#6b5638'), roughness: 0.95 });
    M.floor  = new S({ map: woodTex(false, '#3c2f1f'), roughness: 0.9 });
    M.roof   = new S({ map: roofTex(), roughness: 0.95 });
    M.ground = new S({ map: groundTex(), roughness: 1.0 });
    M.ground.map.repeat.set(14, 12);
    M.bark   = new S({ map: barkTex(), roughness: 1.0 });
    M.canopy = new S({ color: 0x152a1b, roughness: 1.0 });
    M.deadwood = new S({ color: 0x3a322a, map: barkTex(), roughness: 1.0 });
    M.stone  = new S({ color: 0x55565a, roughness: 0.95 });
    M.darkstone = new S({ color: 0x3a3b40, roughness: 0.95 });
    M.metal  = new S({ color: 0x4a4d52, roughness: 0.5, metalness: 0.6 });
    M.rug    = new S({ color: 0x4a2020, roughness: 1.0 });
  }

  /* ============ primitive helpers ============ */
  function box(sx, sy, sz, mat, x, y, z, opts) {
    opts = opts || {};
    const m = new (T()).Mesh(new (T()).BoxGeometry(sx, sy, sz), mat);
    m.position.set(x, y, z);
    if (opts.ry) m.rotation.y = opts.ry;
    if (opts.rx) m.rotation.x = opts.rx;
    if (opts.rz) m.rotation.z = opts.rz;
    m.castShadow = !opts.noShadow; m.receiveShadow = true;
    W.scene.add(m);
    if (opts.collide) addBoxCollider(x - sx / 2, z - sz / 2, x + sx / 2, z + sz / 2, opts.id);
    if (opts.occlude !== false) W.occluders.push(m);
    return m;
  }
  function addBoxCollider(minX, minZ, maxX, maxZ, id) {
    const c = { minX, minZ, maxX, maxZ, id: id || null };
    W.boxColliders.push(c);
    return c;
  }
  function removeCollidersById(id) {
    W.boxColliders = W.boxColliders.filter(c => c.id !== id);
  }

  /* ============ collision ============ */
  function resolveCircle(x, z, r) {
    for (let iter = 0; iter < 2; iter++) {
      for (let i = 0; i < W.boxColliders.length; i++) {
        const b = W.boxColliders[i];
        const cx = Math.max(b.minX, Math.min(x, b.maxX));
        const cz = Math.max(b.minZ, Math.min(z, b.maxZ));
        let dx = x - cx, dz = z - cz;
        let d2 = dx * dx + dz * dz;
        if (d2 < r * r) {
          if (d2 < 1e-9) { // center inside box: push out along smallest penetration
            const pl = x - b.minX, pr = b.maxX - x, pt = z - b.minZ, pb = b.maxZ - z;
            const m = Math.min(pl, pr, pt, pb);
            if (m === pl) x = b.minX - r; else if (m === pr) x = b.maxX + r;
            else if (m === pt) z = b.minZ - r; else z = b.maxZ + r;
          } else {
            const d = Math.sqrt(d2);
            x = cx + (dx / d) * r; z = cz + (dz / d) * r;
          }
        }
      }
      for (let i = 0; i < W.circleColliders.length; i++) {
        const c = W.circleColliders[i];
        const dx = x - c.x, dz = z - c.z;
        const rr = r + c.r;
        const d2 = dx * dx + dz * dz;
        if (d2 < rr * rr && d2 > 1e-9) {
          const d = Math.sqrt(d2);
          x = c.x + (dx / d) * rr; z = c.z + (dz / d) * rr;
        }
      }
    }
    return { x, z };
  }

  /* ============ zones & gates ============ */
  function zoneOf(x, z) {
    if (x > -7.2 && x < 7.2 && z > -5.2 && z < 5.2) return 'cabin';
    if (x < -16) return 'west';
    if (x > 16) return 'east';
    if (z > 5) return 'front';
    return 'back';
  }

  function gateEdges(zombie) {
    // edges usable for routing: open gates always; window barriers only for zombies
    const edges = [];
    W.gates.forEach(g2 => { if (g2.open) edges.push({ a: g2.zoneA, b: g2.zoneB, via: { type: 'gate', gate: g2 } }); });
    if (zombie) {
      W.barriers.forEach(b => {
        if (b.type === 'window') edges.push({ a: b.zone, b: 'cabin', via: { type: 'window', barrier: b } });
      });
    }
    return edges;
  }

  function zonePath(from, to, zombie) {
    if (from === to) return [];
    const edges = gateEdges(zombie);
    const prev = { [from]: null };
    const q = [from];
    while (q.length) {
      const cur = q.shift();
      if (cur === to) break;
      edges.forEach(e => {
        let nxt = null;
        if (e.a === cur) nxt = e.b; else if (e.b === cur) nxt = e.a;
        if (nxt && !(nxt in prev)) { prev[nxt] = { zone: cur, via: e.via }; q.push(nxt); }
      });
    }
    if (!(to in prev)) return null;
    const path = [];
    let cur = to;
    while (prev[cur]) { path.unshift(prev[cur].via); cur = prev[cur].zone; }
    return path;
  }

  function unlockedZones() {
    const set = { front: true };
    let changed = true;
    while (changed) {
      changed = false;
      W.gates.forEach(g2 => {
        if (!g2.open) return;
        if (set[g2.zoneA] && !set[g2.zoneB]) { set[g2.zoneB] = true; changed = true; }
        if (set[g2.zoneB] && !set[g2.zoneA]) { set[g2.zoneA] = true; changed = true; }
      });
    }
    return set;
  }

  /* ============ fences ============ */
  function fenceLine(x1, z1, x2, z2, gaps) {
    gaps = gaps || []; // [{t0,t1}] param 0..1 along line
    const v = new (T()).Vector2(x2 - x1, z2 - z1);
    const len = v.length();
    const dir = v.clone().normalize();
    // visual posts + rails per solid span; colliders per solid span
    const spans = [];
    let t = 0;
    const sorted = gaps.slice().sort((a, b) => a.t0 - b.t0);
    sorted.forEach(g2 => { if (g2.t0 > t) spans.push([t, g2.t0]); t = Math.max(t, g2.t1); });
    if (t < 1) spans.push([t, 1]);

    spans.forEach(sp => {
      const a = sp[0] * len, b = sp[1] * len;
      const spanLen = b - a;
      if (spanLen < 0.3) return;
      // posts
      const nPosts = Math.max(2, Math.round(spanLen / 2.2) + 1);
      for (let i = 0; i < nPosts; i++) {
        const d = a + (spanLen * i) / (nPosts - 1);
        const px = x1 + dir.x * d, pz = z1 + dir.y * d;
        const post = new (T()).Mesh(new (T()).BoxGeometry(0.14, 1.25, 0.14), M.plank);
        post.position.set(px, 0.62, pz);
        post.rotation.y = rand(-0.06, 0.06);
        post.castShadow = true;
        W.scene.add(post);
      }
      // rails
      const midX = x1 + dir.x * (a + b) / 2, midZ = z1 + dir.y * (a + b) / 2;
      const ang = Math.atan2(dir.y, dir.x);
      [0.5, 0.95].forEach(h => {
        const rail = new (T()).Mesh(new (T()).BoxGeometry(spanLen, 0.09, 0.07), M.plank);
        rail.position.set(midX, h, midZ);
        rail.rotation.y = -ang;
        rail.castShadow = true;
        W.scene.add(rail);
        W.occluders.push(rail);
      });
      // collider strip
      const pad = 0.09;
      addBoxCollider(
        Math.min(x1 + dir.x * a, x1 + dir.x * b) - pad,
        Math.min(z1 + dir.y * a, z1 + dir.y * b) - pad,
        Math.max(x1 + dir.x * a, x1 + dir.x * b) + pad,
        Math.max(z1 + dir.y * a, z1 + dir.y * b) + pad
      );
    });
  }

  /* ============ barriers (boarded gaps) ============ */
  function makeBarrier(id, x, z, dirX, dirZ, type, zone) {
    const grp = new (T()).Group();
    grp.position.set(x, 0, z);
    const ang = Math.atan2(dirX, dirZ); // boards face along dir
    grp.rotation.y = ang;
    W.scene.add(grp);

    const width = type === 'window' ? 1.7 : 2.3;
    // side posts for entry barriers (windows have the wall)
    if (type === 'entry') {
      [-width / 2, width / 2].forEach(off => {
        const p = new (T()).Mesh(new (T()).BoxGeometry(0.18, 2.6, 0.18), M.plank);
        p.position.set(off, 1.3, 0);
        grp.add(p); W.occluders.push(p);
      });
    }
    const heights = type === 'window' ? [1.0, 1.26, 1.52, 1.78, 2.02, 2.24] : [0.5, 0.88, 1.26, 1.64, 2.0, 2.3];
    const boards = heights.map(h => {
      const b = new (T()).Mesh(new (T()).BoxGeometry(width + 0.45, 0.22, 0.06), M.board);
      b.position.set(rand(-0.06, 0.06), h, rand(-0.03, 0.03));
      b.rotation.z = rand(-0.13, 0.13);
      b.castShadow = true;
      grp.add(b);
      return b;
    });

    const dir = new (T()).Vector3(dirX, 0, dirZ).normalize();
    const bar = {
      id, type, zone,
      pos: new (T()).Vector3(x, 0, z),
      dir,
      outside: new (T()).Vector3(x - dir.x * 2.2, 0, z - dir.z * 2.2),
      inside: new (T()).Vector3(x + dir.x * 1.5, 0, z + dir.z * 1.5),
      boards: G.conf.boardsPerBarrier,
      max: G.conf.boardsPerBarrier,
      boardMeshes: boards,
      group: grp,
      climber: null,       // zombie currently climbing
      tearCooldown: 0,
    };
    // solid collider (players can never pass; zombies climb via script)
    const pad = 0.25;
    if (Math.abs(dirX) > Math.abs(dirZ)) addBoxCollider(x - pad, z - width / 2, x + pad, z + width / 2);
    else addBoxCollider(x - width / 2, z - pad, x + width / 2, z + pad);

    syncBarrier(bar);
    W.barriers.push(bar);
    return bar;
  }
  function syncBarrier(bar) {
    bar.boardMeshes.forEach((m, i) => { m.visible = i < bar.boards; });
  }
  function tearBoard(bar) {
    if (bar.boards <= 0) return;
    bar.boards--;
    const m = bar.boardMeshes[bar.boards];
    m.visible = false;
    // flying board fx
    const fly = m.clone();
    fly.visible = true;
    fly.position.copy(m.getWorldPosition(new (T()).Vector3()));
    fly.quaternion.copy(m.getWorldQuaternion(new (T()).Quaternion()));
    W.scene.add(fly);
    const vel = bar.dir.clone().multiplyScalar(rand(3, 5));
    vel.y = rand(2, 4);
    W.fx.push({
      mesh: fly, t: 0, dur: 1.2, vel,
      spin: new (T()).Vector3(rand(-6, 6), rand(-6, 6), rand(-6, 6)),
      update(dt, fx2) {
        fx2.vel.y -= 12 * dt;
        fx2.mesh.position.addScaledVector(fx2.vel, dt);
        fx2.mesh.rotation.x += fx2.spin.x * dt;
        fx2.mesh.rotation.z += fx2.spin.z * dt;
      }
    });
    G.sfx.boardRip();
  }
  function repairBoard(bar) {
    if (bar.boards >= bar.max || bar.climber) return false;
    bar.boards++;
    syncBarrier(bar);
    G.sfx.board();
    return true;
  }

  /* ============ gates (buyable doors / debris) ============ */
  function makeGate(id, x, z, cost, zoneA, zoneB, kind, angleY) {
    const grp = new (T()).Group();
    grp.position.set(x, 0, z);
    grp.rotation.y = angleY || 0;
    W.scene.add(grp);
    const meshes = [];
    if (kind === 'door') {
      const d = new (T()).Mesh(new (T()).BoxGeometry(1.9, 2.45, 0.12), M.plank);
      d.position.set(0, 1.25, 0); d.castShadow = true;
      grp.add(d); meshes.push(d);
      const bar2 = new (T()).Mesh(new (T()).BoxGeometry(1.7, 0.16, 0.16), M.board);
      bar2.position.set(0, 1.4, 0.09); bar2.rotation.z = 0.25;
      grp.add(bar2); meshes.push(bar2);
    } else {
      // debris: pile of crossed planks + branches
      for (let i = 0; i < 7; i++) {
        const p = new (T()).Mesh(new (T()).BoxGeometry(rand(2.2, 3.2), 0.2, rand(0.18, 0.3)), M.board);
        p.position.set(rand(-0.3, 0.3), 0.25 + i * 0.3, rand(-0.15, 0.15));
        p.rotation.z = rand(-0.35, 0.35); p.rotation.y = rand(-0.5, 0.5);
        p.castShadow = true;
        grp.add(p); meshes.push(p);
      }
      for (let i = 0; i < 3; i++) {
        const br = new (T()).Mesh(new (T()).CylinderGeometry(0.06, 0.09, rand(2.4, 3.2), 5), M.deadwood);
        br.position.set(rand(-0.4, 0.4), rand(0.4, 1.6), rand(-0.2, 0.2));
        br.rotation.z = Math.PI / 2 + rand(-0.4, 0.4);
        grp.add(br); meshes.push(br);
      }
    }
    meshes.forEach(m => W.occluders.push(m));
    const colliderId = 'gate_' + id;
    const half = kind === 'door' ? 1.05 : 1.5;
    // collider oriented: use angle to decide axis
    const alongX = Math.abs(Math.sin(angleY || 0)) < 0.5; // door plane faces z => blocks along x span
    if (alongX) addBoxCollider(x - half, z - 0.3, x + half, z + 0.3, colliderId);
    else addBoxCollider(x - 0.3, z - half, x + 0.3, z + half, colliderId);

    const gate = {
      id, cost, zoneA, zoneB, kind, open: false,
      pos: new (T()).Vector3(x, 0, z),
      waypoint: new (T()).Vector3(x, 0, z),
      group: grp, colliderId,
      name: kind === 'door' ? 'Door' : 'Clear Debris',
    };
    W.gates.push(gate);
    return gate;
  }
  function openGate(gate) {
    if (gate.open) return;
    gate.open = true;
    removeCollidersById(gate.colliderId);
    if (gate.kind === 'door') {
      W.fx.push({
        t: 0, dur: 0.9, mesh: gate.group,
        update(dt, fx2) {
          gate.group.rotation.y += dt * 2.2;
          gate.group.position.y -= 0; // hinge-less swing: rotate whole group
        },
        onEnd() { gate.group.visible = false; }
      });
    } else {
      W.fx.push({
        t: 0, dur: 1.1, mesh: gate.group,
        update(dt, fx2) {
          gate.group.position.y -= dt * 1.8;
          gate.group.rotation.z = (gate.group.rotation.z || 0) + dt * 0.3;
        },
        onEnd() { gate.group.visible = false; }
      });
    }
    G.sfx.cash();
    if (G.zombies) G.zombies.onWorldChanged();
  }

  /* ============ cabin ============ */
  function buildCabin() {
    const th = 0.32, h = 3.6;
    function wallSeg(x1, x2, zc, y0, y1, mat) { // wall run along x
      const cx = (x1 + x2) / 2, sx = Math.abs(x2 - x1), sy = y1 - y0;
      return box(sx, sy, th, mat || M.wall, cx, y0 + sy / 2, zc, { noShadow: false });
    }
    function wallSegZ(z1, z2, xc, y0, y1, mat) {
      const cz = (z1 + z2) / 2, sz = Math.abs(z2 - z1), sy = y1 - y0;
      const m = new (T()).Mesh(new (T()).BoxGeometry(th, sy, sz), mat || M.wall);
      m.position.set(xc, y0 + sy / 2, cz);
      m.castShadow = true; m.receiveShadow = true;
      W.scene.add(m); W.occluders.push(m);
      return m;
    }

    /* front wall z=+5 : door x -1..1, windows @ -4.5 & 4.5 (1.6 wide) */
    [[-7, -5.3], [-3.7, -1], [1, 3.7], [5.3, 7]].forEach(s => wallSeg(s[0], s[1], 5, 0, h));
    [[-5.3, -3.7], [3.7, 5.3]].forEach(s => { wallSeg(s[0], s[1], 5, 0, 0.9); wallSeg(s[0], s[1], 5, 2.3, h); });
    wallSeg(-1, 1, 5, 2.5, h); // door lintel
    addBoxCollider(-7 - th / 2, 5 - th / 2, -1, 5 + th / 2);
    addBoxCollider(1, 5 - th / 2, 7 + th / 2, 5 + th / 2);

    /* back wall z=-5 : door x -1..1, window @ 4.5 */
    [[-7, -1], [1, 3.7], [5.3, 7]].forEach(s => wallSeg(s[0], s[1], -5, 0, h));
    wallSeg(3.7, 5.3, -5, 0, 0.9); wallSeg(3.7, 5.3, -5, 2.3, h);
    wallSeg(-1, 1, -5, 2.5, h);
    addBoxCollider(-7 - th / 2, -5 - th / 2, -1, -5 + th / 2);
    addBoxCollider(1, -5 - th / 2, 7 + th / 2, -5 + th / 2);

    /* west wall x=-7 : window @ z 0 */
    [[-5, -0.8], [0.8, 5]].forEach(s => wallSegZ(s[0], s[1], -7, 0, h));
    wallSegZ(-0.8, 0.8, -7, 0, 0.9); wallSegZ(-0.8, 0.8, -7, 2.3, h);
    addBoxCollider(-7 - th / 2, -5, -7 + th / 2, 5);

    /* east wall x=+7 : window @ z 0 */
    [[-5, -0.8], [0.8, 5]].forEach(s => wallSegZ(s[0], s[1], 7, 0, h));
    wallSegZ(-0.8, 0.8, 7, 0, 0.9); wallSegZ(-0.8, 0.8, 7, 2.3, h);
    addBoxCollider(7 - th / 2, -5, 7 + th / 2, 5);

    /* floor + rug */
    const floor = new (T()).Mesh(new (T()).PlaneGeometry(14, 10), M.floor);
    floor.rotation.x = -Math.PI / 2; floor.position.set(0, 0.03, 0);
    floor.receiveShadow = true;
    W.scene.add(floor);
    const rug = new (T()).Mesh(new (T()).PlaneGeometry(3.4, 2.4), M.rug);
    rug.rotation.x = -Math.PI / 2; rug.position.set(-1, 0.045, 0.5);
    W.scene.add(rug);

    /* roof: two slopes + gables */
    const slopeLen = Math.sqrt(5.5 * 5.5 + 2.1 * 2.1);
    const ang = Math.atan2(2.1, 5.5);
    const r1 = new (T()).Mesh(new (T()).BoxGeometry(15.2, 0.16, slopeLen), M.roof);
    r1.position.set(0, h + 1.05, 2.6); r1.rotation.x = ang;
    r1.castShadow = true; W.scene.add(r1); W.occluders.push(r1);
    const r2 = new (T()).Mesh(new (T()).BoxGeometry(15.2, 0.16, slopeLen), M.roof);
    r2.position.set(0, h + 1.05, -2.6); r2.rotation.x = -ang;
    r2.castShadow = true; W.scene.add(r2); W.occluders.push(r2);
    // gable triangles
    [-7, 7].forEach(gx => {
      const shape = new (T()).Shape();
      shape.moveTo(-5.2, 0); shape.lineTo(5.2, 0); shape.lineTo(0, 2.05); shape.closePath();
      const geo = new (T()).ShapeGeometry(shape);
      const m = new (T()).Mesh(geo, M.wall);
      m.position.set(gx, h, 0); m.rotation.y = Math.PI / 2;
      const m2 = m.clone(); m2.rotation.y = -Math.PI / 2;
      W.scene.add(m); W.scene.add(m2);
      W.occluders.push(m, m2);
    });

    /* porch */
    const porch = new (T()).Mesh(new (T()).BoxGeometry(5.4, 0.1, 2.2), M.floor);
    porch.position.set(0, 0.05, 6.2); porch.receiveShadow = true;
    W.scene.add(porch);
    [-2.4, 2.4].forEach(px => {
      const post = new (T()).Mesh(new (T()).BoxGeometry(0.16, 2.6, 0.16), M.plank);
      post.position.set(px, 1.3, 7.1); post.castShadow = true;
      W.scene.add(post); W.occluders.push(post);
      W.circleColliders.push({ x: px, z: 7.1, r: 0.14 });
    });
    const overhang = new (T()).Mesh(new (T()).BoxGeometry(5.8, 0.12, 2.6), M.roof);
    overhang.position.set(0, 2.7, 6.3); overhang.rotation.x = 0.12;
    W.scene.add(overhang); W.occluders.push(overhang);

    /* furniture */
    const tbl = box(1.7, 0.09, 0.9, M.plank, -3.6, 0.86, 1.6, { collide: true });
    [[-4.35, 1.25], [-2.85, 1.25], [-4.35, 1.95], [-2.85, 1.95]].forEach(p => {
      const leg = new (T()).Mesh(new (T()).BoxGeometry(0.09, 0.85, 0.09), M.plank);
      leg.position.set(p[0], 0.43, p[1]); W.scene.add(leg);
    });
    box(2.0, 0.5, 0.9, M.plank, -5.4, 0.28, 3.6, { collide: true });          // cot
    box(0.9, 1.7, 0.4, M.plank, -6.4, 0.85, -3.4, { collide: true });          // shelf
    // lantern on table
    const lamp = new (T()).Mesh(new (T()).CylinderGeometry(0.09, 0.12, 0.3, 8), M.metal);
    lamp.position.set(-3.6, 1.06, 1.6); W.scene.add(lamp);
    const glow = new (T()).Mesh(new (T()).SphereGeometry(0.07, 8, 8),
      new (T()).MeshBasicMaterial({ color: 0xffc873 }));
    glow.position.set(-3.6, 1.05, 1.6); W.scene.add(glow);
    const light = new (T()).PointLight(0xff9d4d, 0.9, 13, 2);
    light.position.set(-3.6, 1.4, 1.6);
    W.scene.add(light);
    W.flames.push({ light, base: 0.9, pos: light.position });
  }

  /* ============ trees ============ */
  function buildForest() {
    const three = T();
    const keepOut = [
      { x: 0, z: 0, r: 11 },        // cabin + surroundings
      { x: 0, z: 15, r: 4 },        // campfire
      { x: 0, z: 6.2, r: 3 },       // porch
      { x: 0, z: -20, r: 4 },       // shed
      { x: -9, z: -20, r: 3.5 },    // altar
      { x: 6.5, z: 9.5, r: 2 }, { x: 4.5, z: -8.5, r: 2 }, { x: -26, z: 0, r: 2 }, // perks outdoors
      { x: -28, z: 16, r: 2.2 }, { x: 26, z: 14, r: 2.2 }, { x: 10, z: -16, r: 2.2 }, // box spots
      { x: 9, z: 16, r: 2 },        // grenade crate
      { x: -9, z: 19, r: 2 }, { x: -27, z: 8, r: 2.4 }, { x: 26, z: 6, r: 3 }, // wall buys
    ];
    W.gates.forEach(g2 => keepOut.push({ x: g2.pos.x, z: g2.pos.z, r: 3.2 }));
    W.barriers.forEach(b => keepOut.push({ x: b.pos.x, z: b.pos.z, r: 3.4 }));

    const pines = [], deads = [];
    function tryPlace(arr, x, z, inside) {
      for (const k of keepOut) {
        const dx = x - k.x, dz = z - k.z;
        if (dx * dx + dz * dz < k.r * k.r) return false;
      }
      for (const p of pines.concat(deads)) {
        const dx = x - p.x, dz = z - p.z;
        if (dx * dx + dz * dz < 7) return false;
      }
      arr.push({ x, z, s: rand(0.8, 1.5), inside });
      return true;
    }
    // inside playable bounds
    let placed = 0, tries = 0;
    while (placed < 62 && tries < 3000) {
      tries++;
      const x = rand(-33, 33), z = rand(-25, 25);
      if (zoneOf(x, z) === 'cabin') continue;
      if (Math.abs(x) < 16 && z > 5 && z < 26 && Math.random() < 0.5) continue; // thinner in spawn
      const arr = Math.random() < 0.62 ? pines : deads;
      if (tryPlace(arr, x, z, true)) placed++;
    }
    // decorative ring outside
    placed = 0; tries = 0;
    while (placed < 210 && tries < 6000) {
      tries++;
      const x = rand(-62, 62), z = rand(-55, 55);
      if (Math.abs(x) < 35.5 && Math.abs(z) < 27.5) continue;
      const arr = Math.random() < 0.6 ? pines : deads;
      if (tryPlace(arr, x, z, false)) placed++;
    }

    // colliders for inside trees
    pines.concat(deads).forEach(p => {
      if (p.inside) W.circleColliders.push({ x: p.x, z: p.z, r: 0.42 * p.s + 0.12 });
    });

    const dummy = new three.Object3D();

    /* pine trunks */
    const trunkGeo = new three.CylinderGeometry(0.22, 0.38, 5.4, 7);
    const trunkMesh = new three.InstancedMesh(trunkGeo, M.bark, pines.length);
    pines.forEach((p, i) => {
      dummy.position.set(p.x, 2.7 * p.s, p.z);
      dummy.scale.set(p.s, p.s, p.s);
      dummy.rotation.set(0, rand(0, 6.3), rand(-0.03, 0.03));
      dummy.updateMatrix();
      trunkMesh.setMatrixAt(i, dummy.matrix);
    });
    trunkMesh.castShadow = true; trunkMesh.receiveShadow = true;
    W.scene.add(trunkMesh); W.occluders.push(trunkMesh);

    /* pine canopies: 3 cones per tree */
    const coneGeo = new three.ConeGeometry(1.9, 3.2, 8);
    const canopyMesh = new three.InstancedMesh(coneGeo, M.canopy, pines.length * 3);
    pines.forEach((p, i) => {
      for (let k = 0; k < 3; k++) {
        const scale = (1.15 - k * 0.28) * p.s;
        dummy.position.set(p.x, (3.2 + k * 1.7) * p.s, p.z);
        dummy.scale.set(scale, scale * 0.95, scale);
        dummy.rotation.set(0, rand(0, 6.3), 0);
        dummy.updateMatrix();
        canopyMesh.setMatrixAt(i * 3 + k, dummy.matrix);
      }
    });
    canopyMesh.castShadow = true;
    W.scene.add(canopyMesh); W.occluders.push(canopyMesh);

    /* dead trees: gnarled trunks + branches */
    const dTrunkGeo = new three.CylinderGeometry(0.14, 0.34, 6.4, 6);
    const dTrunkMesh = new three.InstancedMesh(dTrunkGeo, M.deadwood, deads.length);
    deads.forEach((p, i) => {
      dummy.position.set(p.x, 3.2 * p.s, p.z);
      dummy.scale.set(p.s, p.s, p.s);
      dummy.rotation.set(rand(-0.06, 0.06), rand(0, 6.3), rand(-0.08, 0.08));
      dummy.updateMatrix();
      dTrunkMesh.setMatrixAt(i, dummy.matrix);
    });
    dTrunkMesh.castShadow = true;
    W.scene.add(dTrunkMesh); W.occluders.push(dTrunkMesh);

    const branchGeo = new three.CylinderGeometry(0.035, 0.07, 2.3, 5);
    const branchMesh = new three.InstancedMesh(branchGeo, M.deadwood, deads.length * 3);
    deads.forEach((p, i) => {
      for (let k = 0; k < 3; k++) {
        const h = (2.8 + k * 1.3) * p.s;
        const a = rand(0, 6.3);
        dummy.position.set(p.x + Math.cos(a) * 0.8 * p.s, h, p.z + Math.sin(a) * 0.8 * p.s);
        dummy.scale.set(p.s, p.s, p.s);
        dummy.rotation.set(rand(0.7, 1.3) * (Math.random() < 0.5 ? 1 : -1), a, rand(-0.4, 0.4));
        dummy.updateMatrix();
        branchMesh.setMatrixAt(i * 3 + k, dummy.matrix);
      }
    });
    W.scene.add(branchMesh);

    /* stumps, logs, rocks */
    for (let i = 0; i < 10; i++) {
      const x = rand(-32, 32), z = rand(-24, 24);
      if (zoneOf(x, z) === 'cabin') continue;
      let bad = false;
      for (const k of keepOut) { const dx = x - k.x, dz = z - k.z; if (dx * dx + dz * dz < k.r * k.r) bad = true; }
      if (bad) continue;
      const type = Math.random();
      if (type < 0.4) {
        const st = new three.Mesh(new three.CylinderGeometry(0.4, 0.5, 0.55, 8), M.deadwood);
        st.position.set(x, 0.27, z); st.castShadow = true;
        W.scene.add(st); W.occluders.push(st);
        W.circleColliders.push({ x, z, r: 0.5 });
      } else if (type < 0.7) {
        const lg = new three.Mesh(new three.CylinderGeometry(0.28, 0.32, rand(2.4, 3.6), 7), M.deadwood);
        lg.position.set(x, 0.3, z); lg.rotation.z = Math.PI / 2; lg.rotation.y = rand(0, 6.3);
        lg.castShadow = true;
        W.scene.add(lg); W.occluders.push(lg);
        W.circleColliders.push({ x, z, r: 0.9 });
      } else {
        const rk = new three.Mesh(new three.DodecahedronGeometry(rand(0.5, 0.9)), M.darkstone);
        rk.position.set(x, 0.3, z); rk.rotation.set(rand(0, 3), rand(0, 3), 0);
        rk.castShadow = true;
        W.scene.add(rk); W.occluders.push(rk);
        W.circleColliders.push({ x, z, r: 0.7 });
      }
    }

    /* hanging stick figures (twig totems) */
    const stickMat = new three.MeshStandardMaterial({ color: 0x2b241c, roughness: 1 });
    const totemSpots = [[-11, -17], [12, -19], [-24, -8], [23, -3], [-20, 20], [7, 22]];
    totemSpots.forEach(s => {
      const g2 = new three.Group();
      g2.position.set(s[0], rand(2.2, 3.0), s[1]);
      const mk = (sx, sy, x, y, rz) => {
        const m = new three.Mesh(new three.CylinderGeometry(0.02, 0.03, sy, 4), stickMat);
        m.position.set(x, y, 0); m.rotation.z = rz || 0;
        g2.add(m);
      };
      mk(0, 0.55, 0, 0, 0);                 // body
      mk(0, 0.4, -0.13, 0.1, 1.1);          // arms
      mk(0, 0.4, 0.13, 0.1, -1.1);
      mk(0, 0.3, -0.07, -0.36, 0.35);       // legs
      mk(0, 0.3, 0.07, -0.36, -0.35);
      const string = new three.Mesh(new three.CylinderGeometry(0.008, 0.008, 1.2, 3), stickMat);
      string.position.set(0, 0.9, 0);
      g2.add(string);
      g2.rotation.y = rand(0, 6.3);
      W.scene.add(g2);
      W.mists.push({ sway: g2, phase: rand(0, 6) }); // reuse mist updater for sway
    });
  }

  /* ============ perk machines ============ */
  function makePerkMachine(perkId, x, z, angleY) {
    const perk = G.PERKS[perkId];
    const grp = new (T()).Group();
    grp.position.set(x, 0, z); grp.rotation.y = angleY;
    const bodyMat = new (T()).MeshStandardMaterial({ color: 0x22242a, roughness: 0.6, metalness: 0.3 });
    const body = new (T()).Mesh(new (T()).BoxGeometry(0.95, 1.95, 0.7), bodyMat);
    body.position.y = 0.98; body.castShadow = true;
    grp.add(body); W.occluders.push(body);
    const labelTex = perkLabelTex(perk);
    const faceMat = new (T()).MeshStandardMaterial({
      map: labelTex, emissive: new (T()).Color(perk.color), emissiveMap: labelTex,
      emissiveIntensity: 0.06, roughness: 0.5
    });
    const face = new (T()).Mesh(new (T()).PlaneGeometry(0.82, 1.7), faceMat);
    face.position.set(0, 1.02, 0.36);
    grp.add(face);
    W.scene.add(grp);
    addBoxCollider(x - 0.55, z - 0.45, x + 0.55, z + 0.45);
    const mach = { perkId, perk, pos: new (T()).Vector3(x, 0, z), group: grp, faceMat };
    W.perkMachines.push(mach);
    return mach;
  }

  /* ============ mystery box ============ */
  function buildBox() {
    const three = T();
    const grp = new three.Group();
    const baseMat = new three.MeshStandardMaterial({ map: woodTex(true, '#3a2c1a'), roughness: 0.85 });
    const trimMat = new three.MeshStandardMaterial({ color: 0x8a6a20, roughness: 0.4, metalness: 0.7 });
    const base = new three.Mesh(new three.BoxGeometry(1.5, 0.62, 0.8), baseMat);
    base.position.y = 0.31; base.castShadow = true;
    grp.add(base);
    [[-0.72, 0], [0.72, 0]].forEach(p => {
      const t = new three.Mesh(new three.BoxGeometry(0.08, 0.66, 0.84), trimMat);
      t.position.set(p[0], 0.31, p[1]);
      grp.add(t);
    });
    const qMat = new three.MeshBasicMaterial({ color: 0x86b7ff });
    for (let i = 0; i < 3; i++) {
      const q = new three.Mesh(new three.PlaneGeometry(0.16, 0.3), qMat);
      q.position.set(-0.4 + i * 0.4, 0.34, 0.41);
      grp.add(q);
    }
    const lid = new three.Group();
    const lidMesh = new three.Mesh(new three.BoxGeometry(1.5, 0.14, 0.8), baseMat);
    lidMesh.position.set(0, 0.07, 0.4); // pivot at back edge
    lid.add(lidMesh);
    lid.position.set(0, 0.62, -0.4);
    grp.add(lid);
    // inner glow
    const innerGlow = new three.Mesh(new three.PlaneGeometry(1.4, 0.72),
      new three.MeshBasicMaterial({ color: 0x9fc4ff, transparent: true, opacity: 0.0, side: three.DoubleSide }));
    innerGlow.rotation.x = -Math.PI / 2;
    innerGlow.position.y = 0.64;
    grp.add(innerGlow);
    // beam
    const beamMat = new three.MeshBasicMaterial({
      color: 0x86b7ff, transparent: true, opacity: 0.16, side: three.DoubleSide,
      blending: three.AdditiveBlending, depthWrite: false, fog: false
    });
    const beam = new three.Mesh(new three.CylinderGeometry(0.32, 0.55, 34, 10, 1, true), beamMat);
    beam.position.y = 17;
    grp.add(beam);
    // floating display anchor
    const display = new three.Group();
    display.position.set(0, 1.35, 0);
    grp.add(display);
    W.scene.add(grp);
    W.box = { group: grp, lid, beam, display, innerGlow, spotIndex: 0, colliderId: 'mysterybox' };
  }
  function placeBox(spotIndex) {
    const spot = W.boxSpots[spotIndex];
    W.box.spotIndex = spotIndex;
    W.box.group.position.set(spot.x, 0, spot.z);
    W.box.group.rotation.y = spot.angleY;
    removeCollidersById(W.box.colliderId);
    // oriented collider approx: use bounding square
    addBoxCollider(spot.x - 0.85, spot.z - 0.85, spot.x + 0.85, spot.z + 0.85, W.box.colliderId);
  }

  /* ============ altar (pack-a-punch) ============ */
  function buildAltar() {
    const three = T();
    const grp = new three.Group();
    grp.position.set(-9, 0, -20);
    const slab = new three.Mesh(new three.BoxGeometry(2.1, 0.9, 1.1), M.stone);
    slab.position.y = 0.45; slab.castShadow = true;
    grp.add(slab); W.occluders.push(slab);
    const top = new three.Mesh(new three.BoxGeometry(2.3, 0.14, 1.3), M.darkstone);
    top.position.y = 0.97;
    grp.add(top);
    // standing stones ring
    for (let i = 0; i < 5; i++) {
      const a = (i / 5) * Math.PI * 2;
      const st = new three.Mesh(new three.BoxGeometry(0.5, rand(1.4, 2.1), 0.4), M.darkstone);
      st.position.set(Math.cos(a) * 3.2, 0.8, Math.sin(a) * 3.2);
      st.rotation.y = a + rand(-0.2, 0.2);
      st.castShadow = true;
      grp.add(st); W.occluders.push(st);
      W.circleColliders.push({ x: -9 + Math.cos(a) * 3.2, z: -20 + Math.sin(a) * 3.2, r: 0.4 });
    }
    // candles
    const candleMat = new three.MeshStandardMaterial({ color: 0xd8cba8, roughness: 0.8 });
    [[-0.8, -0.3], [0.8, -0.35], [0.1, 0.4]].forEach(p => {
      const c = new three.Mesh(new three.CylinderGeometry(0.05, 0.06, 0.22, 6), candleMat);
      c.position.set(p[0], 1.14, p[1]);
      grp.add(c);
    });
    const cLight = new three.PointLight(0xff9040, 0.55, 7, 2);
    cLight.position.set(-9, 1.6, -20);
    W.scene.add(cLight);
    W.flames.push({ light: cLight, base: 0.55, pos: cLight.position });
    // runes glow ring (visible when powered)
    const runeMat = new three.MeshBasicMaterial({ color: 0xb03aff, transparent: true, opacity: 0.0, side: three.DoubleSide });
    const runes = new three.Mesh(new three.RingGeometry(1.4, 1.75, 24), runeMat);
    runes.rotation.x = -Math.PI / 2; runes.position.y = 0.06;
    grp.add(runes);
    W.scene.add(grp);
    addBoxCollider(-9 - 1.1, -20 - 0.6, -9 + 1.1, -20 + 0.6);
    W.altar = { pos: new three.Vector3(-9, 0, -20), group: grp, runeMat, busy: false, displayGroup: new three.Group() };
    W.altar.displayGroup.position.set(-9, 1.35, -20);
    W.scene.add(W.altar.displayGroup);
  }

  /* ============ power shed ============ */
  function buildShed() {
    const three = T();
    const h = 2.7, th = 0.24;
    // walls: opening on +z face (x -0.7..0.7)
    box(4, h, th, M.wall, 0, h / 2, -21.5, { collide: true });                       // back
    box(th, h, 3, M.wall, -2, h / 2, -20, { collide: true });                        // left
    box(th, h, 3, M.wall, 2, h / 2, -20, { collide: true });                         // right
    box(1.3, h, th, M.wall, -1.35, h / 2, -18.5, { collide: true });                 // front-left of opening
    box(1.3, h, th, M.wall, 1.35, h / 2, -18.5, { collide: true });                  // front-right
    box(1.4, h - 2.1, th, M.wall, 0, 2.1 + (h - 2.1) / 2, -18.5);                    // lintel
    const roof = new three.Mesh(new three.BoxGeometry(4.6, 0.14, 3.6), M.roof);
    roof.position.set(0, h + 0.1, -20); roof.rotation.z = 0.06;
    roof.castShadow = true;
    W.scene.add(roof); W.occluders.push(roof);

    // switch panel on interior back wall
    const panel = new three.Mesh(new three.BoxGeometry(0.6, 0.9, 0.12), M.metal);
    panel.position.set(0, 1.5, -21.3);
    W.scene.add(panel);
    const lever = new three.Mesh(new three.BoxGeometry(0.09, 0.5, 0.09), new three.MeshStandardMaterial({ color: 0xa33327, roughness: 0.5 }));
    lever.position.set(0, 1.45, -21.2);
    lever.rotation.x = 0.7; // down = off
    W.scene.add(lever);
    const shedLight = new three.PointLight(0xffb36b, 0, 9, 2);
    shedLight.position.set(0, 2.2, -20);
    W.scene.add(shedLight);
    W.powerSwitch = { pos: new three.Vector3(0, 0, -20.8), lever, light: shedLight, used: false };
  }

  /* ============ campfire ============ */
  function buildCampfire() {
    const three = T();
    const x = 0, z = 15;
    W.campfirePos = new three.Vector3(x, 0, z);
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2;
      const st = new three.Mesh(new three.DodecahedronGeometry(rand(0.16, 0.24)), M.darkstone);
      st.position.set(x + Math.cos(a) * 0.75, 0.12, z + Math.sin(a) * 0.75);
      W.scene.add(st);
    }
    for (let i = 0; i < 3; i++) {
      const lg = new three.Mesh(new three.CylinderGeometry(0.08, 0.1, 1.1, 5), M.deadwood);
      lg.position.set(x, 0.16, z);
      lg.rotation.z = Math.PI / 2 - 0.35; lg.rotation.y = (i / 3) * Math.PI * 2;
      W.scene.add(lg);
    }
    // flames: two additive cones
    const fMat1 = new three.MeshBasicMaterial({ color: 0xff8830, transparent: true, opacity: 0.85, blending: three.AdditiveBlending, depthWrite: false });
    const fMat2 = new three.MeshBasicMaterial({ color: 0xffd370, transparent: true, opacity: 0.9, blending: three.AdditiveBlending, depthWrite: false });
    const f1 = new three.Mesh(new three.ConeGeometry(0.42, 1.15, 7), fMat1);
    f1.position.set(x, 0.7, z);
    const f2 = new three.Mesh(new three.ConeGeometry(0.22, 0.75, 7), fMat2);
    f2.position.set(x, 0.55, z);
    W.scene.add(f1); W.scene.add(f2);
    const light = new three.PointLight(0xff7d33, 1.5, 20, 2);
    light.position.set(x, 1.2, z);
    W.scene.add(light);
    W.flames.push({ light, base: 1.5, pos: light.position, cones: [f1, f2] });
    W.circleColliders.push({ x, z, r: 0.85 });
    // sitting log
    const sit = new three.Mesh(new three.CylinderGeometry(0.26, 0.28, 2.6, 7), M.deadwood);
    sit.position.set(x - 2.1, 0.28, z + 1.3); sit.rotation.z = Math.PI / 2; sit.rotation.y = 0.5;
    sit.castShadow = true;
    W.scene.add(sit); W.occluders.push(sit);
    W.circleColliders.push({ x: x - 2.1, z: z + 1.3, r: 0.8 });
  }

  /* ============ sky, ground, lights, mist ============ */
  function buildEnvironment() {
    const three = T();
    W.scene.fog = new three.FogExp2(0x04060b, 0.03);
    W.scene.background = new three.Color(0x04060b);

    /* ground */
    const ground = new three.Mesh(new three.PlaneGeometry(150, 130), M.ground);
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    W.scene.add(ground);
    const outer = new three.Mesh(new three.PlaneGeometry(500, 500),
      new three.MeshStandardMaterial({ color: 0x0c0e09, roughness: 1 }));
    outer.rotation.x = -Math.PI / 2; outer.position.y = -0.02;
    W.scene.add(outer);

    /* sky dome with stars */
    const skyTex = makeCanvas(1024, 512, (g) => {
      const grad = g.createLinearGradient(0, 0, 0, 512);
      grad.addColorStop(0, '#070b16'); grad.addColorStop(0.55, '#05070d'); grad.addColorStop(1, '#020304');
      g.fillStyle = grad; g.fillRect(0, 0, 1024, 512);
      for (let i = 0; i < 420; i++) {
        const y = Math.pow(Math.random(), 1.6) * 300;
        g.fillStyle = `rgba(255,255,255,${rand(0.15, 0.85)})`;
        const s = Math.random() < 0.92 ? 1 : 2;
        g.fillRect(rand(0, 1024), y, s, s);
      }
    });
    const skyMat = new three.MeshBasicMaterial({ map: skyTex, side: three.BackSide, fog: false });
    const sky = new three.Mesh(new three.SphereGeometry(340, 24, 12), skyMat);
    W.scene.add(sky);

    /* moon */
    const moonTex = makeCanvas(128, 128, (g) => {
      const grad = g.createRadialGradient(64, 64, 8, 64, 64, 62);
      grad.addColorStop(0, 'rgba(232,238,248,1)');
      grad.addColorStop(0.5, 'rgba(205,216,235,0.95)');
      grad.addColorStop(0.8, 'rgba(140,160,200,0.3)');
      grad.addColorStop(1, 'rgba(120,140,180,0)');
      g.fillStyle = grad; g.fillRect(0, 0, 128, 128);
      // craters
      for (let i = 0; i < 7; i++) {
        g.fillStyle = 'rgba(150,165,195,0.5)';
        g.beginPath(); g.arc(rand(35, 90), rand(35, 90), rand(3, 8), 0, 7); g.fill();
      }
    });
    const moon = new three.Sprite(new three.SpriteMaterial({ map: moonTex, fog: false, transparent: true }));
    moon.scale.set(46, 46, 1);
    moon.position.set(-140, 190, -220);
    W.scene.add(moon);

    /* lights */
    W.scene.add(new three.AmbientLight(0x27324a, 0.5));
    const hemi = new three.HemisphereLight(0x2c3c58, 0x0d0f0a, 0.35);
    W.scene.add(hemi);
    const moonLight = new three.DirectionalLight(0x93aede, 0.4);
    moonLight.position.set(-60, 90, -95);
    moonLight.castShadow = true;
    moonLight.shadow.mapSize.set(1024, 1024);
    moonLight.shadow.camera.left = -50; moonLight.shadow.camera.right = 50;
    moonLight.shadow.camera.top = 50; moonLight.shadow.camera.bottom = -50;
    moonLight.shadow.camera.far = 260;
    moonLight.shadow.bias = -0.0015;
    W.scene.add(moonLight);

    /* porch lantern */
    const porchLight = new three.PointLight(0xffab5e, 0.75, 11, 2);
    porchLight.position.set(2.3, 2.3, 6.1);
    W.scene.add(porchLight);
    W.flames.push({ light: porchLight, base: 0.75, pos: porchLight.position });
    const bulb = new three.Mesh(new three.SphereGeometry(0.06, 8, 8), new three.MeshBasicMaterial({ color: 0xffc873 }));
    bulb.position.copy(porchLight.position);
    W.scene.add(bulb);

    /* ground mist planes */
    const mistTex = makeCanvas(128, 128, (g) => {
      const grad = g.createRadialGradient(64, 64, 6, 64, 64, 62);
      grad.addColorStop(0, 'rgba(160,175,195,0.55)');
      grad.addColorStop(1, 'rgba(160,175,195,0)');
      g.fillStyle = grad; g.fillRect(0, 0, 128, 128);
    });
    for (let i = 0; i < 9; i++) {
      const m = new three.Mesh(new three.PlaneGeometry(rand(14, 26), rand(14, 26)),
        new three.MeshBasicMaterial({ map: mistTex, transparent: true, opacity: rand(0.05, 0.1), depthWrite: false }));
      m.rotation.x = -Math.PI / 2;
      m.position.set(rand(-30, 30), rand(0.3, 0.9), rand(-24, 24));
      W.scene.add(m);
      W.mists.push({ mesh: m, vx: rand(-0.25, 0.25), vz: rand(-0.2, 0.2), baseY: m.position.y, phase: rand(0, 6) });
    }
  }

  /* ============ wall buys & grenade crate ============ */
  function makeWallBuy(weaponId, cost, x, y, z, angleY, standalone) {
    const three = T();
    const grp = new three.Group();
    grp.position.set(x, y, z); grp.rotation.y = angleY;
    // plank backing
    const back = new three.Mesh(new three.BoxGeometry(1.7, 0.75, 0.06), M.plank);
    grp.add(back);
    if (standalone) {
      [-0.7, 0.7].forEach(off => {
        const post = new three.Mesh(new three.BoxGeometry(0.13, y + 0.8, 0.13), M.plank);
        post.position.set(off, -y / 2 + 0.4 - 0.4, -0.05);
        post.position.y = (y + 0.8) / 2 - y; // base at ground
        grp.add(post);
        W.occluders.push(post);
      });
    }
    // ghost gun (chalk-style) added later by weapons module
    W.scene.add(grp);
    const wb = { weaponId, cost, pos: new three.Vector3(x, 0, z), group: grp, gunAdded: false };
    W.wallbuys.push(wb);
    return wb;
  }

  function buildWallBuys() {
    // kar98k — standing sign in front yard
    makeWallBuy('kar98k', G.WALLBUYS.kar98k, -9, 1.5, 19, 0.9, true);
    // carbine — cabin interior front wall
    makeWallBuy('carbine', G.WALLBUYS.carbine, 2.3, 1.6, 4.72, Math.PI);
    // trench gun — east woodshed
    const shedX = 26, shedZ = 6;
    box(3, 2.3, 0.2, M.wall, shedX, 1.15, shedZ - 1.2, { collide: true });
    box(0.2, 2.3, 2.2, M.wall, shedX - 1.5, 1.15, shedZ, { collide: true });
    box(0.2, 2.3, 2.2, M.wall, shedX + 1.5, 1.15, shedZ, { collide: true });
    const sroof = box(3.6, 0.12, 3, M.roof, shedX, 2.36, shedZ, { noShadow: false });
    sroof.rotation.x = 0.1;
    makeWallBuy('trench', G.WALLBUYS.trench, shedX, 1.4, shedZ - 1.05, 0);
    // thompson — big dead tree west
    const bigTrunk = new (T()).Mesh(new (T()).CylinderGeometry(0.5, 0.75, 7.5, 8), M.deadwood);
    bigTrunk.position.set(-27, 3.75, 8); bigTrunk.castShadow = true;
    W.scene.add(bigTrunk); W.occluders.push(bigTrunk);
    W.circleColliders.push({ x: -27, z: 8, r: 0.85 });
    makeWallBuy('thompson', G.WALLBUYS.thompson, -27, 1.55, 8.85, 0);
    // bar — power shed front wall
    makeWallBuy('bar', G.WALLBUYS.bar, 1.35, 1.5, -18.36, 0);
    // grenade crate front yard
    const crate = box(1.1, 0.7, 0.8, M.plank, 9, 0.35, 16, { collide: true });
    const grenadeMarker = new (T()).Mesh(new (T()).SphereGeometry(0.12, 8, 8),
      new (T()).MeshStandardMaterial({ color: 0x33461f, roughness: 0.6 }));
    grenadeMarker.position.set(9, 0.8, 16);
    W.scene.add(grenadeMarker);
    W.grenadeCrate = { pos: new (T()).Vector3(9, 0, 16), cost: 250 };
  }

  /* ============ build all ============ */
  function build(scene) {
    W.scene = scene;
    initMaterials();
    buildEnvironment();
    buildCabin();

    /* gates */
    makeGate('cf', 0, 5, 750, 'front', 'cabin', 'door', 0);
    makeGate('cb', 0, -5, 1000, 'cabin', 'back', 'door', 0);
    makeGate('w', -16, 14, 750, 'front', 'west', 'debris', Math.PI / 2);
    makeGate('e', 16, 14, 1000, 'front', 'east', 'debris', Math.PI / 2);
    makeGate('wb', -16, -14, 1250, 'west', 'back', 'debris', Math.PI / 2);
    makeGate('eb', 16, -14, 1250, 'east', 'back', 'debris', Math.PI / 2);

    /* fences: inner boundaries */
    fenceLine(-16, 5, -16, 26, [{ t0: (12.6 - 5) / 21, t1: (15.4 - 5) / 21 }]);   // front|west with gate w
    fenceLine(16, 5, 16, 26, [{ t0: (12.6 - 5) / 21, t1: (15.4 - 5) / 21 }]);     // front|east with gate e
    fenceLine(-16, -26, -16, 5, [{ t0: (-15.4 + 26) / 31, t1: (-12.6 + 26) / 31 }]); // west|back with gate wb
    fenceLine(16, -26, 16, 5, [{ t0: (-15.4 + 26) / 31, t1: (-12.6 + 26) / 31 }]);   // east|back with gate eb
    fenceLine(-16, 5, -7, 5, []);   // front|back seams beside cabin
    fenceLine(7, 5, 16, 5, []);

    /* perimeter fences with entry-barrier gaps (gap width 2.6) */
    function gapT(c, from, to) { const len = Math.abs(to - from); return { t0: (c - 1.3 - Math.min(from, to)) / len, t1: (c + 1.3 - Math.min(from, to)) / len }; }
    fenceLine(-16, 26, 16, 26, [gapT(-8, -16, 16), gapT(8, -16, 16)]);            // front outer
    fenceLine(-34, 26, -16, 26, [gapT(-25, -34, -16)]);                            // west outer (top)
    fenceLine(16, 26, 34, 26, [gapT(25, 16, 34)]);                                 // east outer (top)
    fenceLine(-34, -26, -34, 26, [gapT(10, -26, 26), gapT(-12, -26, 26)]);         // west outer (side)
    fenceLine(34, -26, 34, 26, [gapT(10, -26, 26), gapT(-12, -26, 26)]);           // east outer (side)
    fenceLine(-34, -26, -16, -26, [gapT(-26, -34, -16)]);                          // west outer (bottom)
    fenceLine(16, -26, 34, -26, [gapT(26, 16, 34)]);                               // east outer (bottom)
    fenceLine(-16, -26, 16, -26, [gapT(-6, -16, 16), gapT(6, -16, 16)]);           // back outer

    /* entry barriers at perimeter gaps */
    makeBarrier('f1', -8, 26, 0, -1, 'entry', 'front');
    makeBarrier('f2', 8, 26, 0, -1, 'entry', 'front');
    makeBarrier('w1', -34, 10, 1, 0, 'entry', 'west');
    makeBarrier('w2', -34, -12, 1, 0, 'entry', 'west');
    makeBarrier('w3', -25, 26, 0, -1, 'entry', 'west');
    makeBarrier('w4', -26, -26, 0, 1, 'entry', 'west');
    makeBarrier('e1', 34, 10, -1, 0, 'entry', 'east');
    makeBarrier('e2', 34, -12, -1, 0, 'entry', 'east');
    makeBarrier('e3', 25, 26, 0, -1, 'entry', 'east');
    makeBarrier('e4', 26, -26, 0, 1, 'entry', 'east');
    makeBarrier('b1', -6, -26, 0, 1, 'entry', 'back');
    makeBarrier('b2', 6, -26, 0, 1, 'entry', 'back');

    /* cabin window barriers */
    makeBarrier('cw1', -4.5, 5, 0, -1, 'window', 'front');
    makeBarrier('cw2', 4.5, 5, 0, -1, 'window', 'front');
    makeBarrier('cw3', -7, 0, 1, 0, 'window', 'back');
    makeBarrier('cw4', 7, 0, -1, 0, 'window', 'back');
    makeBarrier('cw5', 4.5, -5, 0, 1, 'window', 'back');

    /* perk machines */
    makePerkMachine('quickrevive', 6.5, 9.5, Math.PI * 0.9);
    makePerkMachine('juggernog', 5.3, -3.3, -Math.PI / 2);
    makePerkMachine('speedcola', 4.5, -8.5, 0.3);
    makePerkMachine('doubletap', -26, 0, Math.PI / 2);

    buildCampfire();
    buildShed();
    buildAltar();
    buildWallBuys();
    buildForest();

    /* mystery box */
    W.boxSpots = [
      { x: -4.8, z: -2.8, angleY: Math.PI / 4 },
      { x: -28, z: 16, angleY: -0.7 },
      { x: 26, z: 14, angleY: 2.4 },
      { x: 10, z: -16, angleY: 0.4 },
    ];
    buildBox();
    placeBox(0);
  }

  function setPower() {
    if (W.power) return;
    W.power = true;
    W.perkMachines.forEach(m => { m.faceMat.emissiveIntensity = 0.85; });
    W.altar.runeMat.opacity = 0.75;
    W.powerSwitch.light.intensity = 0.8;
    W.powerSwitch.used = true;
    G.sfx.powerOn();
    // lever up animation
    W.fx.push({ t: 0, dur: 0.5, update(dt) { W.powerSwitch.lever.rotation.x -= dt * 2.8; } });
  }

  /* ============ per-frame update ============ */
  let flickerT = 0;
  function update(dt, t) {
    // fx queue
    for (let i = W.fx.length - 1; i >= 0; i--) {
      const fx2 = W.fx[i];
      fx2.t += dt;
      if (fx2.update) fx2.update(dt, fx2);
      if (fx2.t >= fx2.dur) {
        if (fx2.onEnd) fx2.onEnd();
        if (fx2.mesh && fx2.mesh.parent && fx2.removeMesh !== false && !fx2.keepMesh) {
          if (fx2.mesh !== null && fx2.mesh.type === 'Mesh') W.scene.remove(fx2.mesh);
        }
        W.fx.splice(i, 1);
      }
    }
    // flames flicker
    flickerT += dt;
    W.flames.forEach((f, i) => {
      const n = Math.sin(t * 11 + i * 7) * 0.5 + Math.sin(t * 23 + i * 13) * 0.3 + Math.sin(t * 5 + i) * 0.2;
      f.light.intensity = f.base * (1 + n * 0.22);
      if (f.cones) {
        f.cones[0].scale.set(1 + n * 0.15, 1 + n * 0.25, 1 + n * 0.15);
        f.cones[1].scale.set(1 - n * 0.1, 1 + n * 0.2, 1 - n * 0.1);
      }
    });
    // mist drift + totem sway
    W.mists.forEach(m => {
      if (m.mesh) {
        m.mesh.position.x += m.vx * dt;
        m.mesh.position.z += m.vz * dt;
        m.mesh.position.y = m.baseY + Math.sin(t * 0.4 + m.phase) * 0.15;
        if (m.mesh.position.x > 34) m.mesh.position.x = -34;
        if (m.mesh.position.x < -34) m.mesh.position.x = 34;
        if (m.mesh.position.z > 26) m.mesh.position.z = -26;
        if (m.mesh.position.z < -26) m.mesh.position.z = 26;
      } else if (m.sway) {
        m.sway.rotation.z = Math.sin(t * 0.8 + m.phase) * 0.12;
        m.sway.rotation.x = Math.cos(t * 0.63 + m.phase) * 0.09;
      }
    });
    // box beam pulse
    if (W.box) {
      W.box.beam.material.opacity = 0.13 + Math.sin(t * 2.2) * 0.05;
      W.box.beam.rotation.y += dt * 0.4;
    }
  }

  return {
    get scene() { return W.scene; },
    get boxColliders() { return W.boxColliders; },
    get circleColliders() { return W.circleColliders; },
    get occluders() { return W.occluders; },
    get barriers() { return W.barriers; },
    get gates() { return W.gates; },
    get perkMachines() { return W.perkMachines; },
    get wallbuys() { return W.wallbuys; },
    get grenadeCrate() { return W.grenadeCrate; },
    get boxSpots() { return W.boxSpots; },
    get box() { return W.box; },
    get altar() { return W.altar; },
    get powerSwitch() { return W.powerSwitch; },
    get power() { return W.power; },
    get fx() { return W.fx; },
    get campfirePos() { return W.campfirePos; },
    build, update, resolveCircle, zoneOf, zonePath, unlockedZones,
    openGate, tearBoard, repairBoard, placeBox, setPower,
    addFx: (fx2) => W.fx.push(fx2),
  };
})();
