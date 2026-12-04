/* Módulo Explicabilidad (explicabilidad.html). Lee dos archivos de data_explica/ con el contrato
   investing-ai-transparencia/1.0: las misiones del grupo y todos los modelos del sistema base.
   No escribe cifras a mano: todo sale del JSON.
   No muestra razones sin la ficha de desempeño del modelo. */
(function (global) {
  "use strict";
  const comun = global.EIA ? global : require("./common.js");
  const EIA = comun.EIA;
  const ARCHIVO = "data_explica/investing_ai_transparencia.json";
  const ARCHIVO_BASE = "data_explica/sistema_base.json";
  const TOLERANCIA = 2e-3;

  /* ═════════════ Modelo de vista (puro) ═════════════ */
  const conSenal = ficha => /^con señal/i.test(ficha.veredicto);
  /** base + Σ contribuciones frente a la salida. */
  function aditividad(local) {
    const suma = local.base + local.contribuciones.reduce((a, c) => a + c.valor, 0);
    return { suma, salida: local.salida, cumple: Math.abs(suma - local.salida) < TOLERANCIA };
  }
  /** Σ Euler frente a la volatilidad y Σ Shapley frente al valor del juego. */
  function cuadre(o) {
    const sumar = k => o.activos.reduce((a, x) => a + x[k], 0);
    const euler = sumar("contrib_riesgo_pp"), shapley = sumar("shapley_sharpe");
    return { euler, shapley, cumple: Math.abs(euler - o.volatilidad_pct) < 0.02 && Math.abs(shapley - o.valor_juego) < 0.01 };
  }
  const Explicabilidad = { ARCHIVO, ARCHIVO_BASE, aditividad, cuadre, conSenal };
  if (typeof module !== "undefined" && module.exports) module.exports = Explicabilidad;
  if (typeof document === "undefined") return;

  /* ═════════════ Pintado (DOM) ═════════════ */
  const { $ } = comun, esc = EIA.esc, t = (k, p) => EIA.t(k, p);
  const num = (v, d) => (v == null ? "—" : EIA.fmt.num(v, d == null ? 3 : d));
  const es = s => `<span lang="es">${esc(s)}</span>`; // los textos del contrato están en español
  let D = null, conjuntos = null, conjunto = "base", idModelo = null, idCartera = null, activo = null, activoExp = null, enlazado = false;

  const marca = (ok, texto) => `<span class="${ok ? "up" : "dn"}"><span aria-hidden="true">${ok ? "✓" : "✗"}</span> ${esc(texto)}</span>`;
  const veredicto = f => `<span class="${conSenal(f) ? "up" : "dn"}"><span aria-hidden="true">${conSenal(f) ? "▲" : "▼"}</span> ${esc(t(conSenal(f) ? "explicabilidad.con_senal" : "explicabilidad.sin_senal"))}</span>`;
  const ficha = id => D.fichas.find(f => f.id === id);
  const intervalo = m => (m.ic95 ? t("explicabilidad.intervalo", { bajo: num(m.ic95[0]), alto: num(m.ic95[1]) }) : "—");
  const col = (clave, tipo, fmt, valor) => ({ clave, titulo: t("explicabilidad.col_" + clave), tipo, ordenable: true, fmt, valor });
  const numerica = (clave, d, valor) => col(clave, "num", v => esc(num(v, d)), valor);

  function tabla(destino, id, titulo, columnas, filas) {
    EIA.ui.tabla($(destino), { id, titulo, columnas, filas, claveFila: x => String(x.id || x.variable || x.grupo || x.activo || x.trimestre) });
  }
  function opciones(sel, lista, valor) { $(sel).innerHTML = lista.map(([v, r]) => `<option value="${esc(v)}"${v === valor ? " selected" : ""}>${esc(r)}</option>`).join(""); }

  function pintarFichas() {
    tabla("#fichas", "tabla-fichas", t("explicabilidad.fichas_titulo"), [
      col("modelo", "texto", v => es(v), f => f.nombre),
      col("familia", "texto", v => esc(t("explicabilidad.fam_" + v)), f => f.familia),
      col("metrica", "texto", (v, f) => `${es(f.metrica.nombre)}: ${esc(num(f.metrica.valor))}`, f => f.metrica.nombre),
      col("ic", "texto", v => esc(v), f => intervalo(f.metrica)),
      col("referencia", "texto", (v, f) => `${es(f.referencia.nombre)}: ${esc(num(f.referencia.valor))}`, f => f.referencia.nombre),
      col("veredicto", "texto", (v, f) => veredicto(f), f => f.veredicto),
      col("version", "texto", v => esc(v), f => f.version)
    ], D.fichas);
  }

  function pintarModelo() {
    const e = D.explicaciones.find(x => x.id === idModelo), f = ficha(e.id);
    const local = e.locales.find(x => x.activo === activoExp) || e.locales[0], a = aditividad(local);
    activoExp = local.activo;
    opciones("#activo-exp", e.locales.map(x => [x.activo || "", x.activo || "—"]), activoExp);
    const lime = e.lime ? `<p>${esc(t(e.lime.se_muestra && e.lime.razones.length ? "explicabilidad.lime_si" : "explicabilidad.lime_no", { r2: num(e.lime.r2, 2), razones: e.lime.razones.join(", ") }))}</p>` : "";
    $("#resumen-modelo").innerHTML = `<h3>${es(e.nombre)}</h3><p>${veredicto(f)} · ${es(f.metrica.nombre)}: ${esc(num(f.metrica.valor))} ${esc(intervalo(f.metrica))}</p>
${conSenal(f) ? "" : `<p class="aviso" role="note"><span class="aviso-ico" aria-hidden="true">⚠</span><span>${esc(t("explicabilidad.no_usar"))}</span></p>`}
<p>${esc(t("explicabilidad.local", { fecha: EIA.fmt.fecha(local.fecha, "larga"), unidades: e.unidades }))}${local.probabilidad == null ? "" : " " + esc(t("explicabilidad.probabilidad", { p: num(local.probabilidad) }))}</p>
<p class="comprobacion">${marca(a.cumple, t(a.cumple ? "explicabilidad.suma_si" : "explicabilidad.suma_no", { base: num(local.base, 4), suma: num(a.suma, 4), salida: num(local.salida, 4) }))}</p>${lime}
${e.metodo ? `<p>${esc(t("explicabilidad.metodo"))}: ${es(e.metodo)}</p>` : ""}${e.nota ? `<p class="mut">${es(e.nota)}</p>` : ""}`;
    pintarBanda(local);
    const inversas = local.contribuciones.slice().reverse();
    EIA.ui.grafico($("#grafico-local"), {
      id: "contribuciones", alto: Math.max(380, local.contribuciones.length * 22), titulo: t("explicabilidad.graf_titulo"),
      opciones: k => ({ textStyle: { color: k.fg }, grid: { left: 8, right: 40, top: 16, bottom: 30, containLabel: true }, tooltip: { trigger: "item" },
        xAxis: { type: "value", axisLabel: { color: k.mut }, splitLine: { lineStyle: { color: k.bd } } },
        yAxis: { type: "category", data: inversas.map(x => x.variable), axisLabel: { color: k.fg, width: 140, overflow: "truncate" } },
        series: [{ type: "bar", data: inversas.map(x => x.valor), itemStyle: { color: k.serie[0] }, label: { show: true, color: k.fg, position: "right", formatter: p => (p.value >= 0 ? "▲" : "▼") } }] }),
      tabla: () => ({
        titulo: t("explicabilidad.graf_titulo"),
        columnas: [
          col("variable", "texto", v => esc(v)), numerica("contribucion", 4, x => x.valor),
          col("efecto", "texto", v => esc(v), x => (x.valor >= 0 ? "▲ " : "▼ ") + t(x.valor >= 0 ? "explicabilidad.sube" : "explicabilidad.baja"))
        ],
        filas: local.contribuciones, claveFila: x => x.variable
      }),
      resumen: () => t("explicabilidad.graf_resumen", { lista: local.contribuciones.slice(0, 3).map(x => `${x.variable} ${num(x.valor)}`).join("; ") })
    });
    const lista = (destino, id, titulo, filas, clave) => {
      if (!filas) { $(destino).innerHTML = ""; return; }
      tabla(destino, id, t(titulo), [col(clave, "texto", v => esc(v)), numerica("valor", 4)], filas);
    };
    lista("#tabla-global", "t-global", "explicabilidad.global_titulo", e.global, "variable");
    lista("#tabla-permutacion", "t-perm", "explicabilidad.perm_titulo", e.permutacion, "variable");
    lista("#tabla-grupos", "t-grupos", "explicabilidad.grupos_titulo", e.permutacion_grupos, "grupo");
  }

  /** Regresión: el precio del modelo junto a la banda del ensamble y el cono de volatilidad. */
  function pintarBanda(local) {
    if (!local.banda) { $("#banda").innerHTML = ""; return; }
    const b = local.banda;
    const filas = [["modelo", local.precio_modelo], ["mediana", b.mediana], ["p_bajo", b.p10], ["p_alto", b.p90], ["cono_inf", b.cono_inf], ["cono_sup", b.cono_sup]]
      .map(([id, precio]) => ({ id, precio }));
    tabla("#banda", "t-banda", t("explicabilidad.banda_titulo"), [col("concepto", "texto", v => esc(v), x => t("explicabilidad.banda_" + x.id)), numerica("precio", 2)], filas);
  }

  function pintarOpt() {
    const o = D.optimizacion.find(x => x.id === idCartera), q = cuadre(o);
    $("#resumen-opt").innerHTML = `<h3>${es(o.nombre)}</h3><p>${veredicto(ficha(o.id))}</p>
<ul>${o.fuera_de_muestra.map(x => `<li>${es(x.cartera)}: ${esc(t(x["Sharpe en la estimación"] == null ? "explicabilidad.sharpe_fuera" : "explicabilidad.sharpe", { dentro: num(x["Sharpe en la estimación"], 2), fuera: num(x["Sharpe fuera"], 2) }))}</li>`).join("")}</ul>${o.periodo_fuera ? `<p>${es(o.periodo_fuera)}</p>` : ""}
<p class="comprobacion">${marca(q.cumple, t(q.cumple ? "explicabilidad.cuadra_si" : "explicabilidad.cuadra_no", { euler: num(q.euler, 4), vol: num(o.volatilidad_pct, 4), shapley: num(q.shapley, 4), juego: num(o.valor_juego, 4) }))}</p>
<p>${es(o.definicion_shapley)} ${es(o.definicion_shapley_menor_vol || "")}</p><p>${es(o.origen_mu || "")}</p><p class="mut">${esc(t("explicabilidad.fragil"))}</p>`;
    tabla("#tabla-opt", "t-opt", t("explicabilidad.opt_tabla"), [col("activo", "texto", v => esc(v)), numerica("peso_pct", 2), numerica("contrib_retorno_pp", 2), numerica("contrib_riesgo_pp", 2),
      numerica("shapley_sharpe", 3), ...(o.activos[0].shapley_menor_vol == null ? [] : [numerica("shapley_menor_vol", 3)]), numerica("p5_peso_pct", 1), numerica("p95_peso_pct", 1)], o.activos);
  }

  function pintarMonitoreo() {
    const m = D.monitoreo, a = m.activos[activo];
    const simbolo = { VERDE: "●", "ÁMBAR": "▲", ROJO: "■" }[a.estado];
    $("#semaforo").innerHTML = `<p class="comprobacion"><span aria-hidden="true">${simbolo}</span> ${esc(t("explicabilidad.estado"))}: ${es(a.estado)}</p><p>${esc(t("explicabilidad.regla"))}: ${es(m.regla)}</p>
<p>${esc(t("explicabilidad.silenciosas", { lista: a.degradaciones_sin_alarma.join(", ") || "—" }))}</p><p class="mut">${esc(t("explicabilidad.retraso"))}</p>`;
    tabla("#tabla-variables", "t-vars", t("explicabilidad.vars_titulo"), [col("variable", "texto", v => esc(v)), numerica("psi", 3, x => x.psi_63), numerica("umbral", 3),
      col("alarma", "texto", v => esc(v), x => t(x.alarma ? "explicabilidad.si" : "explicabilidad.no"))], a.variables);
    tabla("#tabla-trimestres", "t-trim", t("explicabilidad.trim_titulo"), [col("trimestre", "texto", v => esc(v)), numerica("sesiones", 0), numerica("alarmas", 0, x => x.variables_en_alarma),
      numerica("habilidad", 3, x => x.habilidad_brier), numerica("auc", 3)], a.trimestres);
  }

  function pintarAuditoria() {
    const a = D.auditoria;
    $("#auditoria").innerHTML = `<p class="comprobacion">${marca(a.reproduccion.ok, t(a.reproduccion.ok ? "explicabilidad.reprod_si" : "explicabilidad.reprod_no", { n: a.reproduccion.registros }))}</p>
<p>${esc(t("explicabilidad.alteracion", { detectados: a.alteracion.detectados, modificados: a.alteracion.modificados }))}</p>
<details><summary>${esc(t("explicabilidad.huellas"))}</summary><ul>${a.huellas.map(h => `<li>${es(h.nombre)}: <code>${esc(h.sha256)}</code></li>`).join("")}</ul></details>`;
  }

  function enlazar() {
    if (enlazado) return;
    enlazado = true;
    $("#conjunto").addEventListener("change", e => { conjunto = e.target.value; idModelo = idCartera = activo = activoExp = null; pintar(conjuntos); });
    $("#modelo").addEventListener("change", e => { idModelo = e.target.value; pintarModelo(); });
    $("#activo-exp").addEventListener("change", e => { activoExp = e.target.value; pintarModelo(); });
    $("#cartera").addEventListener("change", e => { idCartera = e.target.value; pintarOpt(); });
    $("#activo-mon").addEventListener("change", e => { activo = e.target.value; pintarMonitoreo(); });
  }

  function pintar(datos) {
    conjuntos = datos;
    D = datos[conjunto];
    const esBase = conjunto === "base";
    idModelo = idModelo || D.explicaciones[0].id; idCartera = idCartera || D.optimizacion[0].id;
    opciones("#conjunto", ["base", "grupo"].map(k => [k, t("explicabilidad.conjunto_" + k)]), conjunto);
    $("#dos-texto").textContent = t(esBase ? "explicabilidad.dos_texto_base" : "explicabilidad.dos_texto");
    $("#limites").textContent = t(esBase ? "explicabilidad.limites_base" : "explicabilidad.limites");
    $("#sec-mon").hidden = !D.monitoreo;
    $("#sec-aud").hidden = !D.auditoria;
    EIA.ui.fichaIA($("#ficha"), {
      que_hace: t("explicabilidad.ficha_que_hace", { corte: EIA.fmt.fecha(D.corte, "larga") }),
      que_tan_bien: t("explicabilidad.ficha_que_tan_bien", { con: D.fichas.filter(conSenal).length, n: D.fichas.length }),
      por_que: t("explicabilidad.ficha_por_que"), controlas: t("explicabilidad.ficha_controlas"), ignorar: t("explicabilidad.ficha_ignorar")
    });
    opciones("#modelo", D.explicaciones.map(e => [e.id, e.nombre]), idModelo);
    opciones("#cartera", D.optimizacion.map(o => [o.id, o.nombre]), idCartera);
    enlazar(); pintarFichas(); pintarModelo(); pintarOpt();
    if (D.monitoreo) {
      activo = activo || D.monitoreo.activo;
      opciones("#activo-mon", Object.keys(D.monitoreo.activos).map(k => [k, k]), activo);
      pintarMonitoreo();
    }
    if (D.auditoria) pintarAuditoria();
  }

  EIA.modulo({
    id: "explicabilidad",
    async cargar() {
      const leer = async ruta => {
        const r = await fetch(ruta, { cache: "no-cache" });
        if (!r.ok) throw new Error(ruta + " (" + r.status + ")");
        return r.json();
      };
      const [grupo, base] = await Promise.all([leer(ARCHIVO), leer(ARCHIVO_BASE)]);
      return { grupo, base };
    },
    pintar
  });
})(typeof window !== "undefined" ? window : globalThis);
