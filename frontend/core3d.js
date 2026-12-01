/* core3d.js - Chaotic Age-of-Ultron crimson neural matrix:
 * dark obsidian-crimson nucleus, jagged polyhedral wireframe cages,
 * 3D neural synapse web, floating holographic data shards, and audio-reactive arcs.
 * Exposes: window.UltronCore.init(container) and window.UltronCore.setState(mode, audio)
 */
(function () {
  let scene, camera, renderer, clock, matrixGroup;
  let nucleus, nucleusUniforms, corona, coronaUniforms, glowSprite;
  let coreLight, rimLight;
  let wireCages = [];
  let dataShards = [];
  let filaments = [];
  let neuralLines, neuralNodes;

  let mode = "idle"; // "idle" | "listening" | "thinking" | "speaking"
  let targetBands = { level: 0, low: 0, mid: 0, high: 0 };
  let smoothBands = { level: 0, low: 0, mid: 0, high: 0 };
  let thinkFactor = 0;
  let listenFactor = 0;
  let speakFactor = 0;

  const NUCLEUS_VERT = `
    uniform float uTime;
    uniform float uLow;
    uniform float uThink;
    varying vec3 vNormal;
    varying vec3 vPos;
    varying float vTurbulence;

    void main() {
      vNormal = normalize(normalMatrix * normal);
      float speed = 2.0 + uThink * 3.0;
      float t = uTime * speed;
      float f1 = sin(position.x * 5.0 + t) * cos(position.y * 5.0 - t * 0.9) * sin(position.z * 5.0 + t * 1.2);
      float f2 = cos(position.x * 10.5 - t * 1.6) * sin(position.y * 10.5 + t * 1.1);
      float f3 = sin((position.x + position.y) * 15.0 + t * 2.1) * cos(position.z * 13.0 - t * 1.4);
      float turb = f1 * 0.45 + f2 * 0.35 + f3 * 0.20;

      float amp = 0.045 + uLow * 0.22 + uThink * 0.06;
      vec3 displaced = position + normal * (turb * amp);
      vPos = displaced;
      vTurbulence = turb;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
    }
  `;

  const NUCLEUS_FRAG = `
    uniform float uTime;
    uniform float uLevel;
    uniform float uSpeak;
    uniform float uListen;
    varying vec3 vNormal;
    varying vec3 vPos;
    varying float vTurbulence;

    void main() {
      vec3 viewDir = normalize(vec3(0.0, 0.0, 1.0));
      float fresnel = pow(1.0 - abs(dot(vNormal, viewDir)), 2.2);

      vec3 obsidian   = vec3(0.04, 0.004, 0.01);
      vec3 bloodRed   = vec3(0.86, 0.04, 0.12);
      vec3 hotCrimson = vec3(1.00, 0.16, 0.06);
      vec3 amberSurge = vec3(1.00, 0.62, 0.10);

      float veinField = (vPos.x * 1.2 + vPos.z * 0.9 + sin(vPos.y * 3.2 + uTime * 1.4) * 0.14) * 9.5;
      float veins = pow(1.0 - abs(sin(veinField - vPos.y * 6.5 + uTime * 1.6)), 9.0);
      float flow = smoothstep(-0.35, 0.55, vTurbulence * 0.8 + veins * 0.45);

      vec3 col = mix(obsidian, bloodRed, 0.18 + flow * 0.72);
      col += hotCrimson * veins * (0.45 + uLevel * 0.85 + uSpeak * 0.35);
      col += mix(hotCrimson, amberSurge, uListen * 0.85) * fresnel * (0.5 + uLevel * 0.65);

      gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
    }
  `;

  const CORONA_VERT = `
    varying vec3 vNormal;
    void main() {
      vNormal = normalize(normalMatrix * normal);
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `;

  const CORONA_FRAG = `
    uniform float uLevel;
    uniform float uListen;
    uniform float uThink;
    uniform float uSpeak;
    varying vec3 vNormal;
    void main() {
      vec3 viewDir = normalize(vec3(0.0, 0.0, 1.0));
      float rim = pow(1.0 - abs(dot(vNormal, viewDir)), 2.8);
      vec3 baseGlow = mix(vec3(0.85, 0.04, 0.12), vec3(1.0, 0.25, 0.06), uLevel);
      vec3 listenGlow = vec3(1.0, 0.68, 0.12);
      vec3 thinkGlow = vec3(1.0, 0.12, 0.42);
      vec3 glow = mix(baseGlow, listenGlow, uListen * 0.85);
      glow = mix(glow, thinkGlow, uThink * 0.6);
      float alpha = rim * (0.45 + uLevel * 0.5 + uListen * 0.15 + uSpeak * 0.15);
      gl_FragColor = vec4(glow * alpha, alpha);
    }
  `;

  function buildGlowTexture() {
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 128;
    const ctx = canvas.getContext("2d");
    const grad = ctx.createRadialGradient(64, 64, 4, 64, 64, 64);
    grad.addColorStop(0, "rgba(255, 45, 55, 0.85)");
    grad.addColorStop(0.35, "rgba(220, 18, 40, 0.38)");
    grad.addColorStop(0.7, "rgba(140, 8, 22, 0.10)");
    grad.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 128, 128);
    return new THREE.CanvasTexture(canvas);
  }

  function buildNeuralWeb(nodeCount) {
    const pts = [];
    for (let i = 0; i < nodeCount; i++) {
      const r = 1.05 + Math.pow(Math.random(), 0.75) * 1.45;
      const th = Math.random() * Math.PI * 2;
      const ph = Math.acos(2 * Math.random() - 1);
      pts.push(
        new THREE.Vector3(
          r * Math.sin(ph) * Math.cos(th),
          r * Math.sin(ph) * Math.sin(th),
          r * Math.cos(ph)
        )
      );
    }

    const linePositions = [];
    for (let i = 0; i < pts.length; i++) {
      let links = 0;
      for (let j = i + 1; j < pts.length; j++) {
        if (pts[i].distanceTo(pts[j]) < 1.02) {
          linePositions.push(pts[i].x, pts[i].y, pts[i].z, pts[j].x, pts[j].y, pts[j].z);
          links++;
          if (links >= 4) break;
        }
      }
    }

    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute("position", new THREE.Float32BufferAttribute(linePositions, 3));
    const lineMat = new THREE.LineBasicMaterial({
      color: 0xff1e38,
      transparent: true,
      opacity: 0.38,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const lines = new THREE.LineSegments(lineGeo, lineMat);

    const nodePositions = new Float32Array(pts.length * 3);
    for (let i = 0; i < pts.length; i++) {
      nodePositions[i * 3] = pts[i].x;
      nodePositions[i * 3 + 1] = pts[i].y;
      nodePositions[i * 3 + 2] = pts[i].z;
    }
    const nodeGeo = new THREE.BufferGeometry();
    nodeGeo.setAttribute("position", new THREE.BufferAttribute(nodePositions, 3));
    const nodeMat = new THREE.PointsMaterial({
      color: 0xff6a33,
      size: 0.045,
      transparent: true,
      opacity: 0.78,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const nodes = new THREE.Points(nodeGeo, nodeMat);
    return { lines, nodes };
  }

  function buildDataShards(count) {
    const list = [];
    for (let i = 0; i < count; i++) {
      const w = 0.28 + Math.random() * 0.42;
      const h = 0.18 + Math.random() * 0.28;
      const d = i % 3 === 0 ? 0.14 : 0.02;
      const edgeGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(w, h, d));
      const mat = new THREE.LineBasicMaterial({
        color: i % 2 === 0 ? 0xff1e38 : 0xff5a22,
        transparent: true,
        opacity: 0.45,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const mesh = new THREE.LineSegments(edgeGeo, mat);
      const r = 1.45 + Math.random() * 1.1;
      const angle = (i / count) * Math.PI * 2;
      const tilt = (Math.random() - 0.5) * 1.4;
      mesh.position.set(
        Math.cos(angle) * r,
        Math.sin(angle * 1.3) * r * 0.72,
        Math.sin(angle) * r * 0.65
      );
      mesh.rotation.set(tilt, angle, tilt * 0.7);
      list.push({
        mesh,
        mat,
        baseR: r,
        angle,
        speed: (i % 2 === 0 ? 1 : -1) * (0.18 + Math.random() * 0.28),
        bobPhase: Math.random() * Math.PI * 2,
      });
    }
    return list;
  }

  function buildJaggedFilaments(count) {
    const list = [];
    for (let i = 0; i < count; i++) {
      const pts = [];
      const r = 0.92 + (i % 4) * 0.16;
      const euler = new THREE.Euler(
        (Math.random() - 0.5) * Math.PI,
        (Math.random() - 0.5) * Math.PI,
        0
      );
      const start = Math.random() * Math.PI * 2;
      const span = 1.3 + Math.random() * 1.8;

      for (let k = 0; k <= 20; k++) {
        const a = start + (k / 20) * span;
        const spike = (k % 2 === 0 ? 1 : -1) * (0.04 + Math.random() * 0.08);
        const v = new THREE.Vector3(
          Math.cos(a) * (r + spike),
          Math.sin(a) * (r + spike),
          Math.sin(a * 4) * 0.12
        );
        v.applyEuler(euler);
        pts.push(v);
      }

      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({
        color: i % 3 === 0 ? 0xff8c1a : 0xff1e38,
        transparent: true,
        opacity: 0.42,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const line = new THREE.Line(geo, mat);
      list.push({ line, mat, speed: (i % 2 === 0 ? 1 : -1) * (0.35 + (i % 4) * 0.15) });
    }
    return list;
  }

  function init(container) {
    if (!container || typeof THREE === "undefined") return;

    scene = new THREE.Scene();
    matrixGroup = new THREE.Group();
    scene.add(matrixGroup);
    clock = new THREE.Clock();

    const w = container.clientWidth || 640;
    const h = container.clientHeight || 640;
    camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 100);
    camera.position.z = 8.4;

    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    scene.add(new THREE.AmbientLight(0x45121a, 0.9));
    coreLight = new THREE.PointLight(0xff1e38, 4.5, 16);
    coreLight.position.set(0, 0, 0.6);
    scene.add(coreLight);

    rimLight = new THREE.DirectionalLight(0xff5522, 1.8);
    rimLight.position.set(3, 4, 5);
    scene.add(rimLight);

    // 1. Volumetric Crimson Glow Halo
    glowSprite = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: buildGlowTexture(),
        color: 0xff1e38,
        transparent: true,
        opacity: 0.72,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    glowSprite.position.set(0, 0, -0.4);
    glowSprite.scale.set(4.0, 4.0, 1);
    matrixGroup.add(glowSprite);

    // 2. Dark Obsidian-Crimson Nucleus
    nucleusUniforms = {
      uTime: { value: 0 },
      uLow: { value: 0 },
      uLevel: { value: 0 },
      uThink: { value: 0 },
      uSpeak: { value: 0 },
      uListen: { value: 0 },
    };
    nucleus = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.68, 4),
      new THREE.ShaderMaterial({
        uniforms: nucleusUniforms,
        vertexShader: NUCLEUS_VERT,
        fragmentShader: NUCLEUS_FRAG,
        transparent: true,
      })
    );
    matrixGroup.add(nucleus);

    coronaUniforms = {
      uLevel: { value: 0 },
      uListen: { value: 0 },
      uThink: { value: 0 },
      uSpeak: { value: 0 },
    };
    corona = new THREE.Mesh(
      new THREE.SphereGeometry(0.88, 36, 36),
      new THREE.ShaderMaterial({
        uniforms: coronaUniforms,
        vertexShader: CORONA_VERT,
        fragmentShader: CORONA_FRAG,
        transparent: true,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    matrixGroup.add(corona);

    // 3. Jagged Polyhedral Wireframe Cages
    const cageSpecs = [
      { geo: new THREE.IcosahedronGeometry(1.18, 1), color: 0xff1e38, opacity: 0.55, rx: 0.35, ry: 0.42, rz: 0.22 },
      { geo: new THREE.OctahedronGeometry(1.62, 1), color: 0xff4518, opacity: 0.38, rx: -0.28, ry: 0.31, rz: -0.4 },
      { geo: new THREE.IcosahedronGeometry(2.05, 0), color: 0xd91c24, opacity: 0.44, rx: 0.18, ry: -0.24, rz: 0.28 },
      { geo: new THREE.TetrahedronGeometry(2.38, 1), color: 0xff6a22, opacity: 0.28, rx: -0.14, ry: -0.18, rz: -0.22 },
    ];
    for (const spec of cageSpecs) {
      const mat = new THREE.LineBasicMaterial({
        color: spec.color,
        transparent: true,
        opacity: spec.opacity,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const mesh = new THREE.LineSegments(new THREE.WireframeGeometry(spec.geo), mat);
      matrixGroup.add(mesh);
      wireCages.push({ mesh, mat, baseOpacity: spec.opacity, rx: spec.rx, ry: spec.ry, rz: spec.rz });
    }

    // 4. 3D Neural Synapse Web
    const web = buildNeuralWeb(110);
    neuralLines = web.lines;
    neuralNodes = web.nodes;
    matrixGroup.add(neuralLines);
    matrixGroup.add(neuralNodes);

    // 5. Floating Holographic Data Shards
    dataShards = buildDataShards(16);
    dataShards.forEach((s) => matrixGroup.add(s.mesh));

    // 6. Jagged Energy Arcs
    filaments = buildJaggedFilaments(10);
    filaments.forEach((f) => matrixGroup.add(f.line));

    window.addEventListener("resize", () => {
      if (!container || !renderer || !camera) return;
      const nw = container.clientWidth || 640;
      const nh = container.clientHeight || 640;
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh);
    });

    animate();
  }

  function animate() {
    requestAnimationFrame(animate);
    if (document.hidden || !renderer) return;

    const dt = Math.min(clock.getDelta(), 0.05);
    const t = clock.getElapsedTime();

    const lerp = 0.18;
    smoothBands.level += (targetBands.level - smoothBands.level) * lerp;
    smoothBands.low += (targetBands.low - smoothBands.low) * lerp;
    smoothBands.mid += (targetBands.mid - smoothBands.mid) * lerp;
    smoothBands.high += (targetBands.high - smoothBands.high) * lerp;

    thinkFactor += ((mode === "thinking" ? 1 : 0) - thinkFactor) * 0.08;
    listenFactor += ((mode === "listening" ? 1 : 0) - listenFactor) * 0.1;
    speakFactor += ((mode === "speaking" ? 1 : 0) - speakFactor) * 0.14;

    const chaosBoost = 1.0 + thinkFactor * 2.8 + smoothBands.mid * 2.2 + speakFactor * 0.9 + listenFactor * 0.4;
    const activeColor = new THREE.Color(0xff1e38)
      .lerp(new THREE.Color(0xffaa22), listenFactor * 0.85)
      .lerp(new THREE.Color(0xff2068), thinkFactor * 0.65);

    coreLight.color.copy(activeColor);
    coreLight.intensity = 4.2 + smoothBands.level * 5.5 + thinkFactor * 2.2;

    if (glowSprite) {
      glowSprite.material.color.copy(activeColor);
      const gScale = 3.8 + smoothBands.level * 1.4 + listenFactor * 0.45 + thinkFactor * 0.6;
      glowSprite.scale.set(gScale, gScale, 1);
      glowSprite.material.opacity = 0.58 + smoothBands.level * 0.35 + thinkFactor * 0.18;
    }

    nucleusUniforms.uTime.value = t;
    nucleusUniforms.uLow.value = smoothBands.low;
    nucleusUniforms.uLevel.value = smoothBands.level;
    nucleusUniforms.uThink.value = thinkFactor;
    nucleusUniforms.uSpeak.value = speakFactor;
    nucleusUniforms.uListen.value = listenFactor;

    coronaUniforms.uLevel.value = smoothBands.level;
    coronaUniforms.uListen.value = listenFactor;
    coronaUniforms.uThink.value = thinkFactor;
    coronaUniforms.uSpeak.value = speakFactor;

    const nucScale = 1.0 + Math.sin(t * 2.1) * 0.03 + smoothBands.low * 0.25 + smoothBands.level * 0.12;
    nucleus.scale.set(nucScale, nucScale, nucScale);
    nucleus.rotation.y += dt * (0.4 + thinkFactor * 1.2);
    nucleus.rotation.x += dt * (0.18 + thinkFactor * 0.6);

    const corScale = 1.0 + smoothBands.level * 0.32 + listenFactor * 0.12;
    corona.scale.set(corScale, corScale, corScale);

    // Jagged wireframe cages
    for (let i = 0; i < wireCages.length; i++) {
      const c = wireCages[i];
      c.mesh.rotation.x += dt * c.rx * chaosBoost;
      c.mesh.rotation.y += dt * c.ry * chaosBoost;
      c.mesh.rotation.z += dt * c.rz * chaosBoost;
      const cs = 1.0 + smoothBands.mid * 0.12 + Math.sin(t * 3.0 + i) * 0.025;
      c.mesh.scale.set(cs, cs, cs);
      c.mat.opacity = Math.min(0.95, c.baseOpacity + smoothBands.high * 0.38 + thinkFactor * 0.22);
      if (listenFactor > 0.05) {
        c.mat.color.copy(activeColor);
      }
    }

    // Neural synapse web
    if (neuralLines && neuralNodes) {
      neuralLines.rotation.y += dt * 0.16 * chaosBoost;
      neuralLines.rotation.x -= dt * 0.09 * chaosBoost;
      neuralNodes.rotation.copy(neuralLines.rotation);
      neuralLines.material.opacity = 0.28 + smoothBands.high * 0.55 + thinkFactor * 0.25;
      neuralNodes.material.opacity = 0.55 + smoothBands.level * 0.45;
      const ns = 1.0 + smoothBands.low * 0.1;
      neuralLines.scale.set(ns, ns, ns);
      neuralNodes.scale.set(ns, ns, ns);
    }

    // Floating holographic data shards
    for (const s of dataShards) {
      const a = s.angle + t * s.speed * (0.6 + thinkFactor * 1.4);
      const r = s.baseR + Math.sin(t * 2.0 + s.bobPhase) * 0.08 + smoothBands.mid * 0.18;
      s.mesh.position.x = Math.cos(a) * r;
      s.mesh.position.z = Math.sin(a) * r * 0.7;
      s.mesh.position.y = Math.sin(a * 1.5 + s.bobPhase) * r * 0.6;
      s.mesh.rotation.y += dt * 0.8 * (1 + thinkFactor);
      s.mesh.rotation.x += dt * 0.5;
      s.mat.opacity = 0.28 + smoothBands.high * 0.55 + thinkFactor * 0.25;
    }

    // Jagged lightning filaments
    for (const f of filaments) {
      f.line.rotation.y += dt * f.speed * (1.0 + smoothBands.high * 3.2 + thinkFactor * 1.8);
      f.line.rotation.x += dt * f.speed * 0.55;
      f.mat.opacity = 0.25 + smoothBands.high * 0.7 + thinkFactor * 0.25;
      const fs = 1.0 + smoothBands.high * 0.18;
      f.line.scale.set(fs, fs, fs);
    }

    renderer.render(scene, camera);
  }

  function setState(newMode, audioData) {
    mode = newMode || "idle";
    if (typeof audioData === "number") {
      targetBands = { level: audioData, low: audioData, mid: audioData, high: audioData };
    } else if (audioData && typeof audioData === "object") {
      targetBands = {
        level: Math.max(0, Math.min(1, Number(audioData.level) || 0)),
        low: Math.max(0, Math.min(1, Number(audioData.low) || 0)),
        mid: Math.max(0, Math.min(1, Number(audioData.mid) || 0)),
        high: Math.max(0, Math.min(1, Number(audioData.high) || 0)),
      };
    } else {
      targetBands = { level: 0, low: 0, mid: 0, high: 0 };
    }
  }

  window.UltronCore = { init, setState };
})();
