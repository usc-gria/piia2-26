// Recorte manual de planos Z. Las decisiones se guardan en localStorage por pila
// y se exportan a recortes.json para `python -m topografia_celular.cellpose.recorte --aplicar`.
const $ = id => document.getElementById(id);
const formato = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 1 });
const ALTO_MAX = 440;
const NUCLEO_DEMO = 4;  // núcleo con el que se abre la demo
let datos = null;      // pila cargada (window.datosPila)
let indice = 0;        // núcleo visible
let limites = null;    // { z_inicio, z_fin } del núcleo visible
let geometria = null;  // escala de dibujo del núcleo visible
let planoXY = null;    // plano mostrado en la vista XY
const mosaico = { imagen: new Image(), contornos: new Image() };
const rango = n => n.z_origen || n.z_refinado;  // hasta dónde pueden llegar los límites

// Cada variante guarda sus decisiones aparte; la clave antigua se conserva para el refinado 0,5.
const clave = (pila, variante) => !variante || variante === "refinado-f0.50"
  ? "recorte-z:" + pila : `recorte-z:${variante}:${pila}`;
function leer(pila, variante) {
  const guardada = () => JSON.parse(JSON.stringify((window.revisionGuardada || {})[pila] || { nucleos: {} }));
  try { return JSON.parse(localStorage.getItem(clave(pila, variante))) || guardada(); } catch { return guardada(); }
}
function escribir(pila, variante, valor) {
  try { localStorage.setItem(clave(pila, variante), JSON.stringify(valor)); } catch { /* sin almacenamiento: solo en memoria */ }
}
let memoria = {};
function estadoPila() { return memoria[datos.pila] || (memoria[datos.pila] = leer(datos.pila, datos.variante)); }
function guardarDecision(id, decision) {
  const e = estadoPila();
  e.refinado = datos.refinado; e.sha256_refinado = datos.sha256_refinado; e.variante = datos.variante;
  if (decision) e.nucleos[id] = decision; else delete e.nucleos[id];
  escribir(datos.pila, datos.variante, e);
}

function cargarPila(i) {
  const carta = window.catalogo[i];
  const script = document.createElement("script");
  script.src = carta.archivo;
  script.onload = () => {
    datos = window.datosPila; delete window.datosPila;
    const e = estadoPila();
    const demo = datos.nucleos.findIndex(n => n.id === NUCLEO_DEMO);
    const primero = demo >= 0 ? demo : datos.nucleos.findIndex(n => visible(n) && !e.nucleos[n.id]);
    mostrar(primero >= 0 ? primero : 0);
  };
  document.head.append(script);
}

// Los núcleos con incidencias se marcan como dudosos; «Solo dudosos» limita la lista y la navegación a ellos.
const dudoso = n => n.analisis === "revisar";
const visible = n => !$("solo-dudosos").checked || dudoso(n);
function lista() {
  const e = estadoPila();
  const hechos = datos.nucleos.filter(n => e.nucleos[n.id]).length;
  const dudosos = datos.nucleos.filter(dudoso);
  $("progreso").textContent = `${hechos} de ${datos.nucleos.length} revisados · ` +
    `${dudosos.filter(n => e.nucleos[n.id]).length} de ${dudosos.length} dudosos`;
  $("lista").replaceChildren(...datos.nucleos.flatMap((n, i) => {
    if (!visible(n)) return [];
    const b = document.createElement("button");
    b.type = "button"; if (i === indice) b.className = "activo";
    const d = e.nucleos[n.id];
    const estado = d ? d.estado : (dudoso(n) ? "revisar" : "pendiente");
    b.innerHTML = `<span>${dudoso(n) ? "⚠ " : ""}Núcleo ${n.id}</span><span class="chip ${estado}">${estado}</span>`;
    if (dudoso(n)) b.title = "Dudoso: " + n.incidencias.join(", ");
    b.onclick = () => mostrar(i);
    return [b];
  }));
  const activo = $("lista").querySelector(".activo");
  if (activo) activo.scrollIntoView({ block: "nearest" });
}

function preparar(lienzo, ancho, filas, aspecto, escala) {
  lienzo.style.width = Math.round(ancho * escala) + "px";
  lienzo.style.height = Math.round(filas * aspecto * escala) + "px";
  const canvas = lienzo.querySelector("canvas");
  if (canvas) { canvas.width = Math.round(ancho * escala); canvas.height = Math.round(filas * aspecto * escala); }
}

