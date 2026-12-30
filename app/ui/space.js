/* Ce qu'on voit par le pare-brise : trou noir (WebGL, demi-résolution) et étoiles.
   Images calées sur l'écran : 30/s, sur secteur comme sur batterie. Caché, le système cesse de
   demander des images ; au retour, la scène est là où l'heure la place. */
const Space = (() => {
  const canvas = document.getElementById('space');
  const sky = document.getElementById('stars');
  const gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
  const ctx = sky.getContext('2d');
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  let color = hex('#E6B47B'), target = color.slice();
  let last = performance.now(), t = last / 1000, drawn = 0, U = {};
  const stars = Array.from({ length: 120 }, () => ({ x: Math.random(), y: Math.random(), z: Math.random() * .8 + .2 }));

  function compile(type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.log(gl.getShaderInfoLog(s));
    return s;
  }
  function setup() {
    const p = gl.createProgram();
    gl.attachShader(p, compile(gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(p, compile(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(p); gl.useProgram(p);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const a = gl.getAttribLocation(p, 'aPos');
    gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
    for (const n of ['uRes', 'uTime', 'uOffset', 'uScale', 'uColor', 'uWarp', 'uPointer', 'uPulse']) U[n] = gl.getUniformLocation(p, n);
    gl.viewport(0, 0, canvas.width, canvas.height);
  }
  function size() {
    canvas.width = Math.round(innerWidth * .5); canvas.height = Math.round(innerHeight * .5);
    sky.width = innerWidth; sky.height = innerHeight;
    if (gl) gl.viewport(0, 0, canvas.width, canvas.height);
  }

  function draw() {
    const now = performance.now(), dt = Math.min((now - last) / 1000, 1);
    last = now; t = now / 1000;
    color = color.map((c, i) => c + (target[i] - c) * Math.min(1, dt * 3));
    if (gl && !gl.isContextLost()) {
      gl.uniform2f(U.uRes, canvas.width, canvas.height);
      gl.uniform1f(U.uTime, t);
      gl.uniform2f(U.uOffset, 0, .01);
      gl.uniform1f(U.uScale, .66);
      gl.uniform3fv(U.uColor, color);
      gl.uniform1f(U.uWarp, 0);
      gl.uniform2f(U.uPointer, 0, 0);
      gl.uniform1f(U.uPulse, 0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    const W = sky.width, H = sky.height;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#F5F4F0';
    for (const s of stars) {
      s.x += ((s.x - .5) * .016 + .0016) * s.z * dt; s.y += (s.y - .5) * .016 * s.z * dt;
      if (s.x < 0 || s.x > 1 || s.y < 0 || s.y > 1) { s.x = .5 + (Math.random() - .5) * .9; s.y = .5 + (Math.random() - .5) * .9; }
      if (Math.hypot((s.x - .5) * W, (s.y - .49) * H) < H * .15) continue;
      ctx.globalAlpha = .2 + .5 * s.z;
      ctx.fillRect(s.x * W, s.y * H, s.z * 1.5, s.z * 1.5);
    }
    ctx.globalAlpha = 1;
  }
  // La scène bouge lentement : 30 images/s se voient comme 60, pour moitié moins de travail.
  // L'ancien moteur (XWayland) recopie tout l'écran : il demande encore moins (?fps=12).
  const fps = Number(new URLSearchParams(location.search).get('fps')) || 30;
  // Cadence fixée par l'horloge (l'écran peut être à 60 ou 120 Hz).
  function frame(now) {
    requestAnimationFrame(frame);
    if (now - drawn < 1000 / fps - 3) return;
    drawn = now;
    draw();
  }
  // Filet de sécurité : si le système ne demande plus d'images, on en pousse une par seconde.
  setInterval(() => { if (performance.now() - drawn > 1500) draw(); }, 1000);

  if (gl) {
    canvas.addEventListener('webglcontextlost', (e) => e.preventDefault());
    canvas.addEventListener('webglcontextrestored', setup);
  } else canvas.classList.add('still');
  addEventListener('resize', size); size();
  if (gl) setup();
  draw();
  requestAnimationFrame(frame);

  return {
    gl: !!gl,
    tint(h) { target = hex(h); },
    wake: draw,
  };
})();
