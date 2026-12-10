// Zona grabada por pila. Las decisiones se guardan en localStorage y se exportan a
// zonas.json para `python -m topografia_celular.cellpose.zona --aplicar`.
// Coordenadas en µm sobre la rejilla de trabajo, puntos [y, x].
const $ = id => document.getElementById(id);
const ANCHO_MAX = 860;
const ALTO_MAX = 720;
const CLAVE = "zona-surcos";
let indice = 0;
let datos = null;      // pila cargada (window.datosPila)
let escala = 1;        // px de pantalla por µm
let enCurso = [];      // polígono que se está dibujando

function leer() {
  try { return JSON.parse(localStorage.getItem(CLAVE)) || {}; } catch { return {}; }
}
let decisiones = leer();
function guardar() {
  try { localStorage.setItem(CLAVE, JSON.stringify(decisiones)); } catch { /* solo en memoria */ }
}
// Los controles lisos parten de «todo el campo»; las pilas con surcos, sin decidir.
function decision(carta) {
  return decisiones[carta.pila] ||
    { modo: carta.condicion === "surcos" ? "pendiente" : "todo", poligonos: [], nota: "" };
}
function actual() { return decision(window.catalogo[indice]); }
function cambiar(valor) {
  decisiones[window.catalogo[indice].pila] = valor;
  guardar(); lista(); dibujar();
}

function dentro([y, x], poligono) {
  let r = false;
  for (let i = 0, j = poligono.length - 1; i < poligono.length; j = i++) {
    const [y0, x0] = poligono[i], [y1, x1] = poligono[j];
    if ((y0 > y) !== (y1 > y) && x < x0 + (y - y0) * (x1 - x0) / (y1 - y0)) r = !r;
  }
  return r;
}
function enZona(punto, d) {
  if (d.modo === "excluir" || d.modo === "pendiente") return false;
  if (d.modo === "todo") return true;
  return d.poligonos.some(p => dentro(punto, p));
}

function lista() {
  const cartas = window.catalogo;
  const hechas = cartas.filter(c => decision(c).modo !== "pendiente").length;
  $("progreso").textContent = `${hechas} de ${cartas.length} pilas con zona`;
  $("lista").replaceChildren(...cartas.map((c, i) => {
    const b = document.createElement("button");
    b.type = "button"; if (i === indice) b.className = "activo";
    const modo = decision(c).modo;
    const texto = { pendiente: "pendiente", todo: "todo", poligonos: "polígonos", excluir: "excluida" }[modo];
    b.innerHTML = `<span>${c.pila}<br><small>${c.condicion} · ${c.n} núcleos</small></span>` +
                  `<span class="chip ${modo}">${texto}</span>`;
    b.onclick = () => cargar(i);
    return b;
  }));
}

function cargar(i) {
  indice = i; enCurso = [];
  const carta = window.catalogo[i];
  const script = document.createElement("script");
  script.src = carta.archivo;
  script.onload = () => { datos = window.datosPila; delete window.datosPila; mostrar(); };
  document.head.append(script);
  lista();
}

function mostrar() {
  const [alto, ancho] = datos.campo_um_yx;
  escala = Math.min(Math.min(ANCHO_MAX, $("lienzo").parentElement.clientWidth - 24) / ancho, ALTO_MAX / alto);
  const lienzo = $("lienzo");
  lienzo.style.width = Math.round(ancho * escala) + "px";
  lienzo.style.height = Math.round(alto * escala) + "px";
  const canvas = lienzo.querySelector("canvas");
  canvas.width = Math.round(ancho * escala); canvas.height = Math.round(alto * escala);
  $("titulo").textContent = datos.pila;
  $("nota").value = actual().nota || "";
  dibujar();
}

function dibujar() {
  if (!datos) return;
  const d = actual();
  $("lienzo").querySelector("img").src = $("realzar").checked ? datos.imagen_realzada : datos.imagen;
  const canvas = $("lienzo").querySelector("canvas");
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, canvas.width, canvas.height);
  const punto = ([y, x]) => [x * escala, y * escala];
  g.lineWidth = 2;
  for (const p of d.poligonos) {
    g.beginPath(); p.forEach((v, k) => g[k ? "lineTo" : "moveTo"](...punto(v))); g.closePath();
    g.fillStyle = "rgba(65,143,247,.14)"; g.fill(); g.strokeStyle = "#418ff7"; g.stroke();
  }
  if (enCurso.length) {
    g.beginPath(); enCurso.forEach((v, k) => g[k ? "lineTo" : "moveTo"](...punto(v)));
    g.strokeStyle = "#e3a008"; g.setLineDash([6, 4]); g.stroke(); g.setLineDash([]);
    g.fillStyle = "#e3a008";
    enCurso.forEach(v => { g.beginPath(); g.arc(...punto(v), 3.5, 0, 2 * Math.PI); g.fill(); });
  }
  let n = 0;
  if ($("ver-nucleos").checked) {
    for (const nucleo of datos.nucleos) {
      const si = enZona(nucleo.yx_um, d); n += si;
      g.beginPath(); g.arc(...punto(nucleo.yx_um), 3, 0, 2 * Math.PI);
      g.fillStyle = si ? "#2ecc71" : "#e74c3c"; g.fill();
    }
  } else {
    n = datos.nucleos.filter(nucleo => enZona(nucleo.yx_um, d)).length;
  }
  const [alto, ancho] = datos.campo_um_yx;
  $("detalle").textContent = `${datos.condicion} · campo ${Math.round(ancho)} × ${Math.round(alto)} µm · ` +
    `${n} de ${datos.nucleos.length} núcleos dentro`;
  $("modo-todo").classList.toggle("activo", d.modo === "todo");
  $("modo-excluir").classList.toggle("activo", d.modo === "excluir");
}