function mostrar(i) {
  indice = Math.max(0, Math.min(datos.nucleos.length - 1, i));
  const n = datos.nucleos[indice];
  const d = estadoPila().nucleos[n.id];
  limites = d && d.estado === "ajustado" ? { z_inicio: d.z_inicio, z_fin: d.z_fin }
                                         : { z_inicio: n.z_refinado[0], z_fin: n.z_refinado[1] };
  const [dz, dy] = datos.espaciado_um_zyx;
  const filas = n.z_ventana[1] - n.z_ventana[0] + 1;
  const aspecto = dz / dy;
  const anchos = {};
  // Antes del bucle: con imágenes en caché, `maquetar` se ejecuta dentro de él.
  planoXY = n.xy_z;
  const m = n.planos_xy;
  mosaico.imagen.onload = mosaico.contornos.onload = () => dibujarXY();
  mosaico.imagen.src = m.imagen; mosaico.contornos.src = m.contornos;
  $("plano-xy").min = n.z_ventana[0]; $("plano-xy").max = n.z_ventana[1]; $("plano-xy").value = planoXY;
  let pendientes = 2;
  for (const v of ["xz", "yz"]) {
    const [gris, mascara] = $(v).querySelectorAll("img");
    const listo = () => { anchos[v] = gris.naturalWidth; anchos[v + "_alto"] = gris.naturalHeight; if (--pendientes === 0) maquetar(); };
    mascara.src = n[v + "_mascara"];
    // Al volver a mostrar el mismo núcleo la imagen ya está cargada y no se dispara `load`.
    if (gris.src === n[v] && gris.complete) { gris.onload = null; listo(); }
    else { gris.onload = listo; gris.src = n[v]; }
  }
  function maquetar() {
    const escala = Math.min(6, ALTO_MAX / (filas * aspecto), 360 / Math.max(anchos.xz, anchos.yz));
    geometria = { filas, alto: aspecto * escala, z_alto: n.z_ventana[1] };
    preparar($("xz"), anchos.xz, filas, aspecto, escala);
    preparar($("yz"), anchos.yz, filas, aspecto, escala);
    preparar($("perfil"), 120 / escala, filas, aspecto, escala);
    const anchoFila = $("xz").closest(".vistas").getBoundingClientRect().width;
    const escalaXY = Math.min(6, anchoFila / m.ancho, 320 / m.alto);
    const lienzoXY = $("xy"), canvasXY = lienzoXY.querySelector("canvas");
    lienzoXY.style.width = Math.round(m.ancho * escalaXY) + "px";
    lienzoXY.style.height = Math.round(m.alto * escalaXY) + "px";
    canvasXY.width = Math.round(m.ancho * escalaXY); canvasXY.height = Math.round(m.alto * escalaXY);
    ajustar3D();
    dibujar();
  }
  $("titulo").textContent = `Núcleo ${n.id}`;
  $("detalle").textContent = `${n.analisis} · ${formato.format(n.volumen_um3)} µm³ refinado` +
    (n.fwhm_z_um != null ? ` · anchura del perfil a media altura ${formato.format(n.fwhm_z_um)} µm` : "");
  $("incidencias").textContent = (n.incidencias.length ? "Incidencias: " + n.incidencias.join(", ") : "") +
    (n.cromatina ? `${n.incidencias.length ? " · " : ""}Cromatina en foco: planos ${n.cromatina.z_cromatina[0]}–${n.cromatina.z_cromatina[1]} (${n.cromatina.n_manchas} manchas)` : "");

  const c = n.casquetes;
  $("casquetes").textContent = c ? `Casquetes quitados: ${c.planos_abajo} abajo y ${c.planos_arriba} arriba ` +
    `(${formato.format(c.cambio_volumen_porcentaje)} % de volumen)` +
    (n.salto_lateral_max_um != null ? ` · salto lateral máximo ${formato.format(n.salto_lateral_max_um)} µm` : "") : "";
  vista3d.preparar(n);
  lista();
}

// El lienzo 3D toma el tamaño de su hueco (alto de la columna izquierda, ancho restante).
function ajustar3D() {
  const caja = $("vista3d"), canvas = caja.querySelector("canvas");
  const w = Math.round(caja.clientWidth), h = Math.round(caja.clientHeight);
  if (!w || !h || !datos) return;
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  vista3d.preparar(datos.nucleos[indice]);
}
addEventListener("resize", ajustar3D);

