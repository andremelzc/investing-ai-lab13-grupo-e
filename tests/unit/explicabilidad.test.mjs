// Explicabilidad y exportación CSV (Trabajo Grupal del Tema 14).
import test from "node:test";
import assert from "node:assert/strict";
import X from "../../js/explicabilidad.js";
import B from "../../js/backtesting.js";
import { leer, leerJSON, dato } from "./_util.mjs";

const C = leerJSON("data_explica", "investing_ai_transparencia.json");

test("contrato: toda explicación tiene ficha y suma", () => {
  assert.equal(C.contrato, "investing-ai-transparencia/1.0");
  const ids = new Set(C.fichas.map(f => f.id));
  for (const e of C.explicaciones) { assert.ok(ids.has(e.id), e.id); for (const l of e.locales) assert.ok(X.aditividad(l).cumple, e.id); }
  for (const o of C.optimizacion) assert.ok(ids.has(o.id) && X.cuadre(o).cumple, o.id);
});

test("sistema base: cubre todos los modelos y carteras, y todo suma", () => {
  const S = leerJSON("data_explica", "sistema_base.json");
  const c05 = dato("05_clasificadores_binarios.json");
  const activos = Object.keys(c05.predicciones).length;
  for (const familia of ["clasificacion", "regresion"]) {
    const lista = S.explicaciones.filter(e => e.familia === familia);
    assert.equal(lista.length, c05.modelos.length, familia);
    for (const e of lista) { assert.equal(e.locales.length, activos, e.id); for (const l of e.locales) assert.ok(X.aditividad(l).cumple, e.id + " " + l.activo); }
  }
  const ids = new Set(S.fichas.map(f => f.id));
  for (const e of S.explicaciones) assert.ok(ids.has(e.id), e.id);
  assert.equal(S.optimizacion.length, S.cobertura.optimizacion);
  for (const o of S.optimizacion) assert.ok(ids.has(o.id) && X.cuadre(o).cumple, o.id);
});

test("una explicación alterada no suma", () => {
  const l = structuredClone(C.explicaciones[0].locales[0]); l.salida += 0.01;
  assert.equal(X.aditividad(l).cumple, false);
});

test("CSV del backtesting: solo las series pedidas, con las fechas y valores del archivo", () => {
  const c09 = dato("09_backtesting_portafolios.json"), s = B.series(c09).slice(0, 2);
  const lineas = B.csvCurvas(c09, s, { fecha: "Fecha", capital: k => k + ", capital", caida: k => k + " caida" }).trimEnd().split("\r\n");
  assert.equal(lineas.length, c09.fechas.length + 1);
  assert.ok(lineas[0].startsWith(`Fecha,"${s[0].clave}, capital"`));
  assert.deepEqual(lineas.at(-1).split(","), [c09.fechas.at(-1), ...s.flatMap(x => [String(x.curva.at(-1)), String(x.drawdown.at(-1))])]);
});

test("las páginas nuevas no tienen cifras escritas a mano", () => {
  for (const p of ["explicabilidad.html", "ayuda.html", "acerca.html"]) {
    const visible = leer(p).replace(/<script[\s\S]*?<\/script>/g, "").replace(/<[^>]+>/g, " ");
    assert.ok(!/\d/.test(visible), p);
  }
});
