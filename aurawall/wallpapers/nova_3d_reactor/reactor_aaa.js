/**
 * NOVA WALLPAPER — LIVING REACTOR v4.0 (Industrial Fusion Engine)
 * Modular 3D scene graph:
 *   MaterialLibrary -> ReactorGeometry -> IndustrialChassis -> GyroscopicAssembly
 *   -> MechanicalSystems -> MagneticContainment -> PlasmaChamber -> FusionCore
 *   -> EnergyTransmission -> LightingEngine -> CameraController -> AnimationController
 *   -> TelemetryVisualController -> QualityManager -> ReactorScene
 */
window.NovaAAAReactor = (() => {
  "use strict";

  // -------------------------------------------------------------------------
  // 1. ReactorGeometry & Procedural PBR Surface Maps (Height -> Sobel Normal)
  // -------------------------------------------------------------------------
  const ReactorGeometry = {
    createArmorTextures(THREE) {
      const S = 512;
      const hCv = document.createElement("canvas"); hCv.width = S; hCv.height = S;
      const cCv = document.createElement("canvas"); cCv.width = S; cCv.height = S;
      const rCv = document.createElement("canvas"); rCv.width = S; rCv.height = S;
      const eCv = document.createElement("canvas"); eCv.width = S; eCv.height = S;
      const h = hCv.getContext("2d"), c = cCv.getContext("2d"), r = rCv.getContext("2d"), e = eCv.getContext("2d");

      h.fillStyle = "#8c8c8c"; h.fillRect(0, 0, S, S);
      c.fillStyle = "#182030"; c.fillRect(0, 0, S, S);
      r.fillStyle = "#4c4c4c"; r.fillRect(0, 0, S, S);
      e.fillStyle = "#000000"; e.fillRect(0, 0, S, S);

      // Brushed directional alloy micro-grain
      for (let y = 0; y < S; y += 2) {
        const v = 132 + Math.floor(Math.sin(y * 0.85) * 10 + ((y * 13) % 9));
        h.fillStyle = `rgb(${v},${v},${v})`; h.fillRect(0, y, S, 1);
        const cv = 23 + ((y * 5) % 8);
        c.fillStyle = `rgb(${cv},${cv + 8},${cv + 19})`; c.fillRect(0, y, S, 1);
      }

      // Precision bulkhead plates, chamfers & deep recessed channels
      const plates = [
        [10, 10, 238, 238], [264, 10, 238, 238],
        [10, 264, 238, 238], [264, 264, 238, 238],
        [88, 88, 336, 336],
      ];
      plates.forEach(([x, y, w, hh], idx) => {
        h.strokeStyle = "#1e1e1e"; h.lineWidth = 7; h.strokeRect(x, y, w, hh);
        h.strokeStyle = "#d4d4d4"; h.lineWidth = 2; h.strokeRect(x + 5, y + 5, w - 10, hh - 10);
        c.strokeStyle = "#090e17"; c.lineWidth = 7; c.strokeRect(x, y, w, hh);
        c.strokeStyle = "#334155"; c.lineWidth = 1.5; c.strokeRect(x + 5, y + 5, w - 10, hh - 10);
        r.strokeStyle = "#a4a4a4"; r.lineWidth = 7; r.strokeRect(x, y, w, hh);

        // Corner countersunk socket bolts
        [[x + 16, y + 16], [x + w - 16, y + 16], [x + 16, y + hh - 16], [x + w - 16, y + hh - 16]].forEach(([bx, by]) => {
          h.fillStyle = "#262626"; h.beginPath(); h.arc(bx, by, 5.5, 0, Math.PI * 2); h.fill();
          h.fillStyle = "#e6e6e6"; h.beginPath(); h.arc(bx, by, 2.5, 0, Math.PI * 2); h.fill();
          c.fillStyle = "#64748b"; c.beginPath(); c.arc(bx, by, 2.8, 0, Math.PI * 2); c.fill();
        });

        // Cooling exhaust louver slots on alternate panels
        if (idx === 1 || idx === 2) {
          for (let lv = 0; lv < 6; lv++) {
            const ly = y + 56 + lv * 22;
            h.fillStyle = "#161616"; h.fillRect(x + 40, ly, w - 80, 9);
            h.fillStyle = "#c8c8c8"; h.fillRect(x + 40, ly + 9, w - 80, 2);
            c.fillStyle = "#070b12"; c.fillRect(x + 40, ly, w - 80, 9);
            r.fillStyle = "#b8b8b8"; r.fillRect(x + 40, ly, w - 80, 9);
          }
        }
      });

      // Subtle industrial engravings (Restrained markings, zero visual spam)
      c.fillStyle = "rgba(148, 163, 184, 0.50)";
      c.font = "bold 11px monospace";
      c.fillText("ITER-CORE // SECTOR-A", 28, 38);
      c.fillText("CRYO-MANIFOLD // T4", 282, 38);
      e.fillStyle = "#ffffff";
      e.fillRect(216, 254, 80, 2.5);
      e.fillRect(254, 216, 2.5, 80);

      // Sobel heightfield -> Normal Map
      const src = h.getImageData(0, 0, S, S).data;
      const nCv = document.createElement("canvas"); nCv.width = S; nCv.height = S;
      const nCtx = nCv.getContext("2d");
      const dstImg = nCtx.createImageData(S, S);
      const dst = dstImg.data;
      const hAt = (px, py) => src[(((py + S) % S) * S + ((px + S) % S)) * 4] / 255.0;
      const str = 2.8;
      for (let y = 0; y < S; y++) {
        for (let x = 0; x < S; x++) {
          const tl = hAt(x - 1, y - 1), t = hAt(x, y - 1), tr = hAt(x + 1, y - 1);
          const l  = hAt(x - 1, y),                        r0 = hAt(x + 1, y);
          const bl = hAt(x - 1, y + 1), b = hAt(x, y + 1), br = hAt(x + 1, y + 1);
          let nx = -((tr + 2 * r0 + br) - (tl + 2 * l + bl)) * str;
          let ny = -((bl + 2 * b + br) - (tl + 2 * t + tr)) * str;
          let nz = 1.0;
          const inv = 1.0 / Math.sqrt(nx * nx + ny * ny + nz * nz);
          const o = (y * S + x) * 4;
          dst[o] = Math.round((nx * inv * 0.5 + 0.5) * 255);
          dst[o + 1] = Math.round((ny * inv * 0.5 + 0.5) * 255);
          dst[o + 2] = Math.round((nz * inv * 0.5 + 0.5) * 255);
          dst[o + 3] = 255;
        }
      }
      nCtx.putImageData(dstImg, 0, 0);

      const mk = (cv) => {
        const tx = new THREE.CanvasTexture(cv);
        tx.wrapS = THREE.RepeatWrapping; tx.wrapT = THREE.RepeatWrapping;
        tx.needsUpdate = true; return tx;
      };
      return { map: mk(cCv), normalMap: mk(nCv), roughnessMap: mk(rCv), emissiveMap: mk(eCv) };
    },

    createPrecisionDial(THREE) {
      const S = 1024;
      const cv = document.createElement("canvas"); cv.width = S; cv.height = S;
      const ctx = cv.getContext("2d");
      const cx = S / 2, cy = S / 2;
      ctx.strokeStyle = "rgba(255,255,255,0.65)";
      for (let i = 0; i < 180; i++) {
        const a = (i / 180) * Math.PI * 2;
        const maj = i % 15 === 0, mid = i % 5 === 0;
        const r0 = maj ? 390 : (mid ? 414 : 428);
        ctx.lineWidth = maj ? 3.5 : 1.5;
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0);
        ctx.lineTo(cx + Math.cos(a) * 452, cy + Math.sin(a) * 452); ctx.stroke();
      }
      [296, 344, 382, 466, 492].forEach((r, idx) => {
        ctx.lineWidth = idx === 3 ? 2.4 : 1.4;
        ctx.strokeStyle = idx % 2 === 0 ? "rgba(255,255,255,0.52)" : "rgba(255,255,255,0.25)";
        ctx.setLineDash(idx === 1 ? [20, 12] : (idx === 4 ? [6, 12] : []));
        ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
      });
      const tex = new THREE.CanvasTexture(cv);
      tex.anisotropy = 4; tex.needsUpdate = true; return tex;
    },

    // Extruded curved bulkhead wedge (true architectural bevel geometry)
    createArcBulkheadGeo(THREE, rIn, rOut, halfSpan, depth) {
      const sh = new THREE.Shape();
      sh.absarc(0, 0, rIn, -halfSpan, halfSpan, false);
      sh.absarc(0, 0, rOut, halfSpan, -halfSpan, true);
      sh.closePath();
      const geo = new THREE.ExtrudeGeometry(sh, {
        depth, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.035, bevelSegments: 2, curveSegments: 20,
      });
      geo.translate(0, 0, -depth * 0.5);
      return geo;
    },

    // D-shaped Tokamak toroidal magnetic coil silhouette
    createDCoilCurve(THREE, radius) {
      const pts = [];
      const steps = 28;
      for (let i = 0; i <= steps; i++) {
        const t = (i / steps) * Math.PI * 2;
        // Authentic D-profile: flat vertical inner leg, arched outer curve
        const rx = Math.cos(t);
        const ry = Math.sin(t);
        const x = rx < 0 ? 0.72 + rx * 0.14 : 0.72 + rx * radius;
        const y = ry * (radius * 1.16) * (rx < 0 ? 0.88 : 1.0);
        pts.push(new THREE.Vector3(x, y, 0));
      }
      return new THREE.CatmullRomCurve3(pts, true);
    },
  };

  // -------------------------------------------------------------------------
  // 2. MaterialLibrary (9 Distinct PBR Materials A–I)
  // -------------------------------------------------------------------------
  function MaterialLibrary(THREE, armorTex, c1, c2, shaderUniforms) {
    // A: Dark Industrial Titanium (normal & roughness mapped)
    const matTitanium = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: armorTex.map,
      normalMap: armorTex.normalMap,
      normalScale: new THREE.Vector2(1.25, 1.25),
      roughnessMap: armorTex.roughnessMap,
      emissive: c1,
      emissiveMap: armorTex.emissiveMap,
      emissiveIntensity: 0.35,
      metalness: 0.88,
      roughness: 0.74,
    });
    // B: Graphite Gunmetal
    const matGunmetal = new THREE.MeshStandardMaterial({
      color: 0x263143,
      normalMap: armorTex.normalMap,
      normalScale: new THREE.Vector2(0.7, 0.7),
      metalness: 0.90,
      roughness: 0.32,
    });
    // C: Brushed Silver Metallic Alloy (chrome highlights)
    const matAlloy = new THREE.MeshStandardMaterial({
      color: 0xdbeafe,
      metalness: 0.96,
      roughness: 0.16,
    });
    // D: Dark Ceramic Thermal Protection (matte low-metalness high-contrast tiles)
    const matCeramic = new THREE.MeshStandardMaterial({
      color: 0x0b1019,
      metalness: 0.10,
      roughness: 0.78,
    });
    // E: Copper-Alloy Electromagnetic Coil Windings
    const matCopper = new THREE.MeshStandardMaterial({
      color: 0xb87333,
      metalness: 0.93,
      roughness: 0.22,
    });
    // F: Translucent Containment Quartz Shielding
    const matContainmentGlass = new THREE.MeshPhysicalMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.14,
      roughness: 0.08,
      metalness: 0.08,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    // G: Electric Blue Energy Conduit Pulse Shader
    const matConduitIn = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uIntensity; uniform float uGlowMul;
        uniform vec3 uColorA;
        varying vec2 vUv;
        void main() {
          float wave = pow(0.5 + 0.5 * sin(vUv.x * 38.0 - uTime * (4.2 + uCpu * 8.5)), 7.0);
          vec3 col = mix(uColorA * 0.4, vec3(0.92, 0.98, 1.0), wave * 0.75) * (0.25 + wave * 0.75) * uIntensity * uGlowMul;
          gl_FragColor = vec4(col, clamp((0.28 + wave * 0.68) * uGlowMul, 0.0, 0.95));
        }
      `,
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
    });
    // G2: Secondary Return Circuit Conduits (deep cyan)
    const matConduitOut = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uIntensity; uniform float uGlowMul;
        uniform vec3 uColorB;
        varying vec2 vUv;
        void main() {
          float wave = pow(0.5 + 0.5 * sin(vUv.x * 30.0 + uTime * (3.2 + uCpu * 6.0)), 6.0);
          vec3 col = uColorB * (0.35 + wave * 0.95) * uIntensity * uGlowMul;
          gl_FragColor = vec4(col, clamp((0.22 + wave * 0.62) * uGlowMul, 0.0, 0.90));
        }
      `,
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
    });
    // H & I: Solid Indicator Emissives
    const matIndicatorBlue = new THREE.MeshBasicMaterial({ color: c1 });
    const matIndicatorIce = new THREE.MeshBasicMaterial({ color: 0xe0f2fe });

    return {
      matTitanium, matGunmetal, matAlloy, matCeramic, matCopper,
      matContainmentGlass, matConduitIn, matConduitOut,
      matIndicatorBlue, matIndicatorIce,
    };
  }

  // -------------------------------------------------------------------------
  // 3. Assembly A: Industrial Outer Containment Chassis + Base Deck
  // -------------------------------------------------------------------------
  function IndustrialChassis(THREE, mats, dialTex, boltCoords, louverCoords, ledCoords) {
    const group = new THREE.Group();

    // Heavy stepped upper & lower containment shroud frames (front + back Z depth!)
    const segGeo = ReactorGeometry.createArcBulkheadGeo(THREE, 2.74, 3.30, 0.25, 0.92);
    const ribGeo = ReactorGeometry.createArcBulkheadGeo(THREE, 2.58, 2.86, 0.14, 1.24);
    const ceramicTileGeo = ReactorGeometry.createArcBulkheadGeo(THREE, 2.66, 2.76, 0.22, 0.72);

    // Dual massive fore & aft structural exoskeleton spine rings
    const spineF = new THREE.Mesh(new THREE.TorusGeometry(3.04, 0.11, 16, 84), mats.matGunmetal);
    spineF.position.z = 0.46; spineF.castShadow = true; spineF.receiveShadow = true;
    const spineB = spineF.clone(); spineB.position.z = -0.46;
    group.add(spineF, spineB);

    const sectors = 8;
    const dum = new THREE.Object3D();
    for (let i = 0; i < sectors; i++) {
      const a = (i / sectors) * Math.PI * 2 + Math.PI / 8;
      // Leave slight open diagnostic window on top-front so inner Tokamak coils remain readable
      const sector = new THREE.Mesh(segGeo, mats.matTitanium);
      sector.rotation.z = a; sector.castShadow = true; sector.receiveShadow = true;

      const innerRib = new THREE.Mesh(ribGeo, mats.matGunmetal);
      innerRib.rotation.z = a; innerRib.castShadow = true;

      const thermalTile = new THREE.Mesh(ceramicTileGeo, mats.matCeramic);
      thermalTile.rotation.z = a;

      group.add(sector, innerRib, thermalTile);

      // Register Instanced Bolts along Fore & Aft bulkhead flanges
      for (let zS = -1; zS <= 1; zS += 2) {
        for (let b = -1; b <= 1; b += 2) {
          const ba = a + b * 0.18;
          dum.position.set(Math.cos(ba) * 3.04, Math.sin(ba) * 3.04, zS * 0.56);
          dum.rotation.set(Math.PI / 2, 0, ba);
          dum.scale.set(1, 1, 1);
          dum.updateMatrix();
          boltCoords.push(dum.matrix.clone());
        }
      }
      // Register Cooling Vents & Indicator Slits
      for (let lv = -1; lv <= 1; lv++) {
        const la = a + lv * 0.085;
        dum.position.set(Math.cos(la) * 3.30, Math.sin(la) * 3.30, 0);
        dum.rotation.set(0.18, 0, la);
        dum.scale.set(1, 1, 1);
        dum.updateMatrix();
        louverCoords.push(dum.matrix.clone());
      }
      dum.position.set(Math.cos(a) * 3.31, Math.sin(a) * 3.31, 0.28);
      dum.rotation.set(0, 0, a);
      dum.updateMatrix();
      ledCoords.push(dum.matrix.clone());
    }

    // Grounded Industrial Reactor Pedestal & Mounting Trunnions (outside rig tilt)
    const baseDeck = new THREE.Group();
    baseDeck.position.set(0, -2.58, 0);

    const plinthBase = new THREE.Mesh(new THREE.CylinderGeometry(2.75, 3.25, 0.24, 48), mats.matTitanium);
    plinthBase.receiveShadow = true;
    const plinthUpper = new THREE.Mesh(new THREE.CylinderGeometry(1.96, 2.26, 0.22, 48), mats.matGunmetal);
    plinthUpper.position.y = 0.22; plinthUpper.receiveShadow = true;
    const plinthTrim = new THREE.Mesh(new THREE.TorusGeometry(1.98, 0.028, 12, 84), mats.matAlloy);
    plinthTrim.rotation.x = Math.PI / 2; plinthTrim.position.y = 0.34;

    const floorDial = new THREE.Mesh(
      new THREE.CircleGeometry(3.45, 64),
      new THREE.MeshBasicMaterial({ map: dialTex, color: 0x38bdf8, transparent: true, opacity: 0.38, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    floorDial.rotation.x = -Math.PI / 2; floorDial.position.y = 0.04;

    // 4 Heavy Angled Steel Cradle Trunnions anchoring chassis securely into pedestal
    [[-1, 1], [1, 1], [-1, -1], [1, -1]].forEach(([sx, sz]) => {
      const trunnion = new THREE.Mesh(new THREE.BoxGeometry(0.26, 1.32, 0.28), mats.matGunmetal);
      trunnion.position.set(sx * 2.02, 0.64, sz * 0.38);
      trunnion.rotation.z = sx * 0.48;
      trunnion.castShadow = true;
      const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 0.36, 14), mats.matAlloy);
      pin.rotation.x = Math.PI / 2;
      pin.position.set(sx * 2.38, 0.14, sz * 0.38);
      baseDeck.add(trunnion, pin);
    });

    baseDeck.add(plinthBase, plinthUpper, plinthTrim, floorDial);
    return { group, baseDeck, floorDial };
  }

  // -------------------------------------------------------------------------
  // 4. Assembly B & C: Precision Segmented Gyroscope Mechanism
  // -------------------------------------------------------------------------
  function GyroscopicAssembly(THREE, mats, dialTex) {
    const primary = new THREE.Group();
    const secondary = new THREE.Group();

    // Segmented Reinforced Beam Ring Builder (NOT plain flat Torus pipes!)
    function makeSegmentedRing(radius, tubeR, segCount, armMat, accentMat) {
      const grp = new THREE.Group();
      // Main structural twin-rail box-section loop
      const railF = new THREE.Mesh(new THREE.TorusGeometry(radius, tubeR * 0.62, 14, 96), armMat);
      railF.position.z = tubeR * 0.55; railF.castShadow = true;
      const railB = railF.clone(); railB.position.z = -tubeR * 0.55;
      // Inner embedded directional track
      const conduitLoop = new THREE.Mesh(new THREE.TorusGeometry(radius - tubeR * 0.85, tubeR * 0.24, 10, 96), mats.matConduitIn);
      // Outer metallic gear/cog rack teeth
      const ribGeo = new THREE.BoxGeometry(tubeR * 2.2, tubeR * 1.9, tubeR * 2.4);
      const bearingGeo = new THREE.CylinderGeometry(tubeR * 0.42, tubeR * 0.42, tubeR * 2.8, 12);
      for (let i = 0; i < segCount; i++) {
        const a = (i / segCount) * Math.PI * 2;
        const unit = new THREE.Group();
        unit.position.set(Math.cos(a) * radius, Math.sin(a) * radius, 0);
        unit.rotation.z = a;
        const rib = new THREE.Mesh(ribGeo, mats.matTitanium);
        rib.castShadow = true;
        const br = new THREE.Mesh(bearingGeo, accentMat);
        br.rotation.x = Math.PI / 2;
        unit.add(rib, br);
        grp.add(unit);
      }
      grp.add(railF, railB, conduitLoop);
      return grp;
    }

    // Ring 1 (Primary Horizontal-Tilted Segmented Stator Carrier, r = 2.42)
    const ringOuter = makeSegmentedRing(2.42, 0.082, 12, mats.matGunmetal, mats.matAlloy);
    ringOuter.rotation.set(Math.PI / 2 - 0.16, 0.14, 0);

    // Ring 2 (Primary Heavy Structural Tilted Gyroscope +34 deg, r = 2.12)
    const ringMain = makeSegmentedRing(2.12, 0.074, 10, mats.matTitanium, mats.matCopper);
    ringMain.rotation.set(0.59, 0.25, 0.1);

    // Calibrated technical dial ring inlaid behind primary gyro
    const dialPlate = new THREE.Mesh(
      new THREE.RingGeometry(1.88, 2.38, 96),
      new THREE.MeshBasicMaterial({ map: dialTex, color: 0x38bdf8, transparent: true, opacity: 0.28, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    ringOuter.add(dialPlate);

    primary.add(ringOuter, ringMain);

    // Ring 3 (Secondary Counter-Rotating Polished Alloy Gimbal -38 deg, r = 1.82)
    const ringSecA = makeSegmentedRing(1.82, 0.064, 8, mats.matAlloy, mats.matIndicatorBlue);
    ringSecA.rotation.set(-0.66, -0.42, 0.28);

    // Ring 4 (Internal Stabilizer Ring + Equatorial Stator Vane Rotor, r = 1.50)
    const ringStab = makeSegmentedRing(1.50, 0.052, 8, mats.matGunmetal, mats.matAlloy);
    ringStab.rotation.set(0.18, 0.85, -0.2);

    // Ring 5 (High-Speed Inner Magnetic Compression Turbine Rotor, r = 1.24)
    const ringTurbine = new THREE.Group();
    const rtLoop = new THREE.Mesh(new THREE.TorusGeometry(1.24, 0.048, 14, 84), mats.matGunmetal);
    const vaneGeo = new THREE.BoxGeometry(0.055, 0.24, 0.14);
    for (let v = 0; v < 20; v++) {
      const va = (v / 20) * Math.PI * 2;
      const vn = new THREE.Mesh(vaneGeo, v % 4 === 0 ? mats.matAlloy : mats.matCeramic);
      vn.position.set(Math.cos(va) * 1.18, Math.sin(va) * 1.18, 0);
      vn.rotation.set(0.38, 0, va + Math.PI / 2);
      ringTurbine.add(vn);
    }
    ringTurbine.add(rtLoop);
    ringTurbine.rotation.set(Math.PI / 2, 0, 0);

    secondary.add(ringSecA, ringStab, ringTurbine);

    return {
      primary, secondary, dialPlate,
      ringOuter, ringMain, ringSecA, ringStab, ringTurbine,
    };
  }

  // -------------------------------------------------------------------------
  // 5. Assembly D: 12 D-Shaped Tokamak Electromagnetic Coils (Copper + Ceramic)
  // -------------------------------------------------------------------------
  function MagneticContainment(THREE, mats) {
    const group = new THREE.Group();
    const dCurve = ReactorGeometry.createDCoilCurve(THREE, 0.86);
    const coilCoreGeo = new THREE.TubeGeometry(dCurve, 44, 0.062, 10, true);
    const windingGeo = new THREE.TorusGeometry(0.088, 0.022, 8, 16);
    const glowTraceGeo = new THREE.TubeGeometry(dCurve, 40, 0.024, 8, true);

    const terminalMeshes = [];
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2;
      const cassette = new THREE.Group();
      cassette.rotation.y = a;

      // Dark titanium & ceramic armored cassette core
      const coreMesh = new THREE.Mesh(coilCoreGeo, mats.matGunmetal);
      coreMesh.castShadow = true;
      // Glowing electric-blue toroidal field channel inside D-coil
      const fluxLoop = new THREE.Mesh(glowTraceGeo, mats.matConduitIn);

      // 4 Copper-alloy electromagnetic winding collars + insulator sleeve per D-coil
      [0.12, 0.34, 0.66, 0.88].forEach((tPos) => {
        const pt = dCurve.getPointAt(tPos);
        const tan = dCurve.getTangentAt(tPos);
        const collar = new THREE.Mesh(windingGeo, mats.matCopper);
        collar.position.copy(pt);
        collar.lookAt(pt.clone().add(tan));
        cassette.add(collar);
      });

      // Terminal mounting lug connecting outer leg cleanly toward chassis
      const term = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.16, 0.16), mats.matCeramic);
      term.position.set(1.56, 0, 0);
      const busCap = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.12, 0.12), mats.matIndicatorIce);
      busCap.position.set(1.66, 0, 0);
      cassette.add(coreMesh, fluxLoop, term, busCap);
      terminalMeshes.push(busCap);

      group.add(cassette);
    }
    return { group, terminalMeshes };
  }

  // -------------------------------------------------------------------------
  // 6. Assembly E: Synchronized Mechanical Support Arms, Hydraulic Pistons & Couplings
  // -------------------------------------------------------------------------
  function MechanicalSystems(THREE, mats) {
    const group = new THREE.Group();
    const pistons = [];
    const couplings = [];

    const mainBoomGeo = new THREE.BoxGeometry(0.86, 0.22, 0.28);
    const braceGeo = new THREE.BoxGeometry(0.70, 0.11, 0.12);
    const sleeveGeo = new THREE.CylinderGeometry(0.072, 0.072, 0.56, 12);
    const rodGeo = new THREE.CylinderGeometry(0.036, 0.036, 0.52, 12);
    const knuckleGeo = new THREE.CylinderGeometry(0.115, 0.115, 0.34, 16);

    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
      const arm = new THREE.Group();
      arm.rotation.z = a;

      // Anchored directly into outer bulkhead collar (r = 2.74 -> inward to r = 1.72)
      const clevis = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.36, 0.42), mats.matGunmetal);
      clevis.position.set(2.74, 0, 0);

      const boom = new THREE.Mesh(mainBoomGeo, mats.matTitanium);
      boom.position.set(2.34, -0.04, (i % 2 === 0 ? 0.12 : -0.12));
      boom.rotation.y = (i % 2 === 0 ? -0.18 : 0.18);
      boom.castShadow = true;

      const brace = new THREE.Mesh(braceGeo, mats.matCeramic);
      brace.position.set(2.32, -0.15, 0);

      // Rotational Knuckle Pin Joint
      const knuckle = new THREE.Mesh(knuckleGeo, mats.matCopper);
      knuckle.rotation.x = Math.PI / 2;
      knuckle.position.set(2.68, 0.06, 0);

      // Dual-Stage Hydraulic Actuator (Fixed sleeve + sliding chrome rod along arm X axis)
      const sleeve = new THREE.Mesh(sleeveGeo, mats.matGunmetal);
      sleeve.rotation.z = Math.PI / 2;
      sleeve.position.set(2.44, 0.16, 0);

      const rod = new THREE.Mesh(rodGeo, mats.matAlloy);
      rod.rotation.z = Math.PI / 2;
      rod.position.set(2.10, 0.16, 0);
      rod.userData = { baseX: 2.10, phase: i * 0.785 };
      pistons.push(rod);

      // Inner Mechanical Magnetic Coupling Jaw grasping inner ring rail
      const jaw = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.30, 0.28), mats.matAlloy);
      jaw.position.set(1.88, 0.02, 0);
      couplings.push(jaw);

      arm.add(clevis, boom, brace, knuckle, sleeve, rod, jaw);
      group.add(arm);
    }
    return { group, pistons, couplings };
  }

  // -------------------------------------------------------------------------
  // 7. Assembly F & G: 5-Layer Plasma Chamber + Electric Blue / Ice-White Fusion Core
  // -------------------------------------------------------------------------
  function PlasmaChamberAndCore(THREE, mats, shaderUniforms, texSoftGlow) {
    const chamberGroup = new THREE.Group();
    const coreGroup = new THREE.Group();

    // Layer 1: Outer Quartz/Glass Magnetic Boundary Shroud (with crisp Fresnel rim)
    const boundaryShell = new THREE.Mesh(new THREE.SphereGeometry(0.96, 48, 48), mats.matContainmentGlass);

    // Layer 2: Transparent Magnetic Pinch Fresnel Rim Shader (Electric Blue -> Ice White)
    const pinchMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        varying vec3 vN; varying vec3 vV;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uColorA; uniform float uCpu; uniform float uIntensity; uniform float uGlowMul;
        varying vec3 vN; varying vec3 vV;
        void main() {
          float rim = pow(1.0 - max(0.0, dot(normalize(vN), normalize(vV))), 3.5);
          vec3 col = mix(uColorA, vec3(0.90, 0.98, 1.0), rim * 0.45);
          gl_FragColor = vec4(col * (1.2 + uCpu * 0.6) * uIntensity * uGlowMul, rim * 0.72 * uGlowMul);
        }
      `,
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    });
    const shieldLayer = new THREE.Mesh(new THREE.SphereGeometry(0.88, 44, 44), pinchMat);

    // Layer 3: Coherent Helical Magnetic Flux Field Ribbons inside chamber (NOT random)
    const fluxRibbons = new THREE.Group();
    for (let k = 0; k < 3; k++) {
      const pts = [];
      for (let s = 0; s <= 64; s++) {
        const t = (s / 64) * Math.PI * 2;
        const ph = (k / 3) * Math.PI * 2;
        const rM = 0.74 + 0.08 * Math.sin(t * 4.0 + ph);
        pts.push(new THREE.Vector3(Math.cos(t) * rM, Math.sin(t * 2.0 + ph) * 0.45, Math.sin(t) * rM));
      }
      const tube = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, true), 84, 0.016, 6, true), mats.matConduitIn);
      fluxRibbons.add(tube);
    }

    chamberGroup.add(boundaryShell, shieldLayer, fluxRibbons);

    // Layer 4: Flowing Electric Blue / Deep Cyan Plasma Convective Shell (Domain-Warped GLSL)
    const plasmaShellMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        uniform float uTime; uniform float uCpu;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          float disp = sin(position.x * 5.2 + uTime * 2.1) * cos(position.y * 5.2 - uTime * 1.9) * (0.012 + uCpu * 0.028);
          vec3 pos = position + normal * disp;
          vObjPos = pos; vNormal = normalize(normalMatrix * normal);
          vec4 mv = modelViewMatrix * vec4(pos, 1.0); vViewPos = -mv.xyz;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uIntensity; uniform float uGlowMul;
        uniform vec3 uColorA; uniform vec3 uColorB;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          float ang = atan(vObjPos.z, vObjPos.x);
          float f1 = sin(vObjPos.y * 9.0 + ang * 3.0 - uTime * (2.2 + uCpu * 3.2));
          float f2 = cos(vObjPos.y * 6.5 - ang * 4.0 + uTime * 1.7);
          float fil = smoothstep(0.32, 0.94, 0.5 + 0.5 * (f1 * f2));
          float fres = pow(1.0 - max(0.0, dot(normalize(vNormal), normalize(vViewPos))), 2.2);
          vec3 blueBase = mix(uColorB * 0.65, uColorA, fil);
          vec3 iceFil = mix(blueBase, vec3(0.90, 0.98, 1.0), smoothstep(0.75, 1.0, fil + fres * 0.35));
          float alpha = clamp((fil * 0.56 + fres * 0.44) * uGlowMul, 0.0, 0.88);
          gl_FragColor = vec4(iceFil * (0.88 + uCpu * 0.65) * uIntensity * uGlowMul, alpha);
        }
      `,
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    });
    const plasmaShell = new THREE.Mesh(new THREE.SphereGeometry(0.68, 48, 48), plasmaShellMat);

    // Layer 5: Concentrated Ice-White / Electric-Blue Central Fusion Nucleus
    const nucleusMat = new THREE.ShaderMaterial({
      uniforms: shaderUniforms,
      vertexShader: `
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        void main() {
          vObjPos = position; vNormal = normalize(normalMatrix * normal);
          vec4 mv = modelViewMatrix * vec4(position, 1.0); vViewPos = -mv.xyz;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform float uTime; uniform float uCpu; uniform float uHeat; uniform float uIntensity; uniform float uGlowMul;
        uniform vec3 uColorA; uniform vec3 uColorB;
        varying vec3 vObjPos; varying vec3 vNormal; varying vec3 vViewPos;
        float n3(vec3 p) {
          float acc = 0.0; float amp = 0.5;
          for (int i = 0; i < 4; i++) {
            acc += amp * abs(sin(p.x + cos(p.y * 1.4 - uTime * 0.85)) * sin(p.z - sin(p.x * 1.25 + uTime * 0.65)));
            p = p * 2.05 + vec3(1.2, -1.7, 2.1); amp *= 0.5;
          }
          return clamp(acc, 0.0, 1.2);
        }
        void main() {
          float f = n3(vObjPos * 3.8 + vec3(0.0, -uTime * (0.5 + uCpu * 1.2), uTime * 0.2));
          float hot = pow(clamp(f, 0.0, 1.0), 1.7);
          float centerGlow = pow(max(0.0, dot(normalize(vNormal), normalize(vViewPos))), 1.4);
          vec3 col = mix(vec3(0.02, 0.14, 0.34), uColorA, smoothstep(0.15, 0.65, hot));
          col = mix(col, vec3(0.92, 0.98, 1.0), smoothstep(0.55, 1.0, hot * 0.65 + centerGlow * 0.65));
          col = mix(col, vec3(1.0, 0.52, 0.18), clamp((uHeat - 0.65) * 0.85, 0.0, 0.55));
          gl_FragColor = vec4(col * (0.85 + uCpu * 0.8) * uIntensity * uGlowMul, max(0.2, uGlowMul));
        }
      `,
      transparent: true,
    });
    const nucleus = new THREE.Mesh(new THREE.SphereGeometry(0.44, 48, 48), nucleusMat);

    // Subtle controlled ice-white flare + bounded intermittent arcs
    const coreGlow = new THREE.Sprite(new THREE.SpriteMaterial({
      map: texSoftGlow, color: 0x7dd3fc, transparent: true, opacity: 0.36,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }));
    coreGlow.scale.set(2.4, 2.4, 1);

    const arcs = [];
    for (let a = 0; a < 4; a++) {
      const pts = []; for (let p = 0; p <= 14; p++) pts.push(new THREE.Vector3());
      const ln = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(pts),
        new THREE.LineBasicMaterial({ color: 0xe0f2fe, transparent: true, opacity: 0.0, blending: THREE.AdditiveBlending })
      );
      ln.userData = { life: 0 };
      coreGroup.add(ln);
      arcs.push(ln);
    }

    coreGroup.add(plasmaShell, nucleus, coreGlow);
    return { chamberGroup, coreGroup, boundaryShell, shieldLayer, fluxRibbons, plasmaShell, nucleus, coreGlow, arcs };
  }

  // -------------------------------------------------------------------------
  // 8. Assembly H: Directional Energy Conduits & Ordered Magnetic Orbitals
  // -------------------------------------------------------------------------
  function EnergyTransmission(THREE, mats, texSoftGlow) {
    const group = new THREE.Group();
    const pipes = [];
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
      const zS = (i % 2 === 0 ? 0.34 : -0.34);
      const crv = new THREE.CatmullRomCurve3([
        new THREE.Vector3(Math.cos(a) * 3.02, Math.sin(a) * 3.02, zS),
        new THREE.Vector3(Math.cos(a) * 2.48, Math.sin(a) * 2.48, zS * 0.65),
        new THREE.Vector3(Math.cos(a + 0.14) * 1.88, Math.sin(a + 0.14) * 1.88, zS * 0.25),
        new THREE.Vector3(Math.cos(a + 0.20) * 1.24, Math.sin(a + 0.20) * 1.24, 0),
      ]);
      const pMesh = new THREE.Mesh(
        new THREE.TubeGeometry(crv, 36, 0.028, 8, false),
        i % 2 === 0 ? mats.matConduitIn : mats.matConduitOut
      );
      group.add(pMesh);
      pipes.push(pMesh);
    }

    // Coherent toroidal particle tracers strictly confined to two tilted magnetic orbits
    const COUNT = 220;
    const pos = new Float32Array(COUNT * 3);
    const meta = [];
    for (let i = 0; i < COUNT; i++) {
      const lane = i % 2;
      meta.push({
        angle: Math.random() * Math.PI * 2,
        speed: (lane === 0 ? 0.55 : -0.42) * (0.75 + Math.random() * 0.5),
        radius: lane === 0 ? (1.36 + Math.random() * 0.16) : (1.98 + Math.random() * 0.18),
        tilt: lane === 0 ? 0.58 : -0.66,
      });
    }
    const orbGeo = new THREE.BufferGeometry();
    orbGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const orbMat = new THREE.PointsMaterial({
      color: 0x38bdf8, map: texSoftGlow, size: 0.13, transparent: true, opacity: 0.72,
      blending: THREE.AdditiveBlending, depthWrite: false,
    });
    const particles = new THREE.Points(orbGeo, orbMat);
    group.add(particles);
    return { group, pipes, particles, orbGeo, orbMat, meta, COUNT };
  }

  // -------------------------------------------------------------------------
  // 9. Assembly I: Dedicated RAM Cryo-Energy Reservoir Vessel
  // -------------------------------------------------------------------------
  function TelemetryVisualController(THREE, mats) {
    const ramVessel = new THREE.Group();
    // Integrated seamlessly on front-lower bezel of pedestal manifold
    ramVessel.position.set(0, -2.35, 2.02);
    const segs = [];
    const segGeo = new THREE.BoxGeometry(0.24, 0.085, 0.11);
    const frameGeo = new THREE.BoxGeometry(2.9, 0.14, 0.14);
    const shroud = new THREE.Mesh(frameGeo, mats.matGunmetal);
    shroud.position.set(0, -0.04, -0.02);
    ramVessel.add(shroud);

    for (let s = 0; s < 10; s++) {
      const sm = new THREE.Mesh(segGeo, new THREE.MeshBasicMaterial({ color: 0x0ea5e9, transparent: true, opacity: 0.85 }));
      sm.position.set((s - 4.5) * 0.27, 0.01, 0.04);
      ramVessel.add(sm);
      segs.push(sm);
    }
    return { ramVessel, segs };
  }

  // -------------------------------------------------------------------------
  // 10. Top-Level ReactorScene Assembly + AnimationController + Inspector API
  // -------------------------------------------------------------------------
  function build(THREE, ctx) {
    const { parentGroup, c1, c2, texSoftGlow, shaderUniforms } = ctx;
    shaderUniforms.uGlowMul = shaderUniforms.uGlowMul || { value: 1.0 };

    const armorTex = ReactorGeometry.createArmorTextures(THREE);
    const dialTex = ReactorGeometry.createPrecisionDial(THREE);
    const mats = MaterialLibrary(THREE, armorTex, c1, c2, shaderUniforms);

    const rig = new THREE.Group();
    rig.position.set(0, 0.48, 0);
    rig.rotation.set(0.14, -0.18, 0);
    parentGroup.add(rig);

    // Physical Internal Core Illumination: illuminates underside/inner bevels of chassis & arms
    const coreLight = new THREE.PointLight(c1.getHex(), 3.6, 15, 2);
    coreLight.position.set(0, 0, 0);
    rig.add(coreLight);

    const boltCoords = [], louverCoords = [], ledCoords = [];
    const chassis = IndustrialChassis(THREE, mats, dialTex, boltCoords, louverCoords, ledCoords);
    rig.add(chassis.group);
    parentGroup.add(chassis.baseDeck);

    // Micro-geometry instanced hardware (3 draw calls total!)
    const microGroup = new THREE.Group();
    const boltMesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.036, 0.036, 0.09, 6), mats.matAlloy, boltCoords.length);
    boltCoords.forEach((m, i) => boltMesh.setMatrixAt(i, m));
    boltMesh.instanceMatrix.needsUpdate = true;

    const louverMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.06, 0.16, 0.38), mats.matGunmetal, louverCoords.length);
    louverCoords.forEach((m, i) => louverMesh.setMatrixAt(i, m));
    louverMesh.instanceMatrix.needsUpdate = true;

    const ledMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.045, 0.14, 0.07), mats.matIndicatorBlue, ledCoords.length);
    ledCoords.forEach((m, i) => ledMesh.setMatrixAt(i, m));
    ledMesh.instanceMatrix.needsUpdate = true;

    microGroup.add(boltMesh, louverMesh, ledMesh);
    rig.add(microGroup);

    const gyro = GyroscopicAssembly(THREE, mats, dialTex);
    rig.add(gyro.primary, gyro.secondary);

    const coils = MagneticContainment(THREE, mats);
    rig.add(coils.group);

    const mech = MechanicalSystems(THREE, mats);
    rig.add(mech.group);

    const plasma = PlasmaChamberAndCore(THREE, mats, shaderUniforms, texSoftGlow);
    rig.add(plasma.chamberGroup, plasma.coreGroup);

    const transmission = EnergyTransmission(THREE, mats, texSoftGlow);
    rig.add(transmission.group);

    const ramDisplay = TelemetryVisualController(THREE, mats);
    parentGroup.add(ramDisplay.ramVessel);

    // Inspection Visibility Controller (for isolated mechanical vs energy inspection)
    const parts = {
      chassis: chassis.group,
      primaryGyro: gyro.primary,
      secondaryGyro: gyro.secondary,
      coils: coils.group,
      mechanics: mech.group,
      plasmaChamber: plasma.chamberGroup,
      fusionCore: plasma.coreGroup,
      conduits: transmission.group,
      microDetails: microGroup,
    };

    function setPartVisible(key, vis) {
      if (parts[key]) parts[key].visible = Boolean(vis);
    }

    function setGlowEnabled(enabled) {
      const mul = enabled ? 1.0 : 0.0;
      shaderUniforms.uGlowMul.value = mul;
      mats.matTitanium.emissiveIntensity = enabled ? 0.35 : 0.0;
      plasma.chamberGroup.visible = enabled;
      plasma.coreGroup.visible = enabled;
      transmission.group.visible = enabled;
      gyro.dialPlate.visible = enabled;
      chassis.floorDial.visible = enabled;
      coreLight.intensity = enabled ? 3.6 : 0.0;
      ramDisplay.segs.forEach((s) => { s.material.opacity = enabled ? 0.85 : 0.25; });
    }

    function setColors(col1, col2) {
      mats.matTitanium.emissive.copy(col1);
      mats.matIndicatorBlue.color.copy(col1);
      gyro.dialPlate.material.color.copy(col1);
      chassis.floorDial.material.color.copy(col1);
      transmission.orbMat.color.copy(col1);
      ramDisplay.segs.forEach((s) => s.material.color.copy(col1));
      if (shaderUniforms.uGlowMul.value > 0) coreLight.color.copy(col1);
    }

    function update(dt, simTime, state) {
      const { cpuN, ramN, gpuDriver, heatN, netSpeed, intensity } = state;
      const glowOn = shaderUniforms.uGlowMul.value > 0.01;

      if (glowOn) {
        if (heatN > 0.68) {
          const amber = new THREE.Color(0xf59e0b).lerp(new THREE.Color(0xf43f5e), (heatN - 0.68) / 0.32);
          mats.matIndicatorBlue.color.copy(amber);
          coreLight.color.copy(c1).lerp(amber, 0.35);
        } else {
          mats.matIndicatorBlue.color.copy(c1);
          coreLight.color.copy(c1);
        }
        coreLight.intensity = (2.8 + cpuN * 2.4 + gpuDriver * 1.4) * intensity;

        const pulse = 1.0 + Math.sin(simTime * 2.2) * 0.02 + cpuN * 0.08;
        plasma.coreGroup.scale.setScalar(pulse);
        plasma.nucleus.rotation.y += dt * (0.25 + cpuN * 0.6);
        plasma.plasmaShell.rotation.y -= dt * (0.32 + gpuDriver * 0.75);
        plasma.fluxRibbons.rotation.y += dt * (0.42 + cpuN * 0.55);
        plasma.coreGlow.scale.setScalar((2.3 + cpuN * 0.9 + gpuDriver * 0.6) * intensity);

        // Intermittent localized electrical arcs inside plasma chamber
        plasma.arcs.forEach((ln) => {
          ln.userData.life -= dt * 4.2;
          if (ln.userData.life <= 0 && Math.random() < (0.02 + cpuN * 0.12 + gpuDriver * 0.07)) {
            ln.userData.life = 1.0;
            const pos = ln.geometry.attributes.position.array;
            const a0 = Math.random() * Math.PI * 2, pitch = (Math.random() - 0.5) * 1.2;
            for (let p = 0; p <= 14; p++) {
              const frac = p / 14;
              const r = 0.74 + Math.sin(frac * Math.PI) * 0.32 + (Math.random() - 0.5) * 0.11;
              const a = a0 + frac * 0.95;
              pos[p * 3] = Math.cos(a) * Math.cos(pitch) * r;
              pos[p * 3 + 1] = Math.sin(pitch + frac * 0.35) * r + (Math.random() - 0.5) * 0.08;
              pos[p * 3 + 2] = Math.sin(a) * Math.cos(pitch) * r;
            }
            ln.geometry.attributes.position.needsUpdate = true;
          }
          ln.material.opacity = Math.max(0, ln.userData.life * 0.88);
        });

        // Ordered orbital telemetry particles
        const oArr = transmission.orbGeo.attributes.position.array;
        const spdMul = 0.75 + netSpeed * 0.3 + gpuDriver * 0.85;
        for (let i = 0; i < transmission.COUNT; i++) {
          const m = transmission.meta[i];
          m.angle += dt * m.speed * spdMul;
          const x = Math.cos(m.angle) * m.radius, y0 = Math.sin(m.angle) * m.radius;
          oArr[i * 3] = x;
          oArr[i * 3 + 1] = y0 * Math.sin(m.tilt);
          oArr[i * 3 + 2] = y0 * Math.cos(m.tilt);
        }
        transmission.orbGeo.attributes.position.needsUpdate = true;
      }

      // Synchronized Mechanical Motion Hierarchy (Heavy outer -> Agile inner)
      // 1. Primary slow deliberate mechanical carrier rotation
      gyro.ringOuter.rotation.z += dt * (0.14 + cpuN * 0.28);
      gyro.ringMain.rotation.z -= dt * (0.24 + cpuN * 0.52);
      gyro.ringMain.rotation.x = 0.59 + Math.sin(simTime * 0.45) * 0.08;
      // 2. Secondary agile counter-rotation & stabilizer oscillation
      gyro.ringSecA.rotation.z += dt * (0.34 + gpuDriver * 0.72);
      gyro.ringSecA.rotation.y = -0.42 + Math.cos(simTime * 0.42) * 0.10;
      gyro.ringStab.rotation.z -= dt * (0.30 + ramN * 0.42);
      // 3. Inner high-speed turbine rotor & coils pulse
      gyro.ringTurbine.rotation.z += dt * (0.95 + gpuDriver * 3.2 + cpuN * 1.4);
      chassis.floorDial.rotation.z -= dt * 0.08;

      // 4. Articulated Piston Strokes (synchronized phase waves driven by CPU load)
      const strokeAmp = 0.04 + cpuN * 0.085;
      const strokeRate = 1.8 + cpuN * 4.5;
      for (let i = 0; i < mech.pistons.length; i++) {
        const pr = mech.pistons[i];
        pr.position.x = pr.userData.baseX + Math.sin(simTime * strokeRate + pr.userData.phase) * strokeAmp;
      }

      // 5. Segmented Base RAM Reservoir Level
      const litCount = Math.max(1, Math.round(ramN * ramDisplay.segs.length));
      ramDisplay.segs.forEach((seg, idx) => {
        seg.material.opacity = glowOn ? (idx < litCount ? 0.92 : 0.16) : (idx < litCount ? 0.45 : 0.12);
      });
    }

    return { setColors, setGlowEnabled, setPartVisible, update, rig, parts };
  }

  return { build };
})();
