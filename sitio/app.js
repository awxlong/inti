/* Guayaquil Resiliente — sitio estático. Todo texto de las fuentes se inserta con textContent. */
(function () {
  "use strict";

  const D = window.GR_DATOS;
  const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const DIAS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
  const NS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------------ utilidades
  function el(etiqueta, atributos, hijos) {
    const n = document.createElement(etiqueta);
    for (const [k, v] of Object.entries(atributos || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "texto") n.textContent = v;
      else if (k === "clase") n.className = v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const h of [].concat(hijos || [])) {
      if (h === null || h === undefined) continue;
      n.appendChild(typeof h === "string" ? document.createTextNode(h) : h);
    }
    return n;
  }
  function svg(etiqueta, atributos, texto) {
    const n = document.createElementNS(NS, etiqueta);
    for (const [k, v] of Object.entries(atributos || {})) n.setAttribute(k, v);
    if (texto !== undefined) n.textContent = texto;
    return n;
  }
  const num = (x, d = 1) => (x === null || x === undefined ? "—" :
    Number(x).toLocaleString("es-EC", { minimumFractionDigits: d, maximumFractionDigits: d }));
  function fechaLarga(iso) {
    const [a, m, d] = iso.split("-").map(Number);
    const f = new Date(a, m - 1, d);
    return `${DIAS[f.getDay()]} ${d} ${MESES[m - 1]} ${a}`;
  }
  const horaDe = (iso) => iso.slice(11, 16);
  const fechaDe = (iso) => iso.slice(0, 10);
  function etiqueta(texto, clase) { return el("span", { clase: "etiqueta " + clase, texto }); }
  function enlace(url, texto) { return el("a", { href: url, rel: "noopener", target: "_blank", texto }); }

  if (!D) {
    document.querySelector("main").prepend(el("p", { clase: "aviso-borrador",
      texto: "Faltan los datos: ejecute «uv run python scripts/exportar_sitio.py»." }));
    return;
  }
  if (D.modo === "borrador") document.getElementById("aviso-borrador").hidden = false;
  document.getElementById("generado").textContent =
    `Datos generados el ${D.generado.replace("T", " ")} (v${D.version}).`;

  // ------------------------------------------------------------------ índices
  const mareaPorDia = new Map((D.mareas.diario || []).map((d) => [d.fecha, d]));
  const todos = [];
  for (const p of D.puntos) for (const r of p.registros) todos.push({ r, p });
  for (const r of D.sin_ubicacion) todos.push({ r, p: null });
  const porFecha = new Map();
  for (const x of todos) {
    if (!porFecha.has(x.r.fecha)) porFecha.set(x.r.fecha, []);
    porFecha.get(x.r.fecha).push(x);
  }
  function lluviaDelDia(fecha) {
    // Boletín diario: acumulado de 07h00 del día anterior a 07h00 del día indicado.
    return (D.lluvia.diaria || []).filter((x) => fechaDe(x.fin) === fecha || fechaDe(x.inicio) === fecha);
  }
  function textoMarea(fecha) {
    if (!D.mareas.disponible) return "Serie de mareas no disponible.";
    const m = mareaPorDia.get(fecha);
    if (!m) return `Fuera del período de mareas descargado (${D.mareas.desde} a ${D.mareas.hasta}).`;
    return `Pleamar máx. ${num(m.pleamar_max_m, 2)} m a las ${m.hora}; bajamar mín. ${num(m.bajamar_min_m, 2)} m.`;
  }

  // ------------------------------------------------------------------ mapa
  const mapa = L.map("mapa-leaflet", { scrollWheelZoom: false }).setView([-2.17, -79.92], 12);
  // Mapa base. tile.openstreetmap.org exige la cabecera Referer: desde un archivo local (file://)
  // responde «Access blocked». Abierto como archivo se usan las teselas de Esri; servido por web
  // (GitHub Pages, localhost), las de OpenStreetMap.
  const ATRIB_OSM = '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>';
  if (location.protocol === "file:") {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution: "Teselas © Esri — Esri, HERE, Garmin, " + ATRIB_OSM,
    }).addTo(mapa);
  } else {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: ATRIB_OSM }).addTo(mapa);
  }

  const capaPuntos = L.layerGroup().addTo(mapa);
  const capaResaltado = L.layerGroup().addTo(mapa);
  let anillo = null;
  const marcadores = new Map();

  function radioPx(p) { return 4 + 3 * Math.sqrt(p.n_eventos); }
  function revisado(p) { return p.registros.every((r) => r.revisado); }

  for (const p of D.puntos) {
    const m = L.circleMarker([p.lat, p.lon], {
      radius: radioPx(p),
      color: p.es_area ? "#6b4fa0" : "#0b5cad",
      weight: 2,
      dashArray: p.es_area ? "3 3" : null,
      fillOpacity: revisado(p) ? 0.55 : 0.08,
    });
    m.bindTooltip(`${p.n_eventos} día(s) con reporte${p.es_area ? " · ubicación de área" : ""}`);
    m.on("click", () => mostrarFicha(p));
    m.addTo(capaPuntos);
    marcadores.set(p.id, m);
  }

  function mostrarFicha(p) {
    if (anillo) mapa.removeLayer(anillo);
    anillo = L.circle([p.lat, p.lon], { radius: p.precision_m, color: "#333", weight: 1,
      dashArray: "4 4", fill: false, interactive: false }).addTo(mapa);
    const ficha = document.getElementById("ficha");
    ficha.replaceChildren();
    ficha.appendChild(el("h3", { texto: `Punto ${p.id}` }));
    ficha.appendChild(el("p", {}, [
      el("strong", { texto: `${p.n_eventos} día(s) con reporte` }),
      ` · ${p.n_registros} registro(s) · precisión ±${p.precision_m} m`,
      p.es_area ? " · ubicación de área (sector o vía), no de una calle concreta" : "",
    ]));
    ficha.appendChild(el("p", { clase: "meta", texto:
      "Frecuencias y umbrales por punto: pendientes hasta tener suficientes eventos (≥ 5 por punto) y validación." }));
    const lista = el("ul", { clase: "lista" });
    for (const r of p.registros) {
      lista.appendChild(el("li", {}, [
        el("strong", { texto: fechaLarga(r.fecha) }),
        r.hora ? ` ${r.hora}${r.resolucion === "hora_aproximada" ? " (aprox.)" : ""}` : " (solo fecha)",
        r.fecha_incierta ? " (fecha incierta: la fuente se contradice)" : "",
        " ", etiqueta("registro histórico", "hist"),
        r.revisado ? null : [" ", etiqueta("sin revisar", "sinrev")],
        el("br"),
        el("span", { texto: r.lugar }),
        el("br"),
        el("span", { clase: "meta", texto: `${r.institucion}${r.causa ? " · causa mencionada: " + r.causa : ""} · ` }),
        enlace(r.url, "fuente"),
        el("br"),
        el("span", { clase: "meta" }, [etiqueta("predicción de marea", "pred"), " " + textoMarea(r.fecha)]),
      ].flat()));
    }
    ficha.appendChild(lista);
    ficha.appendChild(el("p", { clase: "meta", texto:
      "Lluvia por evento: sin dato todavía (pendiente de series del INAMHI o estimación satelital)." }));
  }

  // Capas en vivo de SEGURA EP
  const contCapas = document.getElementById("controles-capas");
  const ESTILOS = {
    senaletica_amenaza_inundacion: { color: "#b35c00", nombre: "Puntos señalizados por inundación (ATM/SEGURA EP)" },
    sitios_vulnerables_marea_alta: { color: "#00727a", nombre: "Sitios vulnerables por marea alta" },
    vias_inundables: { color: "#a0143c", nombre: "Vías inundables (reportes ATM/SEGURA EP)" },
  };
  async function consultarCapa(url) {
    const entidades = [];
    for (let desplazamiento = 0; desplazamiento < 20000; desplazamiento += 2000) {
      const q = `${url}/query?where=1%3D1&outFields=*&outSR=4326&f=geojson&geometryPrecision=5` +
        `&resultOffset=${desplazamiento}&resultRecordCount=2000`;
      const r = await fetch(q);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const g = await r.json();
      entidades.push(...(g.features || []));
      if (!g.properties || !g.properties.exceededTransferLimit) break;
    }
    return { type: "FeatureCollection", features: entidades };
  }
  function popupPropiedades(props) {
    const div = el("div");
    for (const [k, v] of Object.entries(props || {})) {
      if (v === null || v === "" || /^(FID|OBJECTID|Shape|Latitud|Longitud|FolderPath)/i.test(k)) continue;
      div.appendChild(el("div", {}, [el("strong", { texto: k + ": " }), String(v)]));
    }
    return div;
  }
  for (const c of D.capas_en_vivo) {
    const estilo = ESTILOS[c.id] || { color: "#444", nombre: c.id };
    const id = "capa-" + c.id;
    const casilla = el("input", { type: "checkbox", id });
    const estado = el("span", { clase: "meta" });
    contCapas.appendChild(el("label", { for: id }, [casilla, " " + estilo.nombre + " ", estado]));
    let capa = null;
    casilla.addEventListener("change", async () => {
      if (!casilla.checked) { if (capa) mapa.removeLayer(capa); return; }
      if (capa) { capa.addTo(mapa); return; }
      estado.textContent = "(cargando…)";
      try {
        const g = await consultarCapa(c.url);
        capa = L.geoJSON(g, {
          style: { color: estilo.color, weight: 3 },
          pointToLayer: (_f, ll) => L.circleMarker(ll, { radius: 5, color: estilo.color, weight: 2, fillOpacity: 0.9 }),
          onEachFeature: (f, l) => l.bindPopup(popupPropiedades(f.properties)),
        }).addTo(mapa);
        estado.textContent = `(${g.features.length}; fuente: ${c.atribucion})`;
      } catch (e) {
        estado.textContent = "(no se pudo cargar: " + e.message + ")";
        casilla.checked = false;
      }
    });
  }

  const e = D.estadisticas;
  document.getElementById("resumen").textContent =
    `${e.n_registros} registros (${e.n_revisados} revisados), ${e.n_puntos} puntos en el mapa, ` +
    `${e.n_sin_ubicacion} registros con ubicación desconocida (no se muestran en el mapa).`;

  // ------------------------------------------------------------------ vista por día
  const selector = document.getElementById("selector-dia");
  const fechas = [...porFecha.keys()].sort().reverse();
  for (const f of fechas) {
    selector.appendChild(el("option", { value: f, texto: `${fechaLarga(f)} — ${porFecha.get(f).length} reporte(s)` }));
  }
  selector.addEventListener("change", () => mostrarDia(selector.value));

  function mostrarDia(fecha) {
    const items = [...(porFecha.get(fecha) || [])].sort((a, b) => (a.r.hora || "99").localeCompare(b.r.hora || "99"));
    const ul = document.getElementById("lista-dia");
    ul.replaceChildren();
    capaResaltado.clearLayers();
    const vistos = new Set();
    for (const { r, p } of items) {
      ul.appendChild(el("li", {}, [
        r.hora ? el("strong", { texto: r.hora + (r.resolucion === "hora_aproximada" ? " (aprox.) " : " ") }) : null,
        el("span", { texto: r.lugar }),
        p ? null : [" ", etiqueta("ubicación desconocida", "sinrev")],
        r.revisado ? null : [" ", etiqueta("sin revisar", "sinrev")],
        el("br"),
        el("span", { clase: "meta", texto: r.institucion + " · " }), enlace(r.url, "fuente"),
      ].flat()));
      if (p && !vistos.has(p.id)) {
        vistos.add(p.id);
        L.circleMarker([p.lat, p.lon], { radius: radioPx(p) + 4, color: "#d62728", weight: 3, fill: false })
          .on("click", () => mostrarFicha(p)).addTo(capaResaltado);
      }
    }
    const cont = document.getElementById("marea-dia");
    cont.replaceChildren(curvaMarea(fecha));
    const ll = lluviaDelDia(fecha);
    const contLl = document.getElementById("lluvia-dia");
    contLl.replaceChildren();
    if (!ll.length) {
      contLl.appendChild(el("p", { clase: "meta", texto:
        "Sin dato de estaciones del INAMHI para este día en los boletines archivados." }));
    } else {
      contLl.appendChild(tablaLluvia(ll));
    }
    const sat = (D.lluvia.imerg_diaria || {})[fecha];
    if (sat) {
      contLl.appendChild(el("p", {}, [
        etiqueta("estimación satelital ≈10 km", "pred"), " ",
        sat.mm === null ? "sin dato completo" : `${num(sat.mm)} mm en el día UTC (19h00 del día anterior a 19h00, hora local), media de las celdas sobre Guayaquil — IMERG ${sat.producto}.`,
      ]));
      contLl.appendChild(el("p", { clase: "meta", texto: D.lluvia.imerg_etiqueta }));
    }
  }

  function curvaMarea(fecha) {
    const ext = (D.mareas.extremos || []).filter((x) => {
      const f = fechaDe(x.t);
      return f >= desplazarDia(fecha, -1) && f <= desplazarDia(fecha, 1);
    });
    if (!ext.length) return el("p", { clase: "meta", texto: textoMarea(fecha) });
    const t0 = Date.parse(fecha + "T00:00:00-05:00"), t1 = t0 + 864e5;
    const pts = ext.map((x) => ({ t: Date.parse(x.t), m: x.m, tipo: x.tipo }));
    const W = 520, H = 180, mx = 34, my = 18;
    const X = (t) => mx + ((t - t0) / (t1 - t0)) * (W - 2 * mx);
    const Y = (m) => H - my - ((m - (-0.5)) / 6) * (H - 2 * my);
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img",
      "aria-label": `Curva de marea aproximada del ${fecha}. ${textoMarea(fecha)}` });
    let d = "";
    for (let t = t0; t <= t1; t += 6e5) {
      const i = pts.findIndex((p) => p.t > t);
      if (i <= 0) continue;
      const a = pts[i - 1], b = pts[i];
      const h = a.m + (b.m - a.m) * (1 - Math.cos(Math.PI * (t - a.t) / (b.t - a.t))) / 2;
      d += (d ? "L" : "M") + X(t).toFixed(1) + "," + Y(h).toFixed(1);
    }
    for (const m of [0, 2, 4]) {
      s.appendChild(svg("line", { x1: mx, x2: W - mx, y1: Y(m), y2: Y(m), stroke: "#d6dbe1" }));
      s.appendChild(svg("text", { x: 2, y: Y(m) + 4 }, `${m} m`));
    }
    for (const h of [0, 6, 12, 18, 24]) {
      s.appendChild(svg("text", { x: X(t0 + h * 36e5) - 10, y: H - 2 }, `${String(h).padStart(2, "0")}h`));
    }
    s.appendChild(svg("path", { d, fill: "none", stroke: "#8a4b00", "stroke-width": 2 }));
    for (const p of pts.filter((p) => p.t >= t0 && p.t <= t1)) {
      s.appendChild(svg("circle", { cx: X(p.t), cy: Y(p.m), r: 3, fill: "#8a4b00" }));
      const x = X(p.t);
      s.appendChild(svg("text", { x, y: Y(p.m) + (p.tipo === "pleamar" ? -7 : 15),
        "text-anchor": x > W - 90 ? "end" : x < 90 ? "start" : "middle" },
        `${num(p.m, 2)} m ${new Date(p.t).toLocaleTimeString("es-EC", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "America/Guayaquil" })}`));
    }
    return el("div", {}, [s, el("p", { clase: "meta", texto:
      `Curva aproximada interpolada entre pleamares y bajamares predichas por el INOCAR (${D.mareas.estacion}). Datum: ${D.mareas.datum}. Hora: ${D.mareas.zona_horaria}.` })]);
  }
  function desplazarDia(iso, n) {
    const [a, m, d] = iso.split("-").map(Number);
    const f = new Date(Date.UTC(a, m - 1, d + n));
    return f.toISOString().slice(0, 10);
  }
  function tablaLluvia(filas) {
    const t = el("table", { clase: "tabla" });
    t.appendChild(el("caption", { clase: "meta", texto:
      `Acumulado de 24 h (${filas[0].inicio.slice(0, 16).replace("T", " ")} a ${filas[0].fin.slice(0, 16).replace("T", " ")}), boletín INAMHI Guayaquil-Durán` }));
    t.appendChild(el("tr", {}, [el("th", { texto: "Estación" }), el("th", { clase: "num", texto: "mm" })]));
    for (const f of [...filas].sort((a, b) => (b.mm ?? -1) - (a.mm ?? -1))) {
      t.appendChild(el("tr", {}, [el("td", { texto: f.estacion }),
        el("td", { clase: "num", texto: f.traza ? "traza" : num(f.mm) })]));
    }
    return t;
  }
  if (fechas.length) { selector.value = fechas[0]; mostrarDia(fechas[0]); }

  // ------------------------------------------------------------------ mareas próximas
  (function () {
    const cont = document.getElementById("calendario-mareas");
    const explica = document.getElementById("mareas-explica");
    if (!D.mareas.disponible || !D.mareas.proximos.length) {
      explica.textContent = "No hay predicciones de marea publicadas para las próximas semanas en la serie descargada.";
      return;
    }
    explica.textContent = `Pleamar más alta de cada día en ${D.mareas.estacion}. Se marcan con ▲ las que ` +
      `alcanzan o superan ${num(D.mareas.umbral_m, 2)} m (${D.mareas.umbral_descripcion}). ` +
      `${D.mareas.naturaleza}; datum: ${D.mareas.datum}. Una pleamar alta por sí sola no indica anegación.`;
    const porDia = new Map();
    for (const x of D.mareas.proximos) {
      if (x.tipo !== "pleamar") continue;
      const f = fechaDe(x.t);
      if (!porDia.has(f) || porDia.get(f).m < x.m) porDia.set(f, x);
    }
    const dias = [...porDia.values()];
    const W = Math.max(560, dias.length * 18), H = 200, mx = 30, my = 26;
    const max = Math.max(...dias.map((d) => d.m), D.mareas.umbral_m) + 0.3, min = 3;
    const X = (i) => mx + i * ((W - 2 * mx) / dias.length);
    const Y = (m) => H - my - ((m - min) / (max - min)) * (H - 2 * my);
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img",
      "aria-label": "Pleamar máxima diaria de las próximas semanas", style: `max-width:${W}px` });
    dias.forEach((d, i) => {
      const alta = d.m >= D.mareas.umbral_m;
      s.appendChild(svg("rect", { x: X(i) + 2, y: Y(d.m), width: (W - 2 * mx) / dias.length - 4,
        height: H - my - Y(d.m), fill: alta ? "#8a4b00" : "#c9b08f" }));
      if (alta) s.appendChild(svg("text", { x: X(i) + 2, y: Y(d.m) - 4 }, "▲"));
      const f = fechaDe(d.t);
      if (i % 3 === 0) s.appendChild(svg("text", { x: X(i), y: H - 8 }, `${Number(f.slice(8))} ${MESES[Number(f.slice(5, 7)) - 1]}`));
    });
    s.appendChild(svg("line", { x1: mx, x2: W - mx, y1: Y(D.mareas.umbral_m), y2: Y(D.mareas.umbral_m),
      stroke: "#1d2733", "stroke-dasharray": "4 3" }));
    s.appendChild(svg("text", { x: mx, y: Y(D.mareas.umbral_m) - 4 }, `umbral ${num(D.mareas.umbral_m, 2)} m`));
    cont.appendChild(s);
    const t = el("table", { clase: "tabla" });
    t.appendChild(el("tr", {}, [el("th", { texto: "Día" }), el("th", { texto: "Hora" }), el("th", { clase: "num", texto: "Altura (m)" })]));
    for (const x of D.mareas.altas_proximas) {
      t.appendChild(el("tr", {}, [el("td", { texto: fechaLarga(fechaDe(x.t)) }), el("td", { texto: horaDe(x.t) }),
        el("td", { clase: "num", texto: num(x.m, 2) })]));
    }
    cont.appendChild(el("h3", { texto: "Pleamares ≥ umbral" }));
    cont.appendChild(D.mareas.altas_proximas.length ? t : el("p", { clase: "meta", texto: "Ninguna en el período." }));
  })();

  // ------------------------------------------------------------------ lluvia y contexto
  (function () {
    const cont = document.getElementById("lluvia-mensual");
    const mb = D.lluvia.mensual_boletin || [];
    if (mb.length) {
      const { anio, mes } = mb[0];
      const t = el("table", { clase: "tabla" });
      t.appendChild(el("caption", { clase: "meta", texto:
        `Precipitación acumulada de ${MESES[mes - 1]} ${anio} por estación — Boletín climático mensual del INAMHI (Guayaquil).` }));
      t.appendChild(el("tr", {}, [el("th", { texto: "Estación" }), el("th", { clase: "num", texto: "mm" })]));
      for (const f of [...mb].sort((a, b) => b.mm - a.mm)) {
        t.appendChild(el("tr", {}, [el("td", { texto: f.estacion }), el("td", { clase: "num", texto: num(f.mm) })]));
      }
      cont.appendChild(el("h3", { texto: "Último mes publicado" }));
      cont.appendChild(t);
    }
    const hist = D.lluvia.mensual_historica || {};
    const serie = hist.M0056 || Object.values(hist)[0];
    if (!serie) return;
    const datos = serie.datos.filter((d) => d[2] !== null);
    const c2 = document.getElementById("lluvia-historica");
    c2.appendChild(el("h3", { texto: `Serie mensual histórica: ${serie.nombre}` }));
    const a0 = datos[0][0], a1 = datos[datos.length - 1][0];
    const W = 900, H = 220, mx = 40, my = 20;
    const n = (a1 - a0 + 1) * 12;
    const max = Math.max(...datos.map((d) => d[2]));
    const X = (a, m) => mx + (((a - a0) * 12 + (m - 1)) / n) * (W - 2 * mx);
    const Y = (v) => H - my - (v / max) * (H - 2 * my);
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img",
      "aria-label": `Precipitación mensual en ${serie.nombre} de ${a0} a ${a1}; máximo ${num(max)} mm.` });
    for (const [ini, fin, txt] of [[1982.75, 1983.6, "1982-83"], [1997.75, 1998.6, "1997-98"]]) {
      if (fin < a0 || ini > a1 + 1) continue;
      const xa = X(Math.floor(ini), Math.round((ini % 1) * 12) + 1), xb = X(Math.floor(fin), Math.round((fin % 1) * 12) + 1);
      s.appendChild(svg("rect", { x: xa, y: my, width: xb - xa, height: H - 2 * my, fill: "#fff4d6" }));
      s.appendChild(svg("text", { x: xa, y: my - 4, "text-anchor": xa > W - 150 ? "end" : "start" }, `El Niño ${txt}`));
    }
    for (const d of datos) {
      s.appendChild(svg("rect", { x: X(d[0], d[1]), y: Y(d[2]), width: Math.max(1, (W - 2 * mx) / n), height: H - my - Y(d[2]), fill: "#1b7f4b" }));
    }
    for (let a = Math.ceil(a0 / 10) * 10; a <= a1; a += 10) s.appendChild(svg("text", { x: X(a, 1), y: H - 4 }, String(a)));
    s.appendChild(svg("text", { x: 2, y: Y(max) + 4 }, `${Math.round(max)} mm`));
    c2.appendChild(s);
    c2.appendChild(el("p", { clase: "meta", texto:
      `Fuente: INAMHI, «Precipitación total mensual» (datosabiertos.gob.ec), estación ${serie.nombre}. ` +
      "Los meses sin dato quedan en blanco (no se rellenan con cero). Las bandas marcan los episodios El Niño " +
      "fuertes de 1982-83 y 1997-98 como contexto, sin atribuirles meses concretos." }));
  })();

  // ------------------------------------------------------------------ cobertura
  (function () {
    const cont = document.getElementById("cobertura-datos");
    const porInst = new Map();
    for (const { r } of todos) porInst.set(r.institucion, (porInst.get(r.institucion) || 0) + 1);
    const t = el("table", { clase: "tabla" });
    t.appendChild(el("tr", {}, [el("th", { texto: "Institución que informa" }), el("th", { clase: "num", texto: "Registros" })]));
    for (const [k, v] of [...porInst].sort((a, b) => b[1] - a[1])) {
      t.appendChild(el("tr", {}, [el("td", { texto: k }), el("td", { clase: "num", texto: String(v) })]));
    }
    const t2 = el("table", { clase: "tabla" });
    t2.appendChild(el("tr", {}, [el("th", { texto: "Año" }), el("th", { clase: "num", texto: "Registros" })]));
    for (const [k, v] of Object.entries(e.por_anio)) {
      t2.appendChild(el("tr", {}, [el("td", { texto: k }), el("td", { clase: "num", texto: String(v) })]));
    }
    cont.append(
      el("p", { clase: "explica", texto:
        "Los registros de SEGURA EP/SNGR provienen sobre todo de atención a viviendas en zonas periféricas y " +
        "rurales; los de prensa (ATM, ECU 911, SEGURA EP) se concentran en avenidas visibles para cámaras y " +
        "tránsito. Ninguna fuente cubre la ciudad de forma sistemática: un lugar sin reportes no es un lugar " +
        "sin anegaciones." }),
      el("div", { clase: "rejilla-dia" }, [t, t2]),
      el("p", { clase: "meta", texto: `Descargas (solo registros revisados por una persona): ${D.descargas.n} registros — ` },
        [enlace("descargas/inventario.csv", "CSV"), " · ", enlace("descargas/inventario.geojson", "GeoJSON")]),
    );
  })();
})();
