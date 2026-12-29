/* Inti — «Revisión humana» (demostración).
 *
 * Casos reales que las verificaciones automáticas mandaron a una persona
 * (src/guayaquil_resiliente/inventario/revision.py), en su estado anterior a la decisión.
 * Las decisiones viven solo en memoria: al recargar, todo vuelve a estar pendiente.
 * Todo texto de las fuentes se inserta con textContent.
 */
(function () {
  "use strict";

  const R = window.GR_REVISION;
  const $ = (id) => document.getElementById(id);
  const TIPOS = {
    dos_ubicaciones: "Dos ubicaciones en la misma fuente",
    fecha: "Fecha contradictoria",
    sin_ubicacion: "Sin ubicación automática",
    otro: "Otras dudas",
    sin_dudas: "Sin dudas",
  };
  const COLORES = ["#257de0", "#f47230", "#1b7f4b", "#8a4b00"];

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
  const enlace = (url, texto) => el("a", { href: url, rel: "noopener", target: "_blank", texto });
  const metros = (m) => (m == null ? "precisión desconocida" : m >= 1000 ? `±${(m / 1000).toLocaleString("es-EC")} km` : `±${m} m`);

  if (!R) {
    $("detalle").textContent = "Faltan los datos de la demostración (datos/revision.js).";
    return;
  }

  const decisiones = new Map(); // id del caso → texto de la decisión
  let bloqueAprobado = false;
  let filtro = "todos";
  let actual = null;

  // ------------------------------------------------------------------ mapa
  const mapa = L.map("mapa-caso", { scrollWheelZoom: false }).setView([-2.17, -79.92], 11);
  const ATRIB_OSM = '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>';
  if (location.protocol === "file:") {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Teselas © Esri — Esri, HERE, Garmin, " + ATRIB_OSM,
    }).addTo(mapa);
  } else {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: ATRIB_OSM }).addTo(mapa);
  }
  const capa = L.layerGroup().addTo(mapa);

  // ------------------------------------------------------------------ progreso
  function progreso() {
    const n = R.casos.length;
    $("progreso").replaceChildren(
      el("strong", { texto: `Decidió ${decisiones.size} de ${n} casos` }),
      ` · Aprobación en bloque: ${bloqueAprobado ? "hecha" : "pendiente"}. Nada se guarda: al recargar, todo vuelve a empezar. `,
      el("button", { type: "button", clase: "secundario", texto: "Empezar de nuevo" }),
    );
    $("progreso").querySelector("button").addEventListener("click", () => location.reload());
  }

  // ------------------------------------------------------------------ 1 · en bloque
  function pintarBloque() {
    const c = $("bloque-contenido");
    c.replaceChildren(
      el("p", { clase: "explica", texto:
        `Las verificaciones automáticas revisaron ${R.n_registros} registros: ${R.n_aprobables_en_bloque} pasaron todas y ` +
        `${R.n_para_una_persona} necesitan a una persona (abajo). Una muestra de los que pasaron, con lo que se comprobó:` }),
      el("table", { clase: "tabla" }, [
        el("thead", {}, el("tr", {}, [el("th", { texto: "Fecha" }), el("th", { texto: "Lugar" }), el("th", { texto: "Comprobado" })])),
        el("tbody", {}, R.muestra_bloque.map((m) => el("tr", {}, [
          el("td", { texto: m.fecha }), el("td", { texto: m.lugar }), el("td", { clase: "meta", texto: m.verificaciones.join(" · ") }),
        ]))),
      ]),
    );
    const boton = el("button", { type: "button", texto: `Aprobar los ${R.n_aprobables_en_bloque} en bloque` });
    const nota = el("p", { clase: "meta", role: "status" });
    boton.addEventListener("click", () => {
      bloqueAprobado = true;
      boton.disabled = true;
      nota.textContent = `Aprobados ${R.n_aprobables_en_bloque} registros (solo en esta demostración). En la herramienta real quedan marcados como revisados por una persona, con la fecha y el método de revisión.`;
      progreso();
    });
    c.append(boton, nota);
  }

  // ------------------------------------------------------------------ 2 · uno a uno
  function visibles() {
    return R.casos.filter((c) => filtro === "todos" || (filtro === "destacado" ? c.destacado : c.tipo === filtro));
  }
  function pintarFiltros() {
    const opciones = [["todos", `Todos (${R.casos.length})`]];
    const nDest = R.casos.filter((c) => c.destacado).length;
    if (nDest) opciones.push(["destacado", `Caso del README: Chongón (${nDest})`]);
    for (const [k, t] of Object.entries(TIPOS)) if (R.tipos[k] && k !== "sin_dudas") opciones.push([k, `${t} (${R.tipos[k]})`]);
    $("filtros").replaceChildren(...opciones.map(([k, t]) => {
      const b = el("button", { type: "button", clase: "filtro" + (filtro === k ? " activo" : ""), "aria-pressed": String(filtro === k), texto: t });
      b.addEventListener("click", () => {
        filtro = k;
        pintarFiltros();
        pintarLista();
        const v = visibles();
        if (v.length) seleccionar(v[0]);
      });
      return b;
    }));
  }
  function pintarLista() {
    $("lista-casos").replaceChildren(...visibles().map((c) => {
      const li = el("li", { clase: "caso" + (actual === c ? " activo" : "") + (decisiones.has(c.id) ? " hecho" : "") }, [
        el("button", { type: "button", clase: "enlace-caso" }, [
          el("span", { clase: "marca-estado", texto: decisiones.has(c.id) ? "✓" : "•" }),
          el("span", {}, [
            el("strong", { texto: c.lugar }),
            el("span", { clase: "meta", texto: ` ${c.registros[0].fecha}${c.registros.length > 1 ? ` (+${c.registros.length - 1})` : ""} · ${TIPOS[c.tipo]}` }),
          ]),
        ]),
      ]);
      li.querySelector("button").addEventListener("click", () => seleccionar(c));
      return li;
    }));
  }

  function pintarMapa(c) {
    capa.clearLayers();
    const limites = [];
    c.candidatos.forEach((p, i) => {
      const color = COLORES[i % COLORES.length];
      if (p.precision_m) L.circle([p.lat, p.lon], { radius: p.precision_m, color, weight: 1, fillOpacity: 0.08 }).addTo(capa);
      L.circleMarker([p.lat, p.lon], { radius: 8, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1 })
        .bindTooltip(p.etiqueta).addTo(capa);
      limites.push([p.lat, p.lon]);
    });
    if (limites.length === 1) mapa.setView(limites[0], 15);
    else if (limites.length > 1) mapa.fitBounds(limites, { padding: [40, 40], maxZoom: 16 });
    else mapa.setView([-2.17, -79.92], 11);
    setTimeout(() => mapa.invalidateSize(), 0);
  }

  function seleccionar(c) {
    actual = c;
    pintarLista();
    pintarMapa(c);
    const d = $("detalle");
    d.replaceChildren();
    d.appendChild(el("h3", {}, [c.lugar, " ", el("span", { clase: "etiqueta sinrev", texto: TIPOS[c.tipo] }),
      c.destacado ? el("span", { clase: "etiqueta hist", texto: "caso del README" }) : null]));
    d.appendChild(el("ul", { clase: "lista" }, c.registros.map((r) =>
      el("li", {}, [`${r.fecha} · ${r.institucion} · `, enlace(r.url, "fuente")]))));

    d.appendChild(el("h4", { texto: c.motivos.length ? "Por qué necesita a una persona" : "Pasó todas las verificaciones" }));
    if (c.motivos.length) d.appendChild(el("ul", {}, c.motivos.map((m) => el("li", { texto: m }))));
    if (c.candidatos_texto) d.appendChild(el("p", { clase: "meta", texto: c.candidatos_texto }));
    if (c.verificaciones.length) {
      d.appendChild(el("details", {}, [el("summary", { texto: `Lo que sí se comprobó (${c.verificaciones.length})` }),
        el("ul", {}, c.verificaciones.map((v) => el("li", { texto: v })))]));
    }

    if (c.candidatos.length) {
      d.appendChild(el("ul", { clase: "leyenda" }, c.candidatos.map((p, i) => el("li", {}, [
        el("span", { clase: "muestra", style: `background:${COLORES[i % COLORES.length]}` }), ` ${p.etiqueta} (${metros(p.precision_m)})`,
      ]))));
    } else {
      d.appendChild(el("p", { clase: "meta", texto: "No hay ningún punto propuesto: la fuente no permitió ubicarlo automáticamente." }));
    }
    if (c.sugerencia) {
      const cand = c.candidatos.find((p) => p.clave === c.sugerencia.opcion);
      d.appendChild(el("p", { clase: "sugerencia" }, [el("strong", { texto: "Sugerencia automática: " }),
        cand ? `usar «${cand.etiqueta}». ` : "", c.sugerencia.razon || ""]));
    }

    if (decisiones.has(c.id)) {
      d.appendChild(resultado(c));
      return;
    }
    d.appendChild(formulario(c));
  }

  function formulario(c) {
    const f = el("form", { clase: "formulario decision" });
    if (c.candidatos.length || c.tipo === "sin_ubicacion") {
      const fs = el("fieldset", {}, [el("legend", { texto: "Ubicación" })]);
      c.candidatos.forEach((p, i) => fs.appendChild(el("label", {}, [
        el("input", { type: "radio", name: "ubicacion", value: p.clave, checked: c.sugerencia ? c.sugerencia.opcion === p.clave : i === 0 }),
        el("span", { clase: "muestra", style: `background:${COLORES[i % COLORES.length]}` }), " " + p.etiqueta,
      ])));
      fs.appendChild(el("label", {}, [el("input", { type: "radio", name: "ubicacion", value: "ninguna", checked: !c.candidatos.length }),
        " Dejar sin punto (cuenta en el historial, no en el mapa)"]));
      f.appendChild(fs);
    }
    if (c.tipo === "fecha") {
      f.appendChild(el("fieldset", {}, [el("legend", { texto: "Fecha" }),
        el("label", {}, [el("input", { type: "radio", name: "fecha", value: "incierta", checked: true }), " Conservar el lugar y marcar la fecha como incierta"]),
        el("label", {}, [el("input", { type: "radio", name: "fecha", value: "fuente" }), " La fecha de la fuente es correcta"]),
      ]));
    }
    const aprobar = el("button", { type: "submit", texto: "Aprobar" });
    const descartar = el("button", { type: "button", clase: "secundario", texto: "Descartar el registro" });
    f.append(aprobar, descartar);
    f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const u = f.querySelector('input[name="ubicacion"]:checked');
      const fe = f.querySelector('input[name="fecha"]:checked');
      const partes = ["Aprobado"];
      if (u) partes.push(u.value === "ninguna" ? "sin punto" : `con «${c.candidatos.find((p) => p.clave === u.value).etiqueta}»`);
      if (fe) partes.push(fe.value === "incierta" ? "y fecha incierta" : "con la fecha de la fuente");
      decidir(c, partes.join(" "));
    });
    descartar.addEventListener("click", () => decidir(c, "Descartado"));
    return f;
  }

  function decidir(c, texto) {
    decisiones.set(c.id, texto);
    progreso();
    seleccionar(c);
  }

  function resultado(c) {
    const pendientes = visibles().filter((x) => !decisiones.has(x.id));
    const caja = el("div", { clase: "resultado-caso" }, [
      el("p", {}, [el("strong", { texto: "Su decisión: " }), decisiones.get(c.id) + "."]),
      el("p", { clase: "meta" }, [el("strong", { texto: "En el inventario real: " }), c.en_el_proyecto]),
    ]);
    const deshacer = el("button", { type: "button", clase: "secundario", texto: "Cambiar la decisión" });
    deshacer.addEventListener("click", () => { decisiones.delete(c.id); progreso(); seleccionar(c); });
    caja.appendChild(deshacer);
    if (pendientes.length) {
      const sig = el("button", { type: "button", texto: "Siguiente caso pendiente →" });
      sig.addEventListener("click", () => seleccionar(pendientes[0]));
      caja.appendChild(sig);
    } else {
      caja.appendChild(el("p", { texto: "No quedan casos pendientes en esta lista. ¡Gracias!" }));
    }
    return caja;
  }

  // ------------------------------------------------------------------ inicio
  progreso();
  pintarBloque();
  pintarFiltros();
  pintarLista();
  if (R.casos.length) seleccionar(R.casos[0]);
})();
