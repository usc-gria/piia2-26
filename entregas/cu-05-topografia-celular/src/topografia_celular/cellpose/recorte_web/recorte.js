// Recorte manual de planos Z. Las decisiones se guardan en localStorage por pila
// y se exportan a recortes.json para `python -m topografia_celular.cellpose.recorte --aplicar`.
const $ = id => document.getElementById(id);
const formato = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 1 });
const ALTO_MAX = 440;
let datos = null;      // pila cargada (window.datosPila)
let indice = 0;        // núcleo visible
let limites = null;    // { z_inicio, z_fin } del núcleo visible
let geometria = null;  // escala de dibujo del núcleo visible

const clave = pila => "recorte-z:" + pila;
function leer(pila) {
  try { return JSON.parse(localStorage.getItem(clave(pila))) || { nucleos: {} }; } catch { return { nucleos: {} }; }
}
function escribir(pila, valor) {
  try { localStorage.setItem(clave(pila), JSON.stringify(valor)); } catch { /* sin almacenamiento: solo en memoria */ }
}
let memoria = {};
function estadoPila() { return memoria[datos.pila] || (memoria[datos.pila] = leer(datos.pila)); }
function guardarDecision(id, decision) {
  const e = estadoPila();
  e.refinado = datos.refinado; e.sha256_refinado = datos.sha256_refinado; e.variante = datos.variante;
  if (decision) e.nucleos[id] = decision; else delete e.nucleos[id];
  escribir(datos.pila, e);
}

function cargarPila(i) {
  const carta = window.catalogo[i];
  const script = document.createElement("script");
  script.src = carta.archivo;
  script.onload = () => {
    datos = window.datosPila; delete window.datosPila;
    const e = estadoPila();
    const primero = datos.nucleos.findIndex(n => !e.nucleos[n.id]);
    mostrar(primero >= 0 ? primero : 0);
  };
  document.head.append(script);
}

function lista() {
  const e = estadoPila();
  const hechos = datos.nucleos.filter(n => e.nucleos[n.id]).length;
  $("progreso").textContent = `${hechos} de ${datos.nucleos.length} revisados`;
  $("lista").replaceChildren(...datos.nucleos.map((n, i) => {
    const b = document.createElement("button");
    b.type = "button"; if (i === indice) b.className = "activo";
    const d = e.nucleos[n.id];
    const estado = d ? d.estado : (n.analisis === "revisar" ? "revisar" : "pendiente");
    b.innerHTML = `<span>Núcleo ${n.id}</span><span class="chip ${estado}">${estado}</span>`;
    b.onclick = () => mostrar(i);
    return b;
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
  let pendientes = 4;
  for (const v of ["xz", "yz", "xy"]) {
    const [gris, mascara] = $(v).querySelectorAll("img");
    const listo = () => { anchos[v] = gris.naturalWidth; anchos[v + "_alto"] = gris.naturalHeight; if (--pendientes === 0) maquetar(); };
    mascara.src = n[v + "_mascara"];
    // Al volver a mostrar el mismo núcleo la imagen ya está cargada y no se dispara `load`.
    if (gris.src === n[v] && gris.complete) { gris.onload = null; listo(); }
    else { gris.onload = listo; gris.src = n[v]; }
  }
  pendientes--;  // el perfil no tiene imagen
  function maquetar() {
    const escala = Math.min(6, ALTO_MAX / (filas * aspecto), 360 / Math.max(anchos.xz, anchos.yz));
    geometria = { filas, alto: aspecto * escala, z_alto: n.z_ventana[1] };
    preparar($("xz"), anchos.xz, filas, aspecto, escala);
    preparar($("yz"), anchos.yz, filas, aspecto, escala);
    preparar($("perfil"), 120 / escala, filas, aspecto, escala);
    const escalaXY = Math.min(4, 200 / Math.max(anchos.xy, anchos.xy_alto));
    $("xy").style.width = Math.round(anchos.xy * escalaXY) + "px";
    $("xy").style.height = Math.round(anchos.xy_alto * escalaXY) + "px";
    dibujar();
  }
  $("titulo").textContent = `Núcleo ${n.id}`;
  $("detalle").textContent = `${n.analisis} · ${formato.format(n.volumen_um3)} µm³ refinado` +
    (n.fwhm_z_um != null ? ` · anchura del perfil a media altura ${formato.format(n.fwhm_z_um)} µm` : "");
  $("incidencias").textContent = n.incidencias.length ? "Incidencias: " + n.incidencias.join(", ") : "";
  $("xy-titulo").textContent = `XY (plano ${n.xy_z})`;
  lista();
}

function dibujar() {
  const n = datos.nucleos[indice];
  const g = geometria;
  const y = z => (g.z_alto - z) * g.alto;            // borde superior del plano z
  $("z-inicio").value = limites.z_inicio; $("z-fin").value = limites.z_fin;
  $("z-inicio").min = $("z-fin").min = n.z_refinado[0];
  $("z-inicio").max = $("z-fin").max = n.z_refinado[1];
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
  }
}

function fijar(campo, valor) {
  const n = datos.nucleos[indice];
  valor = Math.max(n.z_refinado[0], Math.min(n.z_refinado[1], Math.round(valor)));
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
  const pendiente = datos.nucleos.findIndex((n, k) => k > indice && !e.nucleos[n.id]);
  if (pendiente >= 0) return mostrar(pendiente);
  const resto = datos.nucleos.findIndex(n => !e.nucleos[n.id]);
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
    const e = memoria[c.pila] || leer(c.pila);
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
      const actual = leer(pila);
      const unido = { ...actual, ...e, nucleos: { ...actual.nucleos, ...e.nucleos } };
      memoria[pila] = unido; escribir(pila, unido);
    }
    if (datos) mostrar(indice);
  } catch (error) { alert("No se pudo leer el archivo: " + error.message); }
  evento.target.value = "";
}

$("pila").replaceChildren(...window.catalogo.map((c, i) => new Option(`${c.pila} (${c.n})`, i)));
$("pila").onchange = e => cargarPila(Number(e.target.value));
for (const v of ["xz", "yz", "perfil"]) $(v).addEventListener("click", clic);
$("z-inicio").onchange = e => fijar("z_inicio", Number(e.target.value));
$("z-fin").onchange = e => fijar("z_fin", Number(e.target.value));
$("aceptar").onclick = aceptar; $("descartar").onclick = descartar; $("restablecer").onclick = restablecer;
$("ver-mascara").onchange = e => document.body.classList.toggle("sin-mascara", !e.target.checked);
$("descargar").onclick = descargar; $("importar").onchange = importar;
document.addEventListener("keydown", e => {
  if (!datos || e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  const mover = { ArrowUp: 1, ArrowDown: -1 }[e.key];
  if (mover) { e.preventDefault(); e.shiftKey ? fijar("z_inicio", limites.z_inicio + mover) : fijar("z_fin", limites.z_fin + mover); }
  else if (e.key === "Enter") { e.preventDefault(); aceptar(); }
  else if (e.key === "d" || e.key === "D") descartar();
  else if (e.key === "r" || e.key === "R") restablecer();
  else if (e.key === "m" || e.key === "M") { $("ver-mascara").click(); }
  else if (e.key === "ArrowRight") mostrar(indice + 1);
  else if (e.key === "ArrowLeft") mostrar(indice - 1);
});
cargarPila(0);