function coordenadas(evento) {
  const caja = $("lienzo").getBoundingClientRect();
  const [alto, ancho] = datos.campo_um_yx;
  const y = Math.min(alto, Math.max(0, (evento.clientY - caja.top) / escala));
  const x = Math.min(ancho, Math.max(0, (evento.clientX - caja.left) / escala));
  return [+y.toFixed(2), +x.toFixed(2)];
}
function cerrar() {
  if (enCurso.length < 3) { avisar("Un polígono necesita al menos tres vértices."); return; }
  const d = actual();
  cambiar({ modo: "poligonos", poligonos: [...(d.modo === "poligonos" ? d.poligonos : []), enCurso], nota: d.nota || "" });
  enCurso = []; dibujar();
}

$("lienzo").addEventListener("click", e => {
  if (!datos) return;
  const p = coordenadas(e);
  const ultimo = enCurso[enCurso.length - 1];
  // El segundo clic de un doble clic cae en el mismo sitio: no añade vértice.
  if (ultimo && Math.hypot(p[0] - ultimo[0], p[1] - ultimo[1]) * escala < 4) return;
  enCurso.push(p); dibujar();
});
$("lienzo").addEventListener("dblclick", e => { e.preventDefault(); cerrar(); });
$("cerrar").onclick = cerrar;
$("borrar").onclick = () => { enCurso = []; cambiar({ ...actual(), modo: "pendiente", poligonos: [] }); };
$("modo-todo").onclick = () => { enCurso = []; cambiar({ ...actual(), modo: "todo", poligonos: [] }); };
$("modo-excluir").onclick = () => { enCurso = []; cambiar({ ...actual(), modo: "excluir", poligonos: [] }); };
$("nota").addEventListener("change", () => cambiar({ ...actual(), nota: $("nota").value }));
$("siguiente").onclick = () => { if (indice + 1 < window.catalogo.length) cargar(indice + 1); };
$("realzar").onchange = dibujar;
$("ver-nucleos").onchange = dibujar;
window.addEventListener("resize", () => datos && mostrar());
document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT") return;
  if (e.key === "Enter") { e.preventDefault(); cerrar(); }
  else if (e.key === "Backspace") { e.preventDefault(); enCurso.pop(); dibujar(); }
  else if (e.key === "Escape") { enCurso = []; dibujar(); }
});

function avisar(texto) {
  $("aviso").textContent = texto; $("aviso").hidden = false;
  clearTimeout(avisar.t); avisar.t = setTimeout(() => { $("aviso").hidden = true; }, 4000);
}

$("descargar").onclick = () => {
  const pilas = {};
  for (const c of window.catalogo) {
    const d = decision(c);
    if (d.modo !== "pendiente") pilas[c.pila] = { modo: d.modo, poligonos: d.poligonos, nota: d.nota || "" };
  }
  const faltan = window.catalogo.filter(c => decision(c).modo === "pendiente").map(c => c.pila);
  const blob = new Blob([JSON.stringify({ version: 1, fecha: new Date().toISOString(), pilas }, null, 2)],
                        { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = "zonas.json"; a.click();
  URL.revokeObjectURL(a.href);
  avisar(faltan.length ? `Descargado. Quedan sin zona: ${faltan.join(", ")}.` : "Descargado con todas las pilas.");
};
$("importar").onchange = async e => {
  const archivo = e.target.files[0]; if (!archivo) return;
  try {
    const leido = JSON.parse(await archivo.text());
    for (const [pila, d] of Object.entries(leido.pilas || {})) decisiones[pila] = d;
    guardar(); lista(); mostrar(); avisar(`Importadas ${Object.keys(leido.pilas || {}).length} pilas.`);
  } catch { avisar("No se pudo leer el archivo."); }
};

if (window.catalogo && window.catalogo.length) cargar(0);
else $("titulo").textContent = "No hay pilas preparadas.";
