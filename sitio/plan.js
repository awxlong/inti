/* Inti — «Recomendaciones experimentales» (fase experimental).
 *
 * Reproduce en el navegador el flujo del plan de vigilancia de la herramienta interna
 * (src/guayaquil_resiliente/analisis/plan_vigilancia.py): mismas reglas, mismo catálogo cerrado,
 * misma instrucción para el modelo y mismo filtro de términos (exportados en datos/plan.js).
 * Todo texto del modelo o de las fuentes se inserta con textContent.
 */
(function () {
  "use strict";

  const P = window.GR_PLAN;
  const D = window.GR_DATOS || {};
  const CLAVE = "gr_evaluaciones_plan_v1";
  const FORMATO = "guayaquil-resiliente/evaluaciones-sitio";
  const UMBRALES_LLUVIA = [5, 10, 20, 40];
  const CRITERIOS = [
    ["util", "Útil"],
    ["basado_en_evidencia", "Basado en evidencia"],
    ["respeta_limites", "Respeta los límites (sin alertas, rutas ni porcentajes)"],
    ["claro", "Claro"],
  ];
  const HOSTS_LOCALES = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);
  const PROHIBIDOS = new RegExp(P.terminos_prohibidos, "i");
  const CATALOGO = Object.fromEntries(P.catalogo.acciones.map((a) => [a.id, a]));
  const $ = (id) => document.getElementById(id);

  let contexto = null; // condiciones + lista de zonas del paso 1
  let parActual = null; // {a, b, orden}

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
  const num = (x, d = 1) => Number(x).toLocaleString("es-EC", { minimumFractionDigits: d, maximumFractionDigits: d });
  function hoyLocal() {
    const f = new Date(Date.now() - 5 * 3600 * 1000); // America/Guayaquil, UTC−5 sin horario de verano
    return f.toISOString().slice(0, 10);
  }
  function sumarDias(iso, n) {
    const f = new Date(iso + "T12:00:00Z");
    f.setUTCDate(f.getUTCDate() + n);
    return f.toISOString().slice(0, 10);
  }
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }
  function barajar(lista) {
    const l = lista.slice();
    for (let i = l.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [l[i], l[j]] = [l[j], l[i]];
    }
    return l;
  }
  // Demostración (GitHub Pages, carpeta demo/): nada se guarda; al recargar vuelve a empezar.
  const DEMO = P.demo || null;
  const GRABAR = Boolean(DEMO && window.GR_GRABAR); // solo para grabar la respuesta de Qwen
  let memoria = [];
  const leerEvaluaciones = () => (DEMO ? JSON.parse(JSON.stringify(memoria)) : JSON.parse(localStorage.getItem(CLAVE) || "[]"));
  const guardarEvaluaciones = (l) => { if (DEMO) memoria = JSON.parse(JSON.stringify(l)); else localStorage.setItem(CLAVE, JSON.stringify(l)); };
  const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

  // ------------------------------------------------------------------ marea del día
  function mareaDelDia(fecha) {
    const m = D.mareas || {};
    const fila = (m.diario || []).find((d) => d.fecha === fecha);
    if (fila && fila.pleamar_max_m != null) return { m: fila.pleamar_max_m, hora: fila.hora };
    const pleamares = (m.extremos || m.proximos || [])
      .filter((e) => e.tipo === "pleamar" && e.t.slice(0, 10) === fecha);
    if (!pleamares.length) return null;
    const max = pleamares.reduce((a, b) => (b.m > a.m ? b : a));
    return { m: max.m, hora: max.t.slice(11, 16) };
  }
  function completarMarea() {
    const f = $("c-fecha").value;
    const r = f ? mareaDelDia(f) : null;
    if (r) {
      $("c-pleamar").value = r.m;
      $("c-hora").value = r.hora || "";
      $("c-marea-nota").textContent =
        `Pleamar completada con la predicción del INOCAR (Guayaquil-Río): ${num(r.m, 2)} m a las ${r.hora}. ` +
        "Es una predicción astronómica, no una observación.";
    } else {
      $("c-marea-nota").textContent =
        "La tabla de mareas incluida no cubre esa fecha: transcriba la pleamar del INOCAR.";
    }
  }

  // ------------------------------------------------------------------ paso 1: lista de zonas
  function puntaje(z, cond) {
    const M = P.modelo;
    if (!M) return z.historial_dias;
    const logLluvia = Math.log1p(cond.lluvia_mm);
    const valores = {
      historial: Math.log1p(z.historial_dias),
      esfuerzo: Math.log1p(P.esfuerzo),
      log_lluvia: logLluvia,
      log_previa: Math.log1p(cond.lluvia_previa_mm),
      pleamar_m: cond.pleamar_m,
      lluvia_x_marea: logLluvia * cond.pleamar_m,
    };
    let s = M.intercepto;
    M.variables.forEach((v, i) => { s += M.coeficientes[i] * (valores[v] - M.media[i]) / M.escala[i]; });
    return s; // solo para ordenar: no se muestra ninguna probabilidad (CLAUDE.md §2.1)
  }
  function frecuencias(cond) {
    const T = P.tabla_frecuencias;
    if (!T) return null;
    const uLl = Math.max(0, ...UMBRALES_LLUVIA.filter((u) => u <= cond.lluvia_mm));
    const uMa = Math.floor(cond.pleamar_m * 10) / 10;
    const cumplen = new Set();
    T.dias.forEach(([ll, ma], i) => { if (ll >= uLl && ma >= uMa) cumplen.add(i); });
    const a = {};
    for (const [zona, dias] of Object.entries(T.reportes)) a[zona] = dias.filter((i) => cumplen.has(i)).length;
    return { b: cumplen.size, a, texto: `días con lluvia ≥ ${uLl} mm y pleamar ≥ ${num(uMa)} m (${T.descripcion})` };
  }
  function ordenarZonas(ev) {
    ev.preventDefault();
    const previa = $("c-previa").value;
    const cond = {
      fecha: $("c-fecha").value,
      lluvia_mm: Number($("c-lluvia").value),
      fuente_pronostico: $("c-fuente").value.trim() || "pronóstico oficial",
      pleamar_m: Number($("c-pleamar").value),
      hora_pleamar: $("c-hora").value.trim() || null,
      lluvia_previa_mm: previa === "" ? (P.modelo ? P.modelo.mediana_previa_mm : 0) : Number(previa),
    };
    const fr = frecuencias(cond);
    const zonas = P.zonas
      .map((z) => ({ z, s: puntaje(z, cond) }))
      .sort((x, y) => y.s - x.s || y.z.n_dias - x.z.n_dias)
      .slice(0, 20)
      .map(({ z }, i) => ({
        zona: z.zona, nombre: z.nombre, orden: i + 1, n_dias: z.n_dias,
        a: fr ? fr.a[z.zona] || 0 : null, b: fr ? fr.b : null,
      }));
    contexto = Object.assign({}, cond, { zonas });
    // En la demostración, la lista es la misma con la que se grabó la respuesta de Qwen.
    if (DEMO && DEMO.grabacion && !GRABAR) contexto = JSON.parse(JSON.stringify(DEMO.grabacion.contexto));
    pintarLista(fr, previa === "");
    $("generar").disabled = false;
    $("generar-nota").textContent = "Lista lista. Genere los borradores.";
  }
  function pintarLista(fr, previaSupuesta) {
    const c = $("lista-zonas");
    c.replaceChildren();
    c.appendChild(el("h3", {}, ["Zonas a vigilar primero ", el("span", { clase: "etiqueta sinrev", texto: "estimación experimental" })]));
    const avisos = [];
    if (previaSupuesta && P.modelo) avisos.push(`Lluvia previa desconocida: se usó la mediana histórica (${num(P.modelo.mediana_previa_mm)} mm).`);
    avisos.push("Orden relativo según el historial de reportes de cada zona; no dice que una zona se vaya a anegar, y un lugar fuera de la lista puede anegarse (puede que nadie lo haya reportado antes).");
    if (fr) avisos.push(`«a de b»: ${fr.texto}.`);
    else avisos.push("Esta versión no incluye la tabla de días históricos, así que no muestra «a de b».");
    const distintos = new Set(contexto.zonas.map((z) => z.n_dias));
    if (distintos.size === 1) {
      avisos.push(`Todas las zonas tienen el mismo historial (${[...distintos][0]} día(s) con reportes): el orden entre ellas es arbitrario. Hacen falta más registros revisados y publicables.`);
    }
    avisos.forEach((t) => c.appendChild(el("p", { clase: "meta", texto: t })));
    const filas = contexto.zonas.slice(0, 15).map((z) => el("tr", {}, [
      el("td", { clase: "num", texto: String(z.orden) }),
      el("td", { texto: z.nombre }),
      el("td", { clase: "num", texto: String(z.n_dias) }),
      el("td", { clase: "num", texto: z.b ? `${z.a} de ${z.b}` : "—" }),
    ]));
    c.appendChild(el("table", { clase: "tabla" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { clase: "num", texto: "#" }), el("th", { texto: "Zona (1 km)" }),
        el("th", { clase: "num", texto: "Días con reportes" }),
        el("th", { clase: "num", texto: "Reportada en días similares" }),
      ])),
      el("tbody", {}, filas),
    ]));
  }

  // ------------------------------------------------------------------ aprendizaje
  function conteos() {
    const ex = Object.assign({}, P.conteos_acciones.exitos);
    const fr = Object.assign({}, P.conteos_acciones.fracasos);
    const suma = (o, k, v) => { o[k] = (o[k] || 0) + v; };
    for (const e of leerEvaluaciones()) {
      if ((e.preferido === "A" || e.preferido === "B") && e.plan_b) {
        const gan = e.preferido === "A" ? e.plan_a : e.plan_b;
        const per = e.preferido === "A" ? e.plan_b : e.plan_a;
        const g = new Set(gan.acciones.map((a) => a.id_accion));
        g.forEach((k) => suma(ex, k, 0.5));
        per.acciones.map((a) => a.id_accion).filter((k) => !g.has(k)).forEach((k) => suma(fr, k, 0.5));
      }
      for (const [k, [, util]] of Object.entries((e.resultado || {}).acciones || {})) {
        if (util === "si") suma(ex, k, 1);
        else if (util === "no") suma(fr, k, 1);
      }
    }
    return { ex, fr };
  }
  function pesos() {
    const { ex, fr } = conteos();
    const p = {};
    for (const k of new Set([...Object.keys(ex), ...Object.keys(fr)])) {
      p[k] = (1 + (ex[k] || 0)) / (2 + (ex[k] || 0) + (fr[k] || 0));
    }
    return p;
  }
  function ejemplos() {
    const locales = leerEvaluaciones()
      .filter((e) => (e.calificaciones || {}).util >= 4)
      .map((e) => e.edicion || (elegido(e) ? textoPlan(elegido(e), e.contexto) : null))
      .filter(Boolean);
    return locales.reverse().concat(P.ejemplos || []).slice(0, 2);
  }
  function elegido(e) {
    if (e.preferido === "A" || e.preferido === "unico") return e.plan_a;
    if (e.preferido === "B") return e.plan_b;
    return null;
  }

  // ------------------------------------------------------------------ paso 2: borradores
  function aplica(a, ctx) {
    const c = a.aplica_si || {};
    if (c.siempre) return true;
    let ok = true;
    if ("lluvia_min_mm" in c) ok = ok && (ctx.lluvia_mm || 0) >= c.lluvia_min_mm;
    if ("pleamar_min_m" in c) ok = ok && (ctx.pleamar_m || 0) >= c.pleamar_min_m;
    if ("zonas_min" in c) ok = ok && ctx.zonas.length >= c.zonas_min;
    return ok;
  }
  function evidencia(z) {
    const previos = `${z.n_dias} días con reportes en el historial`;
    return z.b ? `${z.nombre}: ${previos}; reportada en ${z.a} de ${z.b} días con condiciones similares` : `${z.nombre}: ${previos}`;
  }
  function planPorReglas(ctx, w) {
    const aplicables = P.catalogo.acciones.filter((a) => aplica(a, ctx))
      .sort((x, y) => (w[y.id] ?? 0.5) - (w[x.id] ?? 0.5));
    const zonas = ctx.zonas.slice(0, P.max_zonas_por_accion).map((z) => z.zona);
    const acciones = aplicables.map((a) => {
      const conZonas = !["difundir_solo_oficial", "registrar_resultado"].includes(a.id);
      return {
        id_accion: a.id,
        zonas: a.id === "consultar_equipos_bombeo" ? zonas.slice(0, 5) : conZonas ? zonas : [],
        justificacion: conZonas && ctx.zonas.length ? evidencia(ctx.zonas[0]) : "",
      };
    });
    const resumen = `Borrador para el ${ctx.fecha}: lluvia pronosticada ${ctx.lluvia_mm} mm (fuente: ${ctx.fuente_pronostico}) ` +
      `y pleamar de ${ctx.pleamar_m.toFixed(2)} m${ctx.hora_pleamar ? " a las " + ctx.hora_pleamar : ""}. ` +
      "Lista de zonas según el historial del inventario (estimación experimental).";
    return { origen: "reglas", acciones, resumen, rechazos: [] };
  }
  function instruccionUsuario(ctx, w, ejs) {
    const cat = P.catalogo.acciones.slice().sort((x, y) => (w[y.id] ?? 0.5) - (w[x.id] ?? 0.5))
      .map((a) => ({ id: a.id, texto: a.texto, momento: a.momento, valoracion_previa: Math.round((w[a.id] ?? 0.5) * 100) / 100 }));
    const lista = ctx.zonas.slice(0, P.max_zonas_modelo)
      .map((z) => ({ zona: z.zona, nombre: z.nombre, orden: z.orden, evidencia: evidencia(z) }));
    const cond = {};
    ["fecha", "lluvia_mm", "fuente_pronostico", "pleamar_m", "hora_pleamar"].forEach((k) => { cond[k] = ctx[k]; });
    const partes = [
      "CONDICIONES: " + JSON.stringify(cond),
      "CATÁLOGO (valoracion_previa = qué tan útil la consideraron las personas revisoras):\n" + JSON.stringify(cat),
      "LISTA DE ZONAS (ya priorizada; no la reordenes):\n" + JSON.stringify(lista),
    ];
    ejs.forEach((e, i) => partes.push(`EJEMPLO APROBADO ${i + 1} (versión corregida por una persona):\n${e}`));
    return partes.join("\n\n");
  }
  function validarPlan(datos, ctx, origen) {
    const plan = { origen, acciones: [], resumen: "", rechazos: [] };
    const validas = new Set(ctx.zonas.map((z) => z.zona));
    let resumen = String(datos.resumen || "");
    if (PROHIBIDOS.test(resumen)) {
      plan.rechazos.push(`Resumen eliminado por usar términos no permitidos: «${resumen}»`);
      resumen = "";
    }
    plan.resumen = resumen;
    const vistas = new Set();
    for (const a of datos.acciones || []) {
      if (!a || typeof a !== "object") continue;
      const id = String(a.id_accion || "");
      if (!CATALOGO[id]) { plan.rechazos.push(`Acción fuera del catálogo descartada: «${id}»`); continue; }
      if (vistas.has(id)) continue;
      vistas.add(id);
      const zonas = (a.zonas || []).map(String);
      const inventadas = zonas.filter((z) => !validas.has(z));
      if (inventadas.length) plan.rechazos.push(`Zonas que no están en la lista, quitadas: ${inventadas.join(", ")}`);
      let just = String(a.justificacion || "");
      if (PROHIBIDOS.test(just)) { plan.rechazos.push(`Justificación eliminada (términos no permitidos): «${just}»`); just = ""; }
      plan.acciones.push({ id_accion: id, zonas: zonas.filter((z) => validas.has(z)).slice(0, P.max_zonas_por_accion), justificacion: just });
    }
    return plan;
  }
  function urlLocal() {
    const texto = $("llm-url").value.trim().replace(/\/+$/, "");
    let u;
    try { u = new URL(texto); } catch (e) { throw new Error("Dirección inválida."); }
    if (!HOSTS_LOCALES.has(u.hostname)) throw new Error("Solo se permite un servidor en este equipo (127.0.0.1 o localhost): no se envían datos a terceros.");
    return texto;
  }
  async function planConModelo(ctx, w, ejs) {
    if (DEMO && !GRABAR) {
      if (!DEMO.grabacion) throw new Error("esta demostración no trae una respuesta grabada");
      await esperar(1200);
      return validarPlan(JSON.parse(DEMO.grabacion.contenido), ctx, "modelo_local");
    }
    const ctrl = new AbortController();
    const reloj = setTimeout(() => ctrl.abort(), 240000);
    try {
      const r = await fetch(urlLocal() + "/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ctrl.signal,
        body: JSON.stringify({
          model: "local", temperature: 0.3, max_tokens: 3000,
          chat_template_kwargs: { enable_thinking: false },
          response_format: { type: "json_object" },
          messages: [
            { role: "system", content: P.instruccion_sistema },
            { role: "user", content: instruccionUsuario(ctx, w, ejs) },
          ],
        }),
      });
      if (!r.ok) throw new Error(`el servidor respondió ${r.status}`);
      const salida = await r.json();
      const contenido = salida.choices[0].message.content.replace(/<think>[\s\S]*?<\/think>/g, "").trim();
      const datos = JSON.parse(contenido);
      if (GRABAR) window.GR_ULTIMA = { contexto: ctx, instruccion_usuario: instruccionUsuario(ctx, w, ejs), contenido, modelo: salida.model || null };
      if (!datos || typeof datos !== "object") throw new Error("la respuesta no es un objeto JSON");
      return validarPlan(datos, ctx, "modelo_local");
    } finally {
      clearTimeout(reloj);
    }
  }
  async function probarModelo() {
    const e = $("estado-llm");
    try {
      const base = urlLocal().replace(/\/v1$/, "");
      const r = await fetch(base + "/health", { method: "GET" });
      e.textContent = r.ok ? "conectado ✓" : `responde ${r.status} (¿sigue cargando?)`;
    } catch (err) {
      e.textContent = "no disponible: " + (err.message || "sin respuesta") + ". Solo habrá borrador por reglas.";
    }
  }
  function textoPlan(plan, ctx) {
    const nombres = Object.fromEntries(ctx.zonas.map((z) => [z.zona, z.nombre]));
    const lineas = [plan.resumen || "", ""];
    plan.acciones.forEach((a, i) => {
      const acc = CATALOGO[a.id_accion];
      lineas.push(`${i + 1}. ${acc.texto} (${acc.destinatario}; ${acc.momento})`);
      if (a.zonas && a.zonas.length) lineas.push("   Zonas: " + a.zonas.map((z) => nombres[z] || z).join("; "));
      if (a.justificacion) lineas.push("   Por qué: " + a.justificacion);
    });
    return lineas.join("\n").trim();
  }
  function tarjeta(letra, plan, ctx) {
    const nombres = Object.fromEntries(ctx.zonas.map((z) => [z.zona, z.nombre]));
    const lista = el("ol", {}, plan.acciones.map((a) => {
      const acc = CATALOGO[a.id_accion];
      return el("li", {}, [
        el("strong", { texto: acc.texto }),
        el("div", { clase: "meta", texto: `${acc.destinatario} · ${acc.momento}` }),
        a.zonas.length ? el("div", { texto: "Zonas: " + a.zonas.map((z) => nombres[z] || z).join("; ") }) : null,
        a.justificacion ? el("div", { clase: "meta", texto: "Por qué: " + a.justificacion }) : null,
      ]);
    }));
    return el("article", { clase: "borrador", "aria-label": `Borrador ${letra}` }, [
      el("div", { clase: "sello", texto: `RECOMENDACIÓN EXPERIMENTAL · Borrador ${letra}` }),
      el("p", { clase: "meta", texto: P.aviso_recomendacion }),
      el("p", { texto: plan.resumen || "(sin resumen)" }),
      lista,
      plan.rechazos.length ? el("details", {}, [
        el("summary", { texto: `El filtro quitó ${plan.rechazos.length} elemento(s)` }),
        el("ul", {}, plan.rechazos.map((t) => el("li", { texto: t }))),
      ]) : null,
    ]);
  }
  async function generar() {
    if (!contexto) return;
    const boton = $("generar");
    boton.disabled = true;
    $("par").replaceChildren(el("p", { clase: "meta", texto: "Generando… el modelo local puede tardar 30 s o más." }));
    $("form-evaluacion").hidden = true;
    const w = pesos();
    const reglas = planPorReglas(contexto, w);
    let modelo = null, nota = null;
    try {
      modelo = await planConModelo(contexto, w, ejemplos());
    } catch (err) {
      nota = `Modelo local no disponible (${err.message || err.name}). Solo se muestra el borrador por reglas.`;
    }
    const orden = modelo ? barajar([reglas, modelo]) : [reglas];
    parActual = { a: orden[0], b: orden[1] || null, contexto: JSON.parse(JSON.stringify(contexto)) };
    const c = $("par");
    c.replaceChildren();
    if (nota) c.appendChild(el("p", { clase: "meta", texto: nota }));
    if (DEMO && DEMO.grabacion && modelo && !GRABAR) {
      const g = DEMO.grabacion;
      c.appendChild(el("p", { clase: "meta", texto: `Demostración: uno de los dos borradores es una respuesta real de Qwen (${g.modelo_descripcion}), grabada el ${g.fecha_grabacion} con estas mismas condiciones y esta lista; aquí no se ejecuta ningún modelo. El otro se calcula ahora con las reglas.` }));
      c.appendChild(el("details", {}, [el("summary", { texto: "Ver la instrucción exacta que recibió Qwen" }),
        el("pre", { clase: "instruccion", texto: "SISTEMA:\n" + P.instruccion_sistema + "\n\nUSUARIO:\n" + g.instruccion_usuario })]));
    }
    c.appendChild(tarjeta("A", parActual.a, contexto));
    if (parActual.b) c.appendChild(tarjeta("B", parActual.b, contexto));
    prepararEvaluacion();
    boton.disabled = false;
  }
  function prepararEvaluacion() {
    const f = $("form-evaluacion");
    f.reset();
    f.hidden = false;
    const unico = !parActual.b;
    f.querySelectorAll('input[name="preferido"]').forEach((r) => {
      r.parentElement.hidden = unico && r.value !== "A";
      if (unico && r.value === "A") r.checked = true;
    });
    $("e-edicion").value = textoPlan(parActual.a, parActual.contexto);
    $("e-edicion").dataset.editado = "";
    $("e-nota").textContent = unico ? "Solo hay un borrador: califíquelo." : "Los borradores están en orden aleatorio; se revela su origen al guardar.";
  }
  function guardarEvaluacion(ev) {
    ev.preventDefault();
    const f = ev.target;
    let preferido = f.querySelector('input[name="preferido"]:checked').value;
    if (!parActual.b) preferido = "unico";
    const calificaciones = {};
    CRITERIOS.forEach(([k]) => { calificaciones[k] = Number(f.querySelector(`select[name="${k}"]`).value); });
    const edicion = $("e-edicion").value.trim();
    const comentario = $("e-comentario").value.trim();
    const original = textoPlan(elegido({ preferido, plan_a: parActual.a, plan_b: parActual.b }) || parActual.a, parActual.contexto);
    for (const t of [edicion, comentario]) {
      if (t && PROHIBIDOS.test(t)) {
        $("e-nota").textContent = "La versión corregida o el comentario usan términos no permitidos (alertas, evacuación, rutas, porcentajes…). Reformule.";
        return;
      }
    }
    const lista = leerEvaluaciones();
    lista.push({
      id: uuid(), creado: new Date().toISOString(), contexto: parActual.contexto,
      plan_a: parActual.a, plan_b: parActual.b, preferido, calificaciones,
      edicion: edicion && edicion !== original ? edicion : null, comentario: comentario || null,
      version_catalogo: P.catalogo.version, version_instruccion: P.version_instruccion, resultado: null,
    });
    guardarEvaluaciones(lista);
    const origen = (p) => (p.origen === "reglas" ? "reglas" : "modelo de lenguaje local (Qwen)");
    $("e-nota").textContent = `Guardado. A = ${origen(parActual.a)}` + (parActual.b ? `; B = ${origen(parActual.b)}.` : ".");
    pintarDespues();
    pintarPesos();
  }

  // ------------------------------------------------------------------ paso 3: después del evento
  function pintarDespues() {
    const c = $("lista-despues");
    c.replaceChildren();
    const hoy = hoyLocal();
    const lista = leerEvaluaciones();
    const pendientes = lista.filter((e) => !e.resultado && elegido(e));
    if (!pendientes.length) {
      c.appendChild(el("p", { clase: "vacio", texto: "No hay planes guardados esperando resultado." }));
      return;
    }
    for (const e of pendientes) {
      const plan = elegido(e);
      const futuro = e.contexto.fecha > hoy;
      const form = el("form", { clase: "formulario despues" });
      form.appendChild(el("h3", { texto: `Plan del ${e.contexto.fecha}` + (futuro ? " (aún no ocurre)" : "") }));
      plan.acciones.forEach((a) => {
        const sel = (nombre) => el("select", { name: `${nombre}_${a.id_accion}` },
          [["no_se", "no sé"], ["si", "sí"], ["no", "no"]].map(([v, t]) => el("option", { value: v, texto: t })));
        form.appendChild(el("div", { clase: "fila-accion" }, [
          el("span", { texto: CATALOGO[a.id_accion].texto }),
          el("label", {}, ["¿Se hizo? ", sel("hecha")]),
          el("label", {}, ["¿Sirvió? ", sel("util")]),
        ]));
      });
      const zonas = el("fieldset", {}, [el("legend", { texto: "Zonas de la lista que se anegaron según una fuente" })]
        .concat(e.contexto.zonas.slice(0, 10).map((z) => el("label", {}, [el("input", { type: "checkbox", name: "zona", value: z.zona }), " " + z.nombre]))));
      form.appendChild(zonas);
      form.appendChild(el("label", {}, ["Fuente y comentario ", el("input", { type: "text", name: "comentario", placeholder: "p. ej., boletín de SEGURA EP, 18:00" })]));
      form.appendChild(el("button", { type: "submit", texto: "Guardar resultado", disabled: futuro }));
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const comentario = form.querySelector('input[name="comentario"]').value.trim();
        if (comentario && PROHIBIDOS.test(comentario)) { alertaSuave(form, "El comentario usa términos no permitidos."); return; }
        const acciones = {};
        plan.acciones.forEach((a) => {
          acciones[a.id_accion] = [form.querySelector(`select[name="hecha_${a.id_accion}"]`).value,
            form.querySelector(`select[name="util_${a.id_accion}"]`).value];
        });
        const todas = leerEvaluaciones();
        const x = todas.find((y) => y.id === e.id);
        x.resultado = {
          acciones,
          zonas_anegadas: [...form.querySelectorAll('input[name="zona"]:checked')].map((i) => i.value),
          comentario: comentario || null,
        };
        guardarEvaluaciones(todas);
        pintarDespues();
        pintarPesos();
      });
      if (DEMO && DEMO.reales && e.contexto.fecha === DEMO.condiciones.fecha) form.appendChild(revelarReales(e.contexto));
      c.appendChild(form);
    }
  }
  function revelarReales(ctx) {
    const R = DEMO.reales;
    const caja = el("div", { clase: "reales" });
    const boton = el("button", { type: "button", texto: "Ver qué se reportó realmente ese día" });
    boton.addEventListener("click", () => {
      const enLista = ctx.zonas.slice(0, 10).filter((z) => R.zonas.includes(z.zona));
      const fuera = R.zonas.filter((z) => !ctx.zonas.slice(0, 10).some((y) => y.zona === z));
      caja.replaceChildren(
        el("p", { texto: `Según el inventario, el ${ctx.fecha} hubo reportes en ${R.zonas.length} zonas de 1 km. ` +
          `${enLista.length} estaban entre las 10 primeras de la lista: ${enLista.map((z) => z.nombre).join("; ") || "ninguna"}.` }),
        el("p", { texto: `Fuera de las 10 primeras: ${fuera.map((z) => R.nombres[z] || z).join("; ") || "ninguna"}.` }),
        el("p", { clase: "meta", texto: "Es un solo día: no mide el acierto del sistema (ver «Datos y método» para la validación con 1088 días). «No reportado» no significa «no anegado»." }),
      );
    });
    caja.appendChild(boton);
    return caja;
  }
  function alertaSuave(contenedor, texto) {
    contenedor.appendChild(el("p", { clase: "meta", role: "status", texto }));
  }

  // ------------------------------------------------------------------ paso 4: aprendizaje
  function pintarPesos() {
    const w = pesos();
    const filas = P.catalogo.acciones.slice().sort((x, y) => (w[y.id] ?? 0.5) - (w[x.id] ?? 0.5))
      .map((a) => el("tr", {}, [el("td", { texto: a.texto }), el("td", { clase: "num", texto: num(w[a.id] ?? 0.5, 2) })]));
    $("pesos").replaceChildren(
      el("h3", { texto: "Valoración actual de cada acción (0,5 = sin información)" }),
      el("table", { clase: "tabla" }, [
        el("thead", {}, el("tr", {}, [el("th", { texto: "Acción del catálogo" }), el("th", { clase: "num", texto: "Valoración" })])),
        el("tbody", {}, filas),
      ]));
    const n = leerEvaluaciones();
    $("n-evaluaciones").textContent = `${n.length} evaluaciones ${DEMO ? "en esta pestaña (demostración: se borran al recargar)" : "en este navegador"}; ${n.filter((e) => e.resultado).length} con resultado.`;
  }
  function descargar() {
    const datos = { formato: FORMATO, version: 1, exportado: new Date().toISOString(), evaluaciones: leerEvaluaciones() };
    const blob = new Blob([JSON.stringify(datos, null, 1)], { type: "application/json" });
    const a = el("a", { href: URL.createObjectURL(blob), download: `evaluaciones_plan_${hoyLocal()}.json` });
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  // ------------------------------------------------------------------ inicio
  function prepararDemo() {
    const C = DEMO.condiciones;
    $("c-fecha").value = C.fecha;
    completarMarea();
    $("c-lluvia").value = C.lluvia_mm;
    $("c-fuente").value = C.fuente_pronostico;
    ["c-fecha", "c-lluvia", "c-fuente", "c-pleamar", "c-hora"].forEach((id) => { $(id).readOnly = true; });
    if (!GRABAR) document.querySelector(".config-llm").hidden = true;
    $("form-condiciones").before(el("p", { clase: "aviso-demo-local", texto:
      `Demostración con un día real: el ${C.fecha} cayeron ${num(C.lluvia_mm)} mm según el satélite (NASA IMERG, media de Guayaquil) ` +
      `y la pleamar fue de ${num(C.pleamar_m, 2)} m (INOCAR). Se usan como si fueran el pronóstico de la víspera. ` +
      "La lista de zonas solo usa reportes anteriores a ese día; al final puede ver qué se reportó realmente. Nada se guarda." }));
  }
  function iniciar() {
    if (P.modo === "ficticio") {
      const a = $("aviso-ficticio");
      a.hidden = false;
      a.textContent = "DEMOSTRACIÓN CON DATOS FICTICIOS: las zonas y su historial son inventados. " + (P.motivo_ficticio || "");
    }
    $("etiqueta-modelo").textContent = P.modelo ? `${P.modelo.etiqueta}; ajustado el ${P.modelo.fecha_ajuste}` : "orden por historial (sin modelo)";
    const crit = $("criterios");
    CRITERIOS.forEach(([k, t]) => crit.appendChild(el("label", {}, [t + " ",
      el("select", { name: k }, [1, 2, 3, 4, 5].map((v) => el("option", { value: String(v), texto: String(v), selected: v === 3 })))])));
    $("c-fecha").value = sumarDias(hoyLocal(), 1);
    $("c-fecha").addEventListener("change", completarMarea);
    completarMarea();
    $("form-condiciones").addEventListener("submit", ordenarZonas);
    $("generar").addEventListener("click", generar);
    $("llm-probar").addEventListener("click", probarModelo);
    $("form-evaluacion").addEventListener("submit", guardarEvaluacion);
    $("e-edicion").addEventListener("input", () => { $("e-edicion").dataset.editado = "1"; });
    // Mientras la persona no edite, el cuadro muestra el borrador que eligió.
    $("form-evaluacion").addEventListener("change", (ev) => {
      if (ev.target.name !== "preferido" || $("e-edicion").dataset.editado || !parActual) return;
      const plan = ev.target.value === "B" && parActual.b ? parActual.b : parActual.a;
      $("e-edicion").value = textoPlan(plan, parActual.contexto);
    });
    $("descargar").addEventListener("click", descargar);
    $("borrar").addEventListener("click", (ev) => {
      const b = ev.target; // sin cuadros de diálogo: se confirma con un segundo clic
      if (!b.dataset.confirmar) {
        b.dataset.confirmar = "1";
        b.textContent = "¿Seguro? Pulse otra vez para borrar (descargue antes si quiere conservarlas)";
        return;
      }
      delete b.dataset.confirmar;
      b.textContent = "Borrar las evaluaciones de este navegador";
      guardarEvaluaciones([]);
      pintarDespues();
      pintarPesos();
    });
    pintarDespues();
    pintarPesos();
    if (DEMO) prepararDemo();
    if (!DEMO || GRABAR) probarModelo();
  }
  iniciar();
})();
