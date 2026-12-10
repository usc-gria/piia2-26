const elemento = id => document.getElementById(id);
const pila = elemento("pila");
const nucleo = elemento("nucleo");
const anterior = elemento("anterior");
const siguiente = elemento("siguiente");
const formato = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 });
const config = { responsive: true, displaylogo: false, scrollZoom: true };
const colores = { microsam: "#d6453d", cellpose: "#418ff7" };
const series = window.catalogo;
let ultimaSolicitud = 0;
let scriptPendiente;
let casoVisible;
let serieVisible;
const NOMBRES = { propuesta: "Sin refinar", "f0.3": "Refinado 0,3", "f0.4": "Refinado 0,4", "f0.5": "Refinado 0,5" };
const variante = () => document.querySelector("input[name=variante]:checked").value;

function opciones(selector, nombres) {
  selector.replaceChildren(...nombres.map((nombre, i) => new Option(nombre, i)));
}

function malla(datos, nombre, color, opacidad) {
  return {
    ...datos, type: "mesh3d", name: nombre, color, opacity: opacidad,
    showlegend: true, flatshading: true,
    lighting: { ambient: 0.62, diffuse: 0.78, specular: 0.1, roughness: 0.9 },
    hovertemplate: "X %{x:.2f} µm · Y %{y:.2f} µm · Z %{z:.2f} µm<extra>" + nombre + "</extra>"
  };
}

function mostrarCorte(plano, indice) {
  const fotos = casoVisible.cortes[plano];
  const posiciones = plano === "xy" ? casoVisible.planos_z : casoVisible.filas_y;
  const bordes = casoVisible.bordes[plano];
  elemento(plano).src = fotos[indice];
  elemento(plano + "-microsam").src = bordes.microsam[indice];
  elemento(plano + "-microsam").hidden = !elemento("ver-microsam").checked;
  const capa = bordes[variante()];
  elemento(plano + "-cellpose").hidden = !capa;
  if (capa) elemento(plano + "-cellpose").src = capa[indice];
  elemento(plano + "-valor").textContent = (plano === "xy" ? "Z " : "Y ") + formato.format(posiciones[indice]) + " µm";
}

function prepararControl(plano, posicion) {
  const deslizador = elemento(plano + "-control");
  deslizador.min = 0;
  deslizador.max = casoVisible.cortes[plano].length - 1;
  deslizador.value = posicion;
  mostrarCorte(plano, posicion);
}

function mostrar(datos, serie) {
  casoVisible = datos;
  serieVisible = serie;
  const hayCellpose = datos.cellpose !== null;
  const hdf = serie === "30-um";
  pintarVariante(true);
  prepararControl("xy", datos.centro_z);
  prepararControl("xz", datos.centro_y);
}

