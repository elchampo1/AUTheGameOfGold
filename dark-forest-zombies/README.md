# Der Finsterwald — Dark Forest Zombies

A round-based zombies survival FPS in the spirit of classic WaW Nacht der Untoten / Der Riese,
set in a Blair-Witch-style dark forest with a lone cabin, a campfire, and red-eyed undead
shambling out of the treeline.

Built with Three.js only — every model, texture and sound is generated procedurally at
runtime (canvas textures, parametric meshes, WebAudio synth), so it runs fully offline.

## Run it

Open `index.html` in any modern browser (Chrome/Edge/Firefox). No build step, no server needed.
If your browser blocks local files, serve the folder instead:

```
cd dark-forest-zombies
python3 -m http.server 8000     # then visit http://localhost:8000
```

Click **Begin the Night** (grants pointer lock + audio).

## Controls

| Key | Action |
|---|---|
| WASD / Mouse | Move / look |
| LMB / RMB | Fire / aim down sights |
| Shift | Sprint |
| R | Reload |
| F | Buy / use / hold to rebuild barriers |
| V | Knife |
| G | Grenade |
| 1 / 2 / wheel | Switch weapon |
| Space | Jump |

## The classics, all present

- **Rounds** — WaW-style scaling: zombie count, health (+100/round then ×1.1), and speed tiers
  (walkers → runners → sprinters) climb every round. Red tally marks track rounds 1–5, numerals after.
- **Points** — +10 per hit, +60 kill, +100 headshot, +130 knife kill, +10 per board rebuilt.
- **Barriers** — boarded fence gaps and cabin windows. Zombies tear them down and climb through;
  hold F to rebuild for points.
- **Buyable doors & debris** — 6 gates open up the map: the cabin, west and east woods, and the
  back woods where the power and altar wait.
- **Wall buys** — chalk outlines: Kar98k (200), M1 Carbine (600), Trench Gun (1200),
  Thompson (1500), BAR (1800), grenades (250). Buy again for ammo.
- **Mystery Box** (950) — spins the full pool including MG42, PPSh-41 and the Ray Gun. Roll the
  witch totem and the box moves to another clearing — follow the blue beam.
- **The four perks** (power required): Quick Revive, Juggernog, Speed Cola, Double Tap.
- **Power switch** — in the shed behind the cabin. Lights the perk machines and wakes the altar.
- **Pack-a-Punch: the Ancient Altar** (5000) — offer your weapon to the standing stones and
  receive its *Hexed* form: 2.5× damage, bigger magazine, double reserve.
- **Quick Revive (solo)** — cheat death once per bottle, just like the old days.

## Map

```
            back woods · power shed · ancient altar (PaP)
   west woods  ────────  CABIN  ────────  east woods
            front yard · campfire · spawn
```

Everything is fenced, gated and collision-mapped: trees, rocks, logs, fences, walls and
machines all block movement and bullets; zombies path through open gates and windows only.

## Tech notes

- `js/world.js` — procedural map: instanced forest, cabin, fences, barriers, gates, machines, lighting, fog
- `js/zombies.js` — zombie factory + AI (tear/climb/hunt/attack), zone pathfinding, round director
- `js/weapons.js` — 9 weapons with procedural viewmodels, ADS, recoil, grenades, ray-gun projectiles, box + altar logic
- `js/sfx.js` — 100% synthesized audio: gunshots, moans, perk jingles, wind, the works
- `lib/three.min.js` — vendored Three.js r128 (offline-friendly)