function dibujarXY() {
  const n = datos.nucleos[indice], m = n.planos_xy;
  const canvas = $("xy").querySelector("canvas"), g = canvas.getContext("2d");
  if (!m || !canvas.width || !mosaico.imagen.complete) return;
  const k = planoXY - n.z_ventana[0];
  const sx = (k % m.columnas) * m.ancho, sy = Math.floor(k / m.columnas) * m.alto;
  g.imageSmoothingEnabled = false;
  g.clearRect(0, 0, canvas.width, canvas.height);
  g.drawImage(mosaico.imagen, sx, sy, m.ancho, m.alto, 0, 0, canvas.width, canvas.height);
  if ($("ver-mascara").checked && mosaico.contornos.complete)
    g.drawImage(mosaico.contornos, sx, sy, m.ancho, m.alto, 0, 0, canvas.width, canvas.height);
  const dentro = limites && planoXY >= limites.z_inicio && planoXY <= limites.z_fin;
  $("xy-titulo").textContent = `XY · plano ${planoXY} · ${dentro ? "se conserva" : "fuera de los límites"}`;
  $("plano-xy").value = planoXY;
}
function verPlano(z) {
  const n = datos.nucleos[indice];
  const nuevo = Math.max(n.z_ventana[0], Math.min(n.z_ventana[1], Math.round(z)));
  if (nuevo === planoXY) return;
  planoXY = nuevo; dibujar();
}