function pintarVariante(nuevo = false) {
  const datos = casoVisible;
  const v = datos.variantes[variante()];
  const verMicrosam = elemento("ver-microsam").checked;
  elemento("nombre-cp").textContent = NOMBRES[variante()];
  elemento("volumen-um").textContent = formato.format(datos.volumen_microsam) + " µm³";
  elemento("volumen-cp").textContent = v ? formato.format(v.volumen) + " µm³" : "—";
  const filas = [["μSAM", datos.volumen_microsam, datos.extension_microsam, "", "microsam"]];
  for (const [clave, nombre] of Object.entries(NOMBRES)) {
    const w = datos.variantes[clave];
    if (!w) continue;
    const r = w.volumen / datos.volumen_microsam;
    filas.push([nombre, w.volumen, w.extension_z, (r >= 1 ? "+" : "") + formato.format(100 * (r - 1)) + " %", clave]);
  }
  elemento("tabla").replaceChildren(...filas.map(([n, vol, ext, rel, clave]) => {
    const tr = document.createElement("tr");
    if (clave === variante()) tr.className = "activa";
    for (const x of [n, formato.format(vol), ext == null ? "—" : formato.format(ext), rel]) {
      const td = document.createElement("td"); td.textContent = x; tr.append(td);
    }
    return tr;
  }));
  const f5 = datos.variantes["f0.5"];
  const superficies = [];
  if (verMicrosam) superficies.push(malla(datos.microsam, "μSAM", colores.microsam, 0.38));
  if (v && v.malla) superficies.push(malla(v.malla, NOMBRES[variante()], colores.cellpose, 0.93));
  const capa = { height: 410, margin: { l: 0, r: 0, t: 10, b: 10 },
    legend: { orientation: "h", x: 0, y: 1.03 }, uirevision: nuevo ? Math.random() : "mantener",
    scene: { aspectmode: "data", xaxis: { title: { text: "X (µm)" } }, yaxis: { title: { text: "Y (µm)" } },
      zaxis: { title: { text: "Z (µm)" } }, camera: { eye: { x: 1.5, y: -1.65, z: 0.85 } }, uirevision: "mantener" } };
  Plotly.react("superficies", superficies, capa, config);
  const perfiles = [];
  if (verMicrosam) perfiles.push({ x: datos.planos_z, y: datos.areas_microsam, name: "μSAM", mode: "lines+markers",
    line: { color: colores.microsam }, marker: { size: 4 } });
  if (datos.variantes.propuesta && variante() !== "propuesta") perfiles.push({ x: datos.planos_z,
    y: datos.variantes.propuesta.areas, name: "Sin refinar", mode: "lines", line: { color: colores.cellpose, dash: "dot", width: 1.5 } });
  if (v) perfiles.push({ x: datos.planos_z, y: v.areas, name: NOMBRES[variante()], mode: "lines+markers",
    line: { color: colores.cellpose }, marker: { size: 4 } });
  Plotly.react("areas", perfiles, {
    height: 380, showlegend: true, legend: { orientation: "h", y: -0.25 }, margin: { l: 58, r: 14, t: 8, b: 58 },
    xaxis: { title: { text: "Z (µm)" } }, yaxis: { title: { text: "Área (µm²)" }, rangemode: "tozero" }
  }, config);
  if (!nuevo) {
    mostrarCorte("xy", Number(elemento("xy-control").value));
    mostrarCorte("xz", Number(elemento("xz-control").value));
  }
}

function cargar() {
  const i = Number(pila.value);
  const j = Number(nucleo.value);
  const carta = series[i].casos[j];
  anterior.disabled = i === 0 && j === 0;
  siguiente.disabled = i === series.length - 1 && j === series[i].casos.length - 1;
  elemento("contador").textContent = (j + 1) + " de " + series[i].casos.length + " en esta pila";
  elemento("estado").textContent = "Cargando " + carta.nombre.toLowerCase() + "…";
  const solicitud = ++ultimaSolicitud;
  if (scriptPendiente) scriptPendiente.remove();
  const script = document.createElement("script");
  script.src = carta.archivo;
  script.onload = () => {
    if (solicitud !== ultimaSolicitud) return;
    if (!window.casoActual) {
      elemento("estado").textContent = "El archivo del núcleo está vacío.";
      return;
    }
    const datos = window.casoActual;
    delete window.casoActual;
    mostrar(datos, series[i].serie);
    elemento("estado").textContent = "";
  };
  script.onerror = () => {
    if (solicitud === ultimaSolicitud) elemento("estado").textContent = "No se pudo cargar el archivo del núcleo.";
  };
  scriptPendiente = script;
  document.head.append(script);
}

function elegirPila(indice, caso = 0) {
  pila.value = indice;
  opciones(nucleo, series[indice].casos.map(c => c.nombre));
  nucleo.value = caso;
  cargar();
}

function mover(direccion) {
  const i = Number(pila.value);
  const j = Number(nucleo.value) + direccion;
  if (j >= 0 && j < series[i].casos.length) {
    nucleo.value = j;
    cargar();
  } else if (i + direccion >= 0 && i + direccion < series.length) {
    elegirPila(i + direccion, direccion > 0 ? 0 : series[i - 1].casos.length - 1);
  }
}

opciones(pila, series.map(c => c.pila));
pila.addEventListener("change", () => elegirPila(Number(pila.value)));
nucleo.addEventListener("change", cargar);
anterior.addEventListener("click", () => mover(-1));
siguiente.addEventListener("click", () => mover(1));
for (const plano of ["xy", "xz"]) {
  elemento(plano + "-control").addEventListener("input", e => mostrarCorte(plano, Number(e.target.value)));
}
for (const r of document.querySelectorAll("input[name=variante]")) r.addEventListener("change", () => pintarVariante());
elemento("ver-microsam").addEventListener("change", () => pintarVariante());
elegirPila(0);
