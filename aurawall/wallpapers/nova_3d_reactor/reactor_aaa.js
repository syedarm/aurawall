/**
 * NOVA WALLPAPER — AAA Procedural 3D Fusion Reactor Assembly
 * Independent modular 3D machine built with procedural PBR normal/roughness
 * textures, InstancedMesh micro-hardware, articulated hydraulic support arms,
 * multi-axis gyroscopic rings, and layered volumetric GLSL plasma shaders.
 */
window.NovaAAAReactor = (() => {
  "use strict";

  // -------------------------------------------------------------------------
  // 1. Procedural 512x512 Aerospace Armor PBR Texture Generator (Height -> Normal)
  // -------------------------------------------------------------------------
  function buildArmorTextureBundle(THREE) {
    const size = 512;
    const hCvs = document.createElement("canvas");
    hCvs.width = size; hCvs.height = size;
    const hCtx = hCvs.getContext("2d");

    const cCvs = document.createElement("canvas");
    cCvs.width = size; cCvs.height = size;
    const cCtx = cCvs.getContext("2d");

    const rCvs = document.createElement("canvas");
    rCvs.width = size; rCvs.height = size;
    const rCtx = rCvs.getContext("2d");

    const eCvs = document.createElement("canvas");
    eCvs.width = size; eCvs.height = size;
    const eCtx = eCvs.getContext("2d");

    // Base metallic brushed titanium grain
    hCtx.fillStyle = "#888888";
    hCtx.fillRect(0, 0, size, size);
    cCtx.fillStyle = "#1b2436";
    cCtx.fillRect(0, 0, size, size);
    rCtx.fillStyle = "#484848"; // ~0.28 roughness base
    rCtx.fillRect(0, 0, size, size);
    eCtx.fillStyle = "#000000";
    eCtx.fillRect(0, 0, size, size);

    // Fine directional brushed striations
    for (let y = 0; y < size; y += 2) {
      const shade = 124 + Math.floor(Math.sin(y * 0.73) * 14 + ((y * 17) % 11));
      hCtx.fillStyle = `rgb(${shade},${shade},${shade})`;
      hCtx.fillRect(0, y, size, 1);
      const cs = 26 + ((y * 7) % 9);
      cCtx.fillStyle = `rgb(${cs},${cs + 10},${cs + 24})`;
      cCtx.fillRect(0, y, size, 1);
    }

    // Precision aerospace panel borders & recessed seams
    const panels = [
      [12, 12, 232, 232], [268, 12, 232, 232],
      [12, 268, 232, 232], [268, 268, 232, 232],
      [76, 76, 360, 360],
    ];
    panels.forEach(([x, y, w, h], idx) => {
      // Deep milled outer seam groove
      hCtx.strokeStyle = "#222222";
      hCtx.lineWidth = 6;
      hCtx.strokeRect(x, y, w, h);
      // Chamfer highlight lip
      hCtx.strokeStyle = "#cccccc";
      hCtx.lineWidth = 2;
      hCtx.strokeRect(x + 5, y + 5, w - 10, h - 10);

      cCtx.strokeStyle = "#0b111e";
      cCtx.lineWidth = 6;
      cCtx.strokeRect(x, y, w, h);
      cCtx.strokeStyle = "#334155";
      cCtx.lineWidth = 1.5;
      cCtx.strokeRect(x + 5, y + 5, w - 10, h - 10);

      rCtx.strokeStyle = "#989898"; // rough milled seam
      rCtx.lineWidth = 6;
      rCtx.strokeRect(x, y, w, h);

      // Corner bolt wells
      const corners = [[x + 16, y + 16], [x + w - 16, y + 16], [x + 16, y + h - 16], [x + w - 16, y + h - 16]];
      corners.forEach(([bx, by]) => {
        hCtx.fillStyle = "#303030";
        hCtx.beginPath(); hCtx.arc(bx, by, 5, 0, Math.PI * 2); hCtx.fill();
        hCtx.fillStyle = "#e0e0e0";
        hCtx.beginPath(); hCtx.arc(bx, by, 2.5, 0, Math.PI * 2); hCtx.fill();
        cCtx.fillStyle = "#475569";
        cCtx.beginPath(); cCtx.arc(bx, by, 3, 0, Math.PI * 2); cCtx.fill();
      });

      // Louvered cooling vents inside panel 1 & 2
      if (idx === 1 || idx === 2) {
        for (let lv = 0; lv < 7; lv++) {
          const ly = y + 52 + lv * 18;
          hCtx.fillStyle = "#181818";
          hCtx.fillRect(x + 42, ly, w - 84, 7);
          hCtx.fillStyle = "#bcbcbc";
          hCtx.fillRect(x + 42, ly + 7, w - 84, 2);
          cCtx.fillStyle = "#080d17";
          cCtx.fillRect(x + 42, ly, w - 84, 8);
          rCtx.fillStyle = "#b0b0b0";
          rCtx.fillRect(x + 42, ly, w - 84, 8);
        }
      }
    });

    // Subtle recessed glowing micro-slits & technical markings
    eCtx.fillStyle = "#ffffff";
    eCtx.fillRect(190, 250, 132, 3);
    eCtx.fillRect(250, 190, 3, 132);
    cCtx.fillStyle = "rgba(148, 163, 184, 0.55)";
    cCtx.font = "bold 11px monospace";
    cCtx.fillText("SYS//MK-IV", 32, 42);
    cCtx.fillText("FLUX-COIL", 288, 42);

    // Sobel filter: convert heightmap canvas -> tangent-space RGB Normal Map
    const src = hCtx.getImageData(0, 0, size, size).data;
    const nCvs = document.createElement("canvas");
    nCvs.width = size; nCvs.height = size;
    const nCtx = nCvs.getContext("2d");
    const dstImg = nCtx.createImageData(size, size);
    const dst = dstImg.data;
    const strength = 2.6;

    function hAt(px, py) {
      const x = (px + size) % size;
      const y = (py + size) % size;
      return src[(y * size + x) * 4] / 255.0;
    }

    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const tl = hAt(x - 1, y - 1), t = hAt(x, y - 1), tr = hAt(x + 1, y - 1);
        const l  = hAt(x - 1, y),                        r  = hAt(x + 1, y);
        const bl = hAt(x - 1, y + 1), b = hAt(x, y + 1), br = hAt(x + 1, y + 1);
        const dX = (tr + 2 * r + br) - (tl + 2 * l + bl);
        const dY = (bl + 2 * b + br) - (tl + 2 * t + tr);
        let nx = -dX * strength;
        let ny = -dY * strength;
        let nz = 1.0;
        const inv = 1.0 / Math.sqrt(nx * nx + ny * ny + nz * nz);
        nx *= inv; ny *= inv; nz *= inv;
        const o = (y * size + x) * 4;
        dst[o]     = Math.round((nx * 0.5 + 0.5) * 255);
        dst[o + 1] = Math.round((ny * 0.5 + 0.5) * 255);
        dst[o + 2] = Math.round((nz * 0.5 + 0.5) * 255);
        dst[o + 3] = 255;
      }
    }
    nCtx.putImageData(dstImg, 0, 0);

    const wrap = (cv, rx = 1, ry = 1) => {
      const tx = new THREE.CanvasTexture(cv);
      tx.wrapS = THREE.RepeatWrapping;
      tx.wrapT = THREE.RepeatWrapping;
      tx.repeat.set(rx, ry);
      tx.needsUpdate = true;
      return tx;
    };

    return {
      map: wrap(cCvs),
      normalMap: wrap(nCvs),
      roughnessMap: wrap(rCvs),
      emissiveMap: wrap(eCvs),
    };
  }

  // -------------------------------------------------------------------------
  // 2. Crisp 1024x1024 Technical Dial & Chamber Deck Texture
  // -------------------------------------------------------------------------
  function buildPrecisionDialTex(THREE) {
    const size = 1024;
    const cv = document.createElement("canvas");
    cv.width = size; cv.height = size;
    const ctx = cv.getContext("2d");
    const cx = size / 2, cy = size / 2;

    // Fine 1-degree azimuth ticks
    ctx.strokeStyle = "rgba(255,255,255,0.68)";
    for (let i = 0; i < 144; i++) {
      const a = (i / 144) * Math.PI * 2;
      const major = i % 12 === 0;
      const mid = i % 4 === 0;
      const r0 = major ? 392 : (mid ? 412 : 426);
      ctx.lineWidth = major ? 3.5 : 1.6;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0);
      ctx.lineTo(cx + Math.cos(a) * 448, cy + Math.sin(a) * 448);
      ctx.stroke();
    }

    // Concentric machined hairlines & segmented calibration arcs
    [290, 340, 382, 464, 492].forEach((r, idx) => {
      ctx.lineWidth = idx === 3 ? 2.5 : 1.5;
      ctx.strokeStyle = idx % 2 === 0 ? "rgba(255,255,255,0.55)" : "rgba(255,255,255,0.28)";
      ctx.beginPath();
      ctx.setLineDash(idx === 1 ? [24, 14] : (idx === 4 ? [8, 12] : []));
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
    });
    ctx.setLineDash([]);
    ctx.lineWidth = 10;
    ctx.strokeStyle = "rgba(255,255,255,0.42)";
    for (let s = 0; s < 8; s++) {
      const a0 = (s / 8) * Math.PI * 2 + 0.09;
      ctx.beginPath();
      ctx.arc(cx, cy, 315, a0, a0 + 0.56);
      ctx.stroke();
    }

    const tex = new THREE.CanvasTexture(cv);
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  }

  // -------------------------------------------------------------------------
  // 3. Build Complete Modular AAA Fusion Reactor Assembly
  // -------------------------------------------------------------------------
  function build(THREE, ctx) {
    const {
      parentGroup,
      c1,
      c2,
      texSoftGlow,
      shaderUniforms,
    } = ctx;

    const armorTex = buildArmorTextureBundle(THREE);
    const dialTex = buildPrecisionDialTex(THREE);

    // Physical Material Hierarchy
    const titaniumHousingMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: armorTex.map,
      normalMap: armorTex.normalMap,
      normalScale: new THREE.Vector2(1.15, 1.15),
      roughnessMap: armorTex.roughnessMap,
      emissive: c1,
      emissiveMap: armorTex.emissiveMap,
      emissiveIntensity: 0.45,
      metalness: 0.88,
      roughness: 0.72,
    });

    const gunmetalRingMat = new THREE.MeshStandardMaterial({
      color: 0x2a364d,
      normalMap: armorTex.normalMap,
      normalScale: new THREE.Vector2(0.75, 0.75),
      metalness: 0.92,
      roughness: 0.26,
    });

    const polishedAlloyMat = new THREE.MeshStandardMaterial({
      color: 0xdbeafe,
      metalness: 0.96,
      roughness: 0.14,
    });

    const brassTrimMat = new THREE.MeshStandardMaterial({
      color: 0xd97706,
      metalness: 0.90,
      roughness: 0.22,
    });

    const conduitMatIn = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `
        uniform float uTime;
        uniform float uCpu;
        uniform float uIntensity;
        uniform vec3 uColorA;
        varying vec2 vUv;
        void main() {
          float wave = pow(0.5 + 0.5 * sin(vUv.x * 40.0 - uTime * (4.5 + uCpu * 9.0)), 7.0);
          float base = 0.22 + wave * 0.78;
          vec3 col = mix(uColorA * 0.45, vec3(0.92, 0.98, 1.0), wave * 0.75) * base * uIntensity;
          gl_FragColor = vec4(col, clamp(0.32 + wave * 0.65, 0.0, 0.95));
        }
      `,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });

    const conduitMatOut = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `
        uniform float uTime;
        uniform float uCpu;
        uniform float uIntensity;
        uniform vec3 uColorB;
        varying vec2 vUv;
        void main() {
          float wave = pow(0.5 + 0.5 * sin(vUv.x * 32.0 + uTime * (3.5 + uCpu * 6.5)), 6.0);
          vec3 col = uColorB * (0.4 + wave * 1.15) * uIntensity;
          gl_FragColor = vec4(col, clamp(0.25 + wave * 0.65, 0.0, 0.90));
        }
      `,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });

    // Root Reactor Rig elevated cleanly to clear bottom telemetry deck
    const rig = new THREE.Group();
    rig.position.set(0, 0.48, 0);
    rig.rotation.set(0.14, -0.18, 0);
    parentGroup.add(rig);

    // Core Internal Physical PointLight: lights the underside/inner bevels of all arms & rings!
    const corePointLight = new THREE.PointLight(c1.getHex(), 4.2, 16, 2);
    corePointLight.position.set(0, 0, 0);
    rig.add(corePointLight);

    // -----------------------------------------------------------------------
    // A. Volumetric 3-Layer Plasma Core + Controlled Electric Arcs
    // -----------------------------------------------------------------------
    const coreGroup = new THREE.Group();
    rig.add(coreGroup);

    // Layer 1: Inner White-Hot Turbulent Fusion Singularity
    const innerCoreMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          vObjPos = position;
          vNormal = normalize(normalMatrix * normal);
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vViewPos = -mv.xyz;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uHeat; uniform float uIntensity;
        uniform vec3 uColorA; uniform vec3 uColorB;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;

        float turb3(vec3 p) {
          float acc = 0.0; float amp = 0.5;
          for (int i = 0; i < 4; i++) {
            acc += amp * abs(sin(p.x + cos(p.y * 1.4 - uTime * 0.9)) * sin(p.z - sin(p.x * 1.2 + uTime * 0.7)));
            p = p * 2.1 + vec3(1.3, -1.9, 2.4);
            amp *= 0.5;
          }
          return clamp(acc, 0.0, 1.2);
        }

        void main() {
          vec3 p = vObjPos * 3.4 + vec3(0.0, -uTime * (0.55 + uCpu * 1.3), uTime * 0.25);
          float f = turb3(p);
          float hotSpots = pow(clamp(f, 0.0, 1.0), 1.8);
          float fresnel = pow(1.0 - max(0.0, dot(normalize(vNormal), normalize(vViewPos))), 2.2);
          vec3 deepCol = mix(vec3(0.02, 0.10, 0.24), uColorB, 0.35);
          vec3 midCol = mix(deepCol, uColorA, smoothstep(0.18, 0.68, hotSpots));
          vec3 whiteHot = mix(midCol, vec3(0.94, 0.99, 1.0), smoothstep(0.62, 1.05, hotSpots + fresnel * 0.35));
          vec3 heated = mix(whiteHot, vec3(1.0, 0.42, 0.12), clamp(uHeat * 0.55, 0.0, 0.65));
          gl_FragColor = vec4(heated * (0.85 + uCpu * 0.85) * uIntensity, 1.0);
        }
      `,
    });
    const innerCore = new THREE.Mesh(new THREE.SphereGeometry(0.58, 48, 48), innerCoreMat);

    // Layer 2: Translucent Convective Swirling Magnetic Filament Shell
    const midShellMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        uniform float uTime; uniform float uCpu;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          float disp = sin(position.x * 5.0 + uTime * 2.2) * cos(position.y * 5.0 - uTime * 1.8) * (0.015 + uCpu * 0.035);
          vec3 pos = position + normal * disp;
          vObjPos = pos;
          vNormal = normalize(normalMatrix * normal);
          vec4 mv = modelViewMatrix * vec4(pos, 1.0);
          vViewPos = -mv.xyz;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uIntensity;
        uniform vec3 uColorA; uniform vec3 uColorB;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          float angle = atan(vObjPos.z, vObjPos.x);
          float ribbon = sin(vObjPos.y * 9.0 + angle * 3.0 - uTime * (2.6 + uCpu * 3.5));
          float ribbon2 = cos(vObjPos.y * 7.0 - angle * 4.0 + uTime * 2.1);
          float filament = smoothstep(0.35, 0.92, 0.5 + 0.5 * (ribbon * ribbon2));
          float fres = pow(1.0 - max(0.0, dot(normalize(vNormal), normalize(vViewPos))), 2.0);
          vec3 col = mix(uColorB, uColorA, filament) + vec3(0.75, 0.95, 1.0) * filament * 0.4;
          float alpha = clamp(filament * 0.58 + fres * 0.42, 0.0, 0.85);
          gl_FragColor = vec4(col * (0.9 + uCpu * 0.7) * uIntensity, alpha);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const midShell = new THREE.Mesh(new THREE.SphereGeometry(0.80, 48, 48), midShellMat);

    // Layer 3: Controlled Crisp Fresnel Containment Boundary + Tight Aura
    const pinchShellMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        varying vec3 vN; varying vec3 vV;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vN = normalize(normalMatrix * normal);
          vV = normalize(-mv.xyz);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uColorA; uniform float uCpu; uniform float uIntensity;
        varying vec3 vN; varying vec3 vV;
        void main() {
          float rim = pow(1.0 - max(0.0, dot(normalize(vN), normalize(vV))), 3.4);
          gl_FragColor = vec4(uColorA * (1.25 + uCpu * 0.65) * uIntensity, rim * 0.78);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const pinchShell = new THREE.Mesh(new THREE.SphereGeometry(0.96, 40, 40), pinchShellMat);

    const coreAura = new THREE.Sprite(new THREE.SpriteMaterial({
      map: texSoftGlow, color: c1, transparent: true, opacity: 0.42,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }));
    coreAura.scale.set(3.4, 3.4, 1);
    coreGroup.add(innerCore, midShell, pinchShell, coreAura);

    // Controlled intermittent electric arcs snapping around the 0.96 core surface
    const arcs = [];
    for (let a = 0; a < 4; a++) {
      const pts = [];
      for (let p = 0; p <= 16; p++) pts.push(new THREE.Vector3());
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({
        color: a % 2 === 0 ? 0xe0f2fe : c1, transparent: true, opacity: 0.0,
        blending: THREE.AdditiveBlending,
      });
      const ln = new THREE.Line(geo, mat);
      ln.userData = { seed: a * 1.7 + 0.5, life: 0 };
      coreGroup.add(ln);
      arcs.push(ln);
    }

    // -----------------------------------------------------------------------
    // B. 5 Independently Animated Machined Mechanical & Gyroscopic Rings
    // -----------------------------------------------------------------------
    const rings = [];

    // Ring 0: Inner Compression Fin Collar (r = 1.18)
    const r0 = new THREE.Group();
    const r0Body = new THREE.Mesh(new THREE.TorusGeometry(1.18, 0.055, 16, 84), gunmetalRingMat);
    r0.add(r0Body);
    const finGeo = new THREE.BoxGeometry(0.06, 0.22, 0.14);
    for (let f = 0; f < 18; f++) {
      const fa = (f / 18) * Math.PI * 2;
      const fin = new THREE.Mesh(finGeo, f % 3 === 0 ? polishedAlloyMat : titaniumHousingMat);
      fin.position.set(Math.cos(fa) * 1.14, Math.sin(fa) * 1.14, 0);
      fin.rotation.set(0.35, 0, fa + Math.PI / 2);
      r0.add(fin);
    }
    r0.rotation.set(Math.PI / 2, 0, 0);
    rig.add(r0);
    rings.push(r0);

    // Helper: Machined Split-Flange Ring with Focusing Shoes & Embedded Conduit Track
    function buildMachinedGyroRing(radius, tubeR, shoeCount, mainMat, accentColorMat) {
      const g = new THREE.Group();
      const body = new THREE.Mesh(new THREE.TorusGeometry(radius, tubeR, 20, 96), mainMat);
      body.castShadow = true; body.receiveShadow = true;
      const track = new THREE.Mesh(new THREE.TorusGeometry(radius - tubeR * 0.9, tubeR * 0.28, 10, 96), conduitMatIn);
      const trimEdge = new THREE.Mesh(new THREE.TorusGeometry(radius + tubeR * 0.95, tubeR * 0.18, 10, 96), polishedAlloyMat);
      g.add(body, track, trimEdge);

      const bracketGeo = new THREE.BoxGeometry(tubeR * 3.1, tubeR * 2.7, tubeR * 3.4);
      const nozzleGeo = new THREE.CylinderGeometry(tubeR * 0.45, tubeR * 0.72, tubeR * 2.2, 12);
      const glowTipGeo = new THREE.SphereGeometry(tubeR * 0.38, 10, 10);
      for (let s = 0; s < shoeCount; s++) {
        const a = (s / shoeCount) * Math.PI * 2;
        const unit = new THREE.Group();
        unit.position.set(Math.cos(a) * radius, Math.sin(a) * radius, 0);
        unit.rotation.z = a;
        const brk = new THREE.Mesh(bracketGeo, titaniumHousingMat);
        brk.castShadow = true;
        const nzl = new THREE.Mesh(nozzleGeo, polishedAlloyMat);
        nzl.rotation.z = Math.PI / 2;
        nzl.position.x = -tubeR * 1.4;
        const tip = new THREE.Mesh(glowTipGeo, accentColorMat);
        tip.position.x = -tubeR * 2.55;
        unit.add(brk, nzl, tip);
        g.add(unit);
      }
      return g;
    }

    const r1MatGlow = new THREE.MeshBasicMaterial({ color: c1 });
    const r2MatGlow = new THREE.MeshBasicMaterial({ color: c2 });

    // Ring 1: Tilted +32° Primary Gyroscopic Focusing Assembly (r = 1.54)
    const r1 = buildMachinedGyroRing(1.54, 0.068, 8, gunmetalRingMat, r1MatGlow);
    r1.rotation.set(0.56, 0.28, 0.12);
    rig.add(r1); rings.push(r1);

    // Ring 2: Counter-Tilted -38° Polished Alloy Actuator Ring (r = 1.92)
    const r2 = buildMachinedGyroRing(1.92, 0.075, 6, polishedAlloyMat, r2MatGlow);
    r2.rotation.set(-0.66, -0.45, 0.30);
    rig.add(r2); rings.push(r2);

    // Ring 3: Equatorial Horizontal Stator Carousel (r = 2.28)
    const r3 = buildMachinedGyroRing(2.28, 0.082, 8, gunmetalRingMat, r1MatGlow);
    r3.rotation.set(Math.PI / 2 - 0.15, 0.18, 0);
    rig.add(r3); rings.push(r3);

    // Ring 4: Outer Calibrated Titanium Turntable (r = 2.62)
    const r4 = new THREE.Group();
    const r4Tube = new THREE.Mesh(new THREE.TorusGeometry(2.62, 0.075, 18, 108), titaniumHousingMat);
    const r4Dial = new THREE.Mesh(
      new THREE.RingGeometry(2.05, 2.56, 96),
      new THREE.MeshBasicMaterial({ map: dialTex, color: c1, transparent: true, opacity: 0.35, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    r4.add(r4Tube, r4Dial);
    r4.rotation.set(0.24, 0.08, 0);
    rig.add(r4); rings.push(r4);

    // -----------------------------------------------------------------------
    // C & D. Heavy Outer Titanium Containment Housing + 8 Articulated Support Arms + Pistons
    // -----------------------------------------------------------------------
    const outerHousing = new THREE.Group();
    rig.add(outerHousing);

    // Sculpted extruded armor bulkhead curve (radial wedge with beveled edge)
    const sectorShape = new THREE.Shape();
    const rIn = 2.76, rOut = 3.24, span = 0.25;
    sectorShape.absarc(0, 0, rIn, -span, span, false);
    sectorShape.absarc(0, 0, rOut, span, -span, true);
    sectorShape.closePath();
    const bulkheadGeo = new THREE.ExtrudeGeometry(sectorShape, {
      depth: 0.56, bevelEnabled: true, bevelThickness: 0.045, bevelSize: 0.04, bevelSegments: 2, curveSegments: 24,
    });
    bulkheadGeo.translate(0, 0, -0.28);

    // Fore & aft heavy structural flange frames
    const spineFrameF = new THREE.Mesh(new THREE.TorusGeometry(3.04, 0.10, 16, 80), gunmetalRingMat);
    spineFrameF.position.z = 0.36;
    const spineFrameB = new THREE.Mesh(new THREE.TorusGeometry(3.04, 0.10, 16, 80), gunmetalRingMat);
    spineFrameB.position.z = -0.36;
    outerHousing.add(spineFrameF, spineFrameB);

    const supportArms = [];
    const pistons = [];
    const conduitsIn = [];
    const conduitsOut = [];

    const armBoomGeo = new THREE.BoxGeometry(0.95, 0.22, 0.26);
    const pistonBarrelGeo = new THREE.CylinderGeometry(0.068, 0.068, 0.62, 12);
    const pistonRodGeo = new THREE.CylinderGeometry(0.036, 0.036, 0.58, 12);
    const knuckleGeo = new THREE.CylinderGeometry(0.11, 0.11, 0.32, 16);

    // Arrays for InstancedMesh micro-hardware placement
    const boltMatrices = [];
    const louverMatrices = [];
    const indicatorMatrices = [];
    const dummyObj = new THREE.Object3D();

    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2 + Math.PI / 8;

      // 1. Massive Titanium Bulkhead Sector around perimeter
      const sector = new THREE.Mesh(bulkheadGeo, titaniumHousingMat);
      sector.rotation.z = a;
      sector.castShadow = true; sector.receiveShadow = true;
      outerHousing.add(sector);

      // Register Instanced Hex Flange Bolts (6 bolts per sector = 48 bolts, 1 draw call!)
      for (let b = -1; b <= 1; b += 2) {
        for (let zSide = -1; zSide <= 1; zSide += 2) {
          const ba = a + b * 0.18;
          dummyObj.position.set(Math.cos(ba) * 3.02, Math.sin(ba) * 3.02, zSide * 0.34);
          dummyObj.rotation.set(Math.PI / 2, 0, ba);
          dummyObj.scale.set(1, 1, 1);
          dummyObj.updateMatrix();
          boltMatrices.push(dummyObj.matrix.clone());
        }
      }
      // Register Indicator LED & Louver Vents on sector face
      dummyObj.position.set(Math.cos(a) * 3.24, Math.sin(a) * 3.24, 0.20);
      dummyObj.rotation.set(0, 0, a);
      dummyObj.scale.set(1, 1, 1);
      dummyObj.updateMatrix();
      indicatorMatrices.push(dummyObj.matrix.clone());

      for (let lv = -1; lv <= 1; lv++) {
        const la = a + lv * 0.08;
        dummyObj.position.set(Math.cos(la) * 3.22, Math.sin(la) * 3.22, -0.05);
        dummyObj.rotation.set(0.25, 0, la);
        dummyObj.updateMatrix();
        louverMatrices.push(dummyObj.matrix.clone());
      }

      // 2. Articulated Support Arm + Hydraulic Piston pointing inward into reactor chamber
      const armGrp = new THREE.Group();
      armGrp.rotation.z = a;
      const boom = new THREE.Mesh(armBoomGeo, titaniumHousingMat);
      boom.position.set(2.42, 0, (i % 2 === 0 ? 0.14 : -0.14));
      boom.rotation.y = (i % 2 === 0 ? -0.22 : 0.22);
      boom.castShadow = true;

      const knuckle = new THREE.Mesh(knuckleGeo, brassTrimMat);
      knuckle.rotation.x = Math.PI / 2;
      knuckle.position.set(2.78, 0, (i % 2 === 0 ? 0.18 : -0.18));

      // Telescoping Hydraulic Cylinder + Chrome Piston Rod
      const barrel = new THREE.Mesh(pistonBarrelGeo, gunmetalRingMat);
      barrel.rotation.z = Math.PI / 2;
      barrel.position.set(2.50, 0.16, 0);

      const pistonRod = new THREE.Mesh(pistonRodGeo, polishedAlloyMat);
      pistonRod.rotation.z = Math.PI / 2;
      pistonRod.position.set(2.14, 0.16, 0);
      pistonRod.userData = { baseX: 2.14, phase: i * 0.78 };
      pistons.push(pistonRod);

      // Inner focusing magnetic shoe tip
      const head = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.28, 0.26), polishedAlloyMat);
      head.position.set(1.94, 0, 0);
      armGrp.add(boom, knuckle, barrel, pistonRod, head);
      outerHousing.add(armGrp);
      supportArms.push(armGrp);

      // 3. Directional Energy Conduit Pipe (from Outer Rim inward toward Core Collar)
      const zOff = (i % 2 === 0 ? 0.28 : -0.28);
      const crv = new THREE.CatmullRomCurve3([
        new THREE.Vector3(Math.cos(a) * 2.98, Math.sin(a) * 2.98, zOff),
        new THREE.Vector3(Math.cos(a) * 2.45, Math.sin(a) * 2.45, zOff * 0.65),
        new THREE.Vector3(Math.cos(a + 0.12) * 1.90, Math.sin(a + 0.12) * 1.90, zOff * 0.25),
        new THREE.Vector3(Math.cos(a + 0.16) * 1.32, Math.sin(a + 0.16) * 1.32, 0),
      ]);
      const pipeMesh = new THREE.Mesh(
        new THREE.TubeGeometry(crv, 32, 0.032, 8, false),
        i % 2 === 0 ? conduitMatIn : conduitMatOut
      );
      outerHousing.add(pipeMesh);
      if (i % 2 === 0) conduitsIn.push(pipeMesh); else conduitsOut.push(pipeMesh);
    }

    // Build InstancedMesh Micro-Hardware (3 GPU draw calls total!)
    const boltMesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.035, 0.035, 0.08, 6), polishedAlloyMat, boltMatrices.length);
    boltMatrices.forEach((m, idx) => boltMesh.setMatrixAt(idx, m));
    boltMesh.instanceMatrix.needsUpdate = true;

    const louverMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.06, 0.16, 0.34), gunmetalRingMat, louverMatrices.length);
    louverMatrices.forEach((m, idx) => louverMesh.setMatrixAt(idx, m));
    louverMesh.instanceMatrix.needsUpdate = true;

    const indicatorMat = new THREE.MeshBasicMaterial({ color: c1 });
    const indicatorMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.04, 0.12, 0.06), indicatorMat, indicatorMatrices.length);
    indicatorMatrices.forEach((m, idx) => indicatorMesh.setMatrixAt(idx, m));
    indicatorMesh.instanceMatrix.needsUpdate = true;
    outerHousing.add(boltMesh, louverMesh, indicatorMesh);

    // -----------------------------------------------------------------------
    // E. Grounded Reactor Cradle Manifold & Integrated RAM Reservoir Column
    // -----------------------------------------------------------------------
    const baseDeck = new THREE.Group();
    baseDeck.position.set(0, -2.62, 0);

    const plinthOuter = new THREE.Mesh(new THREE.CylinderGeometry(2.75, 3.25, 0.24, 48), titaniumHousingMat);
    plinthOuter.receiveShadow = true;
    const plinthStep = new THREE.Mesh(new THREE.CylinderGeometry(1.95, 2.25, 0.22, 48), gunmetalRingMat);
    plinthStep.position.y = 0.22;
    const plinthRingGlow = new THREE.Mesh(new THREE.TorusGeometry(1.97, 0.026, 10, 80), r1MatGlow);
    plinthRingGlow.rotation.x = Math.PI / 2;
    plinthRingGlow.position.y = 0.33;

    const floorDial = new THREE.Mesh(
      new THREE.CircleGeometry(3.45, 64),
      new THREE.MeshBasicMaterial({ map: dialTex, color: c1, transparent: true, opacity: 0.44, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    floorDial.rotation.x = -Math.PI / 2;
    floorDial.position.y = 0.05;

    // 2 Heavy Structural Saddle Struts anchoring Reactor Housing to the Pedestal
    [-1, 1].forEach((side) => {
      const strut = new THREE.Mesh(new THREE.BoxGeometry(0.24, 1.25, 0.30), titaniumHousingMat);
      strut.position.set(side * 2.08, 0.65, 0);
      strut.rotation.z = side * 0.46;
      strut.castShadow = true;
      baseDeck.add(strut);
    });

    // Integrated Segmented RAM Reservoir Arc along Front Base Bezel (10 backlit segments)
    const ramSegments = [];
    const segGeo = new THREE.BoxGeometry(0.22, 0.075, 0.12);
    for (let s = 0; s < 10; s++) {
      const frac = (s - 4.5) / 4.5;
      const sa = Math.PI / 2 + frac * 0.65;
      const sm = new THREE.Mesh(segGeo, new THREE.MeshBasicMaterial({ color: c2, transparent: true, opacity: 0.85 }));
      sm.position.set(Math.cos(sa) * 2.16, 0.24, Math.sin(sa) * 2.16);
      sm.rotation.y = -sa + Math.PI / 2;
      baseDeck.add(sm);
      ramSegments.push(sm);
    }

    baseDeck.add(plinthOuter, plinthStep, plinthRingGlow, floorDial);
    parentGroup.add(baseDeck);

    // -----------------------------------------------------------------------
    // F. Ordered Toroidal Orbital Particle Streams (Zero chaotic spam)
    // -----------------------------------------------------------------------
    const ORB_COUNT = 260;
    const orbPos = new Float32Array(ORB_COUNT * 3);
    const orbMeta = [];
    for (let i = 0; i < ORB_COUNT; i++) {
      const lane = i % 2;
      orbMeta.push({
        angle: Math.random() * Math.PI * 2,
        speed: (lane === 0 ? 0.55 : -0.45) * (0.7 + Math.random() * 0.6),
        radius: lane === 0 ? (1.35 + Math.random() * 0.22) : (2.05 + Math.random() * 0.24),
        tilt: lane === 0 ? 0.52 : -0.62,
      });
    }
    const orbGeo = new THREE.BufferGeometry();
    orbGeo.setAttribute("position", new THREE.BufferAttribute(orbPos, 3));
    const orbMat = new THREE.PointsMaterial({
      color: c1, map: texSoftGlow, size: 0.14, transparent: true, opacity: 0.78,
      blending: THREE.AdditiveBlending, depthWrite: false,
    });
    const orbitalPoints = new THREE.Points(orbGeo, orbMat);
    rig.add(orbitalPoints);

    // -----------------------------------------------------------------------
    // Update & Telemetry Hook
    // -----------------------------------------------------------------------
    function setColors(col1, col2) {
      titaniumHousingMat.emissive.copy(col1);
      r1MatGlow.color.copy(col1);
      r2MatGlow.color.copy(col2);
      indicatorMat.color.copy(col1);
      coreAura.material.color.copy(col1);
      r4Dial.material.color.copy(col1);
      floorDial.material.color.copy(col1);
      orbMat.color.copy(col1);
      corePointLight.color.copy(col1);
      ramSegments.forEach((seg) => seg.material.color.copy(col2));
    }

    function update(dt, simTime, state) {
      const { cpuN, ramN, gpuDriver, heatN, netSpeed, intensity } = state;

      // Thermal temperature shift cleanly moves indicator glow cyan -> amber -> crimson
      if (heatN > 0.65) {
        const hotCol = new THREE.Color(0xf59e0b).lerp(new THREE.Color(0xf43f5e), (heatN - 0.65) / 0.35);
        indicatorMat.color.copy(hotCol);
        corePointLight.color.copy(c1).lerp(hotCol, 0.45);
      } else {
        indicatorMat.color.copy(c1);
        corePointLight.color.copy(c1);
      }
      corePointLight.intensity = (3.4 + cpuN * 2.8 + gpuDriver * 1.4) * intensity;

      // Core plasma breathing + turbulence scaling
      const corePulse = 1.0 + Math.sin(simTime * 2.4) * 0.025 + cpuN * 0.10;
      coreGroup.scale.setScalar(corePulse);
      innerCore.rotation.y += dt * (0.28 + cpuN * 0.65);
      midShell.rotation.y -= dt * (0.35 + gpuDriver * 0.85);
      midShell.rotation.z += dt * 0.18;
      coreAura.scale.setScalar((3.2 + cpuN * 1.2 + gpuDriver * 0.8) * intensity);

      // 5 Independently Animated Rings across Distinct Axes & Directions
      r0.rotation.z += dt * (1.2 + gpuDriver * 3.8 + cpuN * 1.8);
      r1.rotation.z -= dt * (0.42 + cpuN * 0.95);
      r1.rotation.x = 0.56 + Math.sin(simTime * 0.55) * 0.12;
      r2.rotation.z += dt * (0.36 + gpuDriver * 0.85);
      r2.rotation.y = -0.45 + Math.cos(simTime * 0.48) * 0.14;
      r3.rotation.z -= dt * (0.28 + ramN * 0.45);
      r4.rotation.z += dt * 0.12;
      floorDial.rotation.z -= dt * 0.10;

      // Articulated Hydraulic Pistons Pumping Smoothly with CPU Load
      const strokeAmp = 0.045 + cpuN * 0.095;
      const strokeRate = 2.0 + cpuN * 5.0;
      for (let i = 0; i < pistons.length; i++) {
        const pr = pistons[i];
        pr.position.x = pr.userData.baseX + Math.sin(simTime * strokeRate + pr.userData.phase) * strokeAmp;
      }

      // Segmented Base RAM Reservoir Indicator (10 backlit segments)
      const litCount = Math.max(1, Math.round(ramN * ramSegments.length));
      ramSegments.forEach((seg, idx) => {
        seg.material.opacity = idx < litCount ? 0.92 : 0.16;
      });

      // Controlled intermittent electric arcs (bursty snap + fast decay)
      arcs.forEach((ln) => {
        ln.userData.life -= dt * 3.8;
        if (ln.userData.life <= 0 && Math.random() < (0.025 + cpuN * 0.14 + gpuDriver * 0.08)) {
          ln.userData.life = 1.0;
          const pos = ln.geometry.attributes.position.array;
          const baseA = Math.random() * Math.PI * 2;
          const pitch = (Math.random() - 0.5) * 1.4;
          for (let p = 0; p <= 16; p++) {
            const frac = p / 16;
            const r = 0.88 + Math.sin(frac * Math.PI) * 0.42 + (Math.random() - 0.5) * 0.14;
            const a = baseA + frac * 1.05;
            pos[p * 3]     = Math.cos(a) * Math.cos(pitch) * r;
            pos[p * 3 + 1] = Math.sin(pitch + frac * 0.4) * r + (Math.random() - 0.5) * 0.1;
            pos[p * 3 + 2] = Math.sin(a) * Math.cos(pitch) * r;
          }
          ln.geometry.attributes.position.needsUpdate = true;
        }
        ln.material.opacity = Math.max(0, ln.userData.life * 0.9);
      });

      // Ordered toroidal orbital particles (no chaotic scatter)
      const oArr = orbGeo.attributes.position.array;
      const spdMul = 0.8 + netSpeed * 0.35 + gpuDriver * 0.9;
      for (let i = 0; i < ORB_COUNT; i++) {
        const m = orbMeta[i];
        m.angle += dt * m.speed * spdMul;
        const x = Math.cos(m.angle) * m.radius;
        const y0 = Math.sin(m.angle) * m.radius;
        oArr[i * 3]     = x;
        oArr[i * 3 + 1] = y0 * Math.sin(m.tilt);
        oArr[i * 3 + 2] = y0 * Math.cos(m.tilt);
      }
      orbGeo.attributes.position.needsUpdate = true;
    }

    return { setColors, update, rig };
  }

  return { build };
})();