function dibujar() {
  const n = datos.nucleos[indice];
  vista3d.dibujar();
  dibujarXY();
  const g = geometria;
  const y = z => (g.z_alto - z) * g.alto;            // borde superior del plano z
  $("z-inicio").value = limites.z_inicio; $("z-fin").value = limites.z_fin;
  $("z-inicio").min = $("z-fin").min = rango(n)[0];
  $("z-inicio").max = $("z-fin").max = rango(n)[1];
  const dz = datos.espaciado_um_zyx[0];
  $("grosor").textContent = `${limites.z_fin - limites.z_inicio + 1} planos · ${formato.format((limites.z_fin - limites.z_inicio + 1) * dz)} µm`;
  for (const v of ["xz", "yz", "perfil"]) {
    const c = $(v).querySelector("canvas"); const ctx = c.getContext("2d");
    ctx.clearRect(0, 0, c.width, c.height);
    if (v === "perfil") {
      const p = n.perfil; const max = Math.max(...p), min = Math.min(...p);
      ctx.strokeStyle = "#222"; ctx.lineWidth = 1.5; ctx.beginPath();
      p.forEach((val, k) => {
        const z = n.z_ventana[0] + k; const yy = y(z) + g.alto / 2;
        const xx = 6 + (c.width - 12) * (val - min) / Math.max(max - min, 1e-9);
        k ? ctx.lineTo(xx, yy) : ctx.moveTo(xx, yy);
      });
      ctx.stroke();
      if (n.cromatina) {   // manchas de cromatina en su plano de foco: morado, a la izquierda
        ctx.fillStyle = "#9b30d9";
        const [a, b] = n.cromatina.z_cromatina;
        ctx.fillRect(1, y(b), 3, y(a - 1) - y(b));
        for (const z of n.cromatina.planos_manchas) {
          ctx.beginPath(); ctx.arc(10, y(z) + g.alto / 2, 2.5, 0, 2 * Math.PI); ctx.fill();
        }
      }
      ctx.strokeStyle = "#999"; ctx.setLineDash([3, 3]);
      const mitad = 6 + (c.width - 12) * 0.5; ctx.beginPath(); ctx.moveTo(mitad, 0); ctx.lineTo(mitad, c.height); ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.fillStyle = "rgba(0,0,0,0.45)";
    ctx.fillRect(0, 0, c.width, y(limites.z_fin));
    ctx.fillRect(0, y(limites.z_inicio - 1), c.width, c.height - y(limites.z_inicio - 1));
    ctx.strokeStyle = "#e3a008"; ctx.lineWidth = 2;
    for (const yy of [y(limites.z_fin), y(limites.z_inicio - 1)]) {
      ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(c.width, yy); ctx.stroke();
    }
    if (planoXY != null) {   // plano que se ve en XY
      const yy = y(planoXY) + g.alto / 2;
      ctx.strokeStyle = "rgba(255,255,255,.85)"; ctx.lineWidth = 1; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(c.width, yy); ctx.stroke(); ctx.setLineDash([]);
    }
  }
}

function fijar(campo, valor) {
  const n = datos.nucleos[indice];
  valor = Math.max(rango(n)[0], Math.min(rango(n)[1], Math.round(valor)));
  if (campo === "z_inicio") limites.z_inicio = Math.min(valor, limites.z_fin);
  else limites.z_fin = Math.max(valor, limites.z_inicio);
  dibujar();
}

function clic(evento) {
  const caja = evento.currentTarget.getBoundingClientRect();
  const z = geometria.z_alto - Math.floor((evento.clientY - caja.top) / geometria.alto);
  const cerca = Math.abs(z - limites.z_fin) <= Math.abs(z - limites.z_inicio) ? "z_fin" : "z_inicio";
  fijar(cerca, z);
}

// Tras decidir, ir al siguiente pendiente de la pila; si no queda ninguno, a la siguiente pila.
function siguiente() {
  const e = estadoPila();
  const pendiente = datos.nucleos.findIndex((n, k) => k > indice && visible(n) && !e.nucleos[n.id]);
  if (pendiente >= 0) return mostrar(pendiente);
  const resto = datos.nucleos.findIndex(n => visible(n) && !e.nucleos[n.id]);
  if (resto >= 0) return mostrar(resto);
  const actual = Number($("pila").value);
  if (actual < window.catalogo.length - 1) {
    aviso(`${datos.pila}: pila terminada. Pasando a ${window.catalogo[actual + 1].pila}…`);
    $("pila").value = actual + 1;
    cargarPila(actual + 1);
  } else {
    lista();
    aviso("Has revisado todas las pilas. Pulsa «Descargar recortes.json».");
  }
}
function aviso(texto) {
  $("aviso").textContent = texto;
  $("aviso").hidden = false;
  clearTimeout(aviso.temporizador);
  aviso.temporizador = setTimeout(() => { $("aviso").hidden = true; }, 6000);
}
function aceptar() {
  guardarDecision(datos.nucleos[indice].id, { estado: "ajustado", ...limites });
  siguiente();
}
function descartar() {
  guardarDecision(datos.nucleos[indice].id, { estado: "descartado" });
  siguiente();
}
function restablecer() {
  guardarDecision(datos.nucleos[indice].id, null);
  mostrar(indice);
}

function descargar() {
  const pilas = {};
  for (const c of window.catalogo) {
    const e = memoria[c.pila] || leer(c.pila, c.variante);
    if (e.refinado && Object.keys(e.nucleos).length) pilas[c.pila] = e;
  }
  const contenido = { version: 1, fecha: new Date().toISOString(), pilas };
  const url = URL.createObjectURL(new Blob([JSON.stringify(contenido, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: "recortes.json" });
  a.click(); URL.revokeObjectURL(url);
}

async function importar(evento) {
  const archivo = evento.target.files[0]; if (!archivo) return;
  try {
    const contenido = JSON.parse(await archivo.text());
    for (const [pila, e] of Object.entries(contenido.pilas || {})) {
      const actual = leer(pila, e.variante);
      const unido = { ...actual, ...e, nucleos: { ...actual.nucleos, ...e.nucleos } };
      memoria[pila] = unido; escribir(pila, e.variante, unido);
    }
    if (datos) mostrar(indice);
  } catch (error) { alert("No se pudo leer el archivo: " + error.message); }
  evento.target.value = "";
}

// Vista 3D: borde de la máscara en µm, proyección ortográfica que se gira arrastrando.
// Azul: se conserva; gris: fuera de los límites marcados; naranja: casquete ya quitado.
const vista3d = (() => {
  const canvas = $("vista3d").querySelector("canvas");
  let puntos = [], giro = { a: 0.6, b: -0.5 }, arrastre = null, nucleo = null;
  function preparar(n) {
    nucleo = n;
    const [dz, dy, dx] = datos.espaciado_um_zyx;
    const crudos = [...n.superficie.map(p => [...p, 0]), ...n.casquetes_quitados.map(p => [...p, 1])];
    if (!crudos.length) { puntos = []; dibujar(); return; }
    const media = [0, 1, 2].map(k => crudos.reduce((s, p) => s + p[k], 0) / crudos.length);
    // x, y y z en µm, centrados; z hacia arriba en la pantalla.
    puntos = crudos.map(([z, y, x, quitado]) => ({
      x: (x - media[2]) * dx, y: (y - media[1]) * dy, z: (z - media[0]) * dz,
      plano: n.z_ventana[0] + z, quitado }));
    const radio = Math.max(...puntos.map(p => Math.hypot(p.x, p.y, p.z)), 1);
    canvas.dataset.escala = (Math.min(canvas.width, canvas.height) / 2 - 8) / radio;
    dibujar();
  }
  function dibujar() {
    const g = canvas.getContext("2d");
    g.fillStyle = "#111"; g.fillRect(0, 0, canvas.width, canvas.height);
    if (!puntos.length || !limites) return;
    const escala = Number(canvas.dataset.escala), ca = Math.cos(giro.a), sa = Math.sin(giro.a);
    const cb = Math.cos(giro.b), sb = Math.sin(giro.b);
    const proyectados = puntos.map(p => {
      const x1 = p.x * ca - p.y * sa, y1 = p.x * sa + p.y * ca;       // giro alrededor de Z
      const z2 = p.z * cb - y1 * sb, prof = p.z * sb + y1 * cb;      // inclinación
      return { u: canvas.width / 2 + x1 * escala, v: canvas.height / 2 - z2 * escala, prof, p };
    }).sort((a, b) => b.prof - a.prof);
    const minimo = Math.min(...proyectados.map(q => q.prof)), rango = Math.max(...proyectados.map(q => q.prof)) - minimo || 1;
    for (const q of proyectados) {
      const luz = 0.45 + 0.55 * (1 - (q.prof - minimo) / rango);
      const fuera = q.p.plano < limites.z_inicio || q.p.plano > limites.z_fin;
      const [r, gr, b] = q.p.quitado ? (fuera ? [227, 160, 8] : [140, 210, 255]) : fuera ? [120, 120, 120] : [65, 143, 247];
      g.fillStyle = `rgb(${r * luz | 0},${gr * luz | 0},${b * luz | 0})`;
      g.fillRect(q.u - 1.5, q.v - 1.5, 3, 3);
    }
    g.fillStyle = "#ddd"; g.font = "12px system-ui";
    g.fillText(`Z ↑ · ${nucleo ? "núcleo " + nucleo.id : ""}`, 8, 16);
  }
  canvas.addEventListener("pointerdown", e => { arrastre = { x: e.clientX, y: e.clientY, ...giro }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", e => {
    if (!arrastre) return;
    giro.a = arrastre.a + (e.clientX - arrastre.x) * 0.01;
    giro.b = Math.max(-1.55, Math.min(1.55, arrastre.b + (e.clientY - arrastre.y) * 0.01));
    dibujar();
  });
  canvas.addEventListener("pointerup", () => { arrastre = null; });
  canvas.addEventListener("dblclick", () => { giro = { a: 0, b: 0 }; dibujar(); });  // vista lateral XZ
  return { preparar, dibujar };
})();

$("pila").replaceChildren(...window.catalogo.map((c, i) =>
  new Option(`${c.pila} (${c.n}${c.dudosos ? ", " + c.dudosos + " dudosos" : ""})`, i)));
$("solo-dudosos").onchange = () => { if (datos) { lista(); if (!visible(datos.nucleos[indice])) siguiente(); } };
$("pila").onchange = e => cargarPila(Number(e.target.value));
for (const v of ["xz", "yz", "perfil"]) {
  $(v).addEventListener("click", clic);
  $(v).addEventListener("mousemove", e => {
    if (!geometria) return;
    const caja = e.currentTarget.getBoundingClientRect();
    verPlano(geometria.z_alto - Math.floor((e.clientY - caja.top) / geometria.alto));
  });
}
$("xy").addEventListener("wheel", e => { e.preventDefault(); verPlano(planoXY + (e.deltaY < 0 ? 1 : -1)); }, { passive: false });
$("plano-xy").oninput = e => verPlano(Number(e.target.value));
$("z-inicio").onchange = e => fijar("z_inicio", Number(e.target.value));
$("z-fin").onchange = e => fijar("z_fin", Number(e.target.value));
$("aceptar").onclick = aceptar; $("descartar").onclick = descartar; $("restablecer").onclick = restablecer;
$("ver-mascara").onchange = e => { document.body.classList.toggle("sin-mascara", !e.target.checked); dibujarXY(); };
$("descargar").onclick = descargar;
document.addEventListener("keydown", e => {
  if (!datos || e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  const mover = { ArrowUp: 1, ArrowDown: -1 }[e.key];
  if (mover) { e.preventDefault(); e.shiftKey ? fijar("z_inicio", limites.z_inicio + mover) : fijar("z_fin", limites.z_fin + mover); }
  else if (e.key === "Enter") { e.preventDefault(); aceptar(); }
  else if (e.key === "d" || e.key === "D") descartar();
  else if (e.key === "r" || e.key === "R") restablecer();
  else if (e.key === "m" || e.key === "M") { $("ver-mascara").click(); }
  else if (e.key === "PageUp") { e.preventDefault(); verPlano(planoXY + 1); }
  else if (e.key === "PageDown") { e.preventDefault(); verPlano(planoXY - 1); }
  else if (e.key === "ArrowRight") mostrar(indice + 1);
  else if (e.key === "ArrowLeft") mostrar(indice - 1);
});
cargarPila(0);
