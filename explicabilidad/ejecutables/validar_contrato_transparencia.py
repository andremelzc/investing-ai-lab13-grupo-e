# -*- coding: utf-8 -*-
"""Validador del contrato investing-ai-transparencia/1.0. Uso: python validar_contrato_transparencia.py archivo.json
Rechaza: explicaciones que no suman, optimizaciones que no cuadran, estados inválidos y números no finitos."""
import json, math, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def validar(d):
    errores = []

    def exigir(cond, msg):
        if not cond:
            errores.append(msg)

    def finitos(x, ruta="$"):
        if isinstance(x, float):
            exigir(math.isfinite(x), f"número no finito en {ruta}")
        elif isinstance(x, dict):
            for k, v in x.items():
                finitos(v, f"{ruta}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                finitos(v, f"{ruta}[{i}]")

    exigir(d.get("contrato") == "investing-ai-transparencia/1.0", "contrato desconocido")
    for campo in ("origen", "corte", "aviso", "fichas"):
        exigir(bool(d.get(campo)), f"falta '{campo}'")
    ids = set()
    for f in d.get("fichas", []):
        ids.add(f.get("id"))
        for c in ("id", "nombre", "familia", "metrica", "referencia", "veredicto", "version"):
            exigir(c in f, f"ficha {f.get('id')}: falta '{c}'")
        exigir(f.get("veredicto", "").lower().startswith(("con señal", "sin señal")), f"ficha {f.get('id')}: veredicto debe empezar con 'con señal' o 'sin señal'")
    for e in d.get("explicaciones", []):
        exigir(e.get("id") in ids, f"explicación {e.get('id')} sin ficha: ninguna explicación sin desempeño")
        for loc in e.get("locales", []):
            suma = loc["base"] + sum(c["valor"] for c in loc["contribuciones"])
            exigir(abs(suma - loc["salida"]) < 2e-3, f"{e['id']} {loc.get('activo')}: base + contribuciones = {suma:.4f} ≠ salida {loc['salida']:.4f}")
            if "probabilidad" in loc:
                exigir(0 <= loc["probabilidad"] <= 1, f"{e['id']}: probabilidad fuera de [0, 1]")
    for o in d.get("optimizacion", []):
        exigir(o.get("id") in ids, f"optimización {o.get('id')} sin ficha")
        a = o["activos"]
        exigir(abs(sum(x["peso_pct"] for x in a) - 100) < 0.5, f"{o['id']}: los pesos no suman 100 %")
        exigir(abs(sum(x["contrib_riesgo_pp"] for x in a) - o["volatilidad_pct"]) < 0.02, f"{o['id']}: Euler (riesgo) no suma la volatilidad")
        exigir(abs(sum(x["contrib_retorno_pp"] for x in a) - o["retorno_pct"]) < 0.02, f"{o['id']}: los aportes al retorno no suman el retorno")
        if all("shapley_sharpe" in x for x in a):
            exigir(abs(sum(x["shapley_sharpe"] for x in a) - o.get("valor_juego", o["sharpe"])) < 0.01, f"{o['id']}: Shapley no cumple eficiencia")
    for o in d.get("optimizacion", []):
        a = o["activos"]
        if "valor_juego_menor_vol" in o:
            exigir(abs(sum(x["shapley_menor_vol"] for x in a) - o["valor_juego_menor_vol"]) < 1e-3, f"{o['id']}: Shapley (menor volatilidad) no cumple eficiencia")
    cobertura = d.get("cobertura")
    if cobertura:
        for familia, n in cobertura.items():
            lista = d.get("optimizacion", []) if familia == "optimizacion" else [e for e in d.get("explicaciones", []) if e.get("familia") == familia]
            exigir(len(lista) == n, f"cobertura de {familia}: {len(lista)} de {n}")
        for e in d.get("explicaciones", []):
            exigir(bool(e.get("metodo")) and "exacto" in e, f"{e.get('id')}: no declara el método")
            exigir(bool(e.get("permutacion")) and bool(e.get("permutacion_grupos")), f"{e.get('id')}: falta la permutación individual o agrupada")
            if e.get("familia") == "regresion":
                for loc in e.get("locales", []):
                    b = loc.get("banda") or {}
                    exigir("p10" in b and "p90" in b and b["p10"] <= b["p90"], f"{e.get('id')} {loc.get('activo')}: regresión sin banda válida")
        for o in d.get("optimizacion", []):
            exigir(bool(o.get("fuera_de_muestra")) and bool(o.get("definicion_shapley")) and bool(o.get("origen_mu")), f"{o.get('id')}: falta fuera de muestra, juego u origen de μ")
    m = d.get("monitoreo")
    if m:
        exigir(m.get("estado") in ("VERDE", "ÁMBAR", "ROJO"), "estado de monitoreo inválido")
        exigir(bool(m.get("regla")), "el semáforo no declara su regla")
    r = d.get("recomendaciones")
    if r:
        exigir("auc_ranking" in r and bool(r.get("aviso")), "recomendaciones sin AUC de ranking o sin aviso")
    finitos(d)
    return errores


if __name__ == "__main__":
    datos = json.load(open(sys.argv[1], encoding="utf-8"))
    errs = validar(datos)
    if errs:
        print("RECHAZADO:", len(errs), "errores"); [print(" -", e) for e in errs[:40]]; sys.exit(1)
    print(f"APROBADO: {len(datos.get('fichas', []))} fichas, {len(datos.get('explicaciones', []))} explicaciones, "
          f"{len(datos.get('optimizacion', []))} optimizaciones")
