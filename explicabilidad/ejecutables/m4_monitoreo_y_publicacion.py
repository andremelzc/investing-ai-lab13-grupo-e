# -*- coding: utf-8 -*-
"""Misión 4 (TG14): monitoreo calibrado, auditoría y publicación. Une m1, m2 y m3 en un solo contrato, lo valida y arma el tablero.
Uso: python m4_monitoreo_y_publicacion.py QQQ     (activo principal del monitoreo)
Salidas: investing_ai_transparencia.json, predicciones_log.jsonl y, si están la plantilla y el panel, tablero_grupo.html"""
import re
import joblib
from comun_t14 import *
from validar_contrato_transparencia import validar

activos = argumentos("QQQ,BVN,NVDA")                     # (a) tres activos; el primero es el principal
tablas = cargar(activos)
PCT = 0.90                                               # (b) umbral en el percentil 90 (se compara con el 95)
REGLA = "ROJO: >=3 variables sobre su p90 calibrado o habilidad Brier <= 0 en el último trimestre etiquetado; ÁMBAR: 1-2; VERDE: 0"
os.makedirs("modelos", exist_ok=True)
por_activo, huellas, lineas, comparacion, modelos_ = {}, [], [], [], {}
for t in activos:
    X, cierre, r = variables_activo(*tablas, t)
    datos, ent, pru, _ = particion(X, cierre, r)
    VARS = list(X.columns)
    m = modelo_vol().fit(ent[VARS], ent["alta_vol"])
    q_ent = ent.index.to_period("Q")
    psi_ent = pd.DataFrame({v: {str(q): psi(ent[v], ent[v][q_ent == q]) for q in sorted(set(q_ent)) if (q_ent == q).sum() >= 40} for v in VARS})
    p = pd.Series(m.predict_proba(pru[VARS])[:, 1], index=pru.index)
    tasa = float(ent["alta_vol"].mean()); ult = X.dropna().iloc[-63:]
    res = {}
    for pct in (0.95, PCT):
        umbral = psi_ent.quantile(pct)
        estado_v = [{"variable": v, "psi_63": round(psi(ent[v], ult[v]), 4), "umbral": round(float(umbral[v]), 4)} for v in VARS]
        for e in estado_v:
            e["alarma"] = bool(e["psi_63"] > e["umbral"])
        trimestres = []
        for q in sorted(set(pru.index.to_period("Q"))):
            sel = pru.index.to_period("Q") == q
            if sel.sum() < 20:
                continue
            y_, p_ = pru.loc[sel, "alta_vol"], p[sel]
            hab = 1 - brier_score_loss(y_, p_) / brier_score_loss(y_, np.full(len(y_), tasa))
            alarmas = sum(psi(ent[v], X.loc[X.index.to_period("Q") == q, v].dropna()) > umbral[v] for v in VARS)
            trimestres.append({"trimestre": str(q), "sesiones": int(sel.sum()), "variables_en_alarma": int(alarmas), "habilidad_brier": round(float(hab), 4),
                               "auc": round(float(roc_auc_score(y_, p_)), 4) if y_.nunique() == 2 else None})
        n_al = sum(e["alarma"] for e in estado_v)
        ultimo = [x for x in trimestres if x["sesiones"] >= 40][-1]
        estado = "ROJO" if (n_al >= 3 or ultimo["habilidad_brier"] <= 0) else ("ÁMBAR" if n_al else "VERDE")
        silenciosas = [x["trimestre"] for x in trimestres if x["variables_en_alarma"] == 0 and x["habilidad_brier"] <= 0]
        falsas = [x["trimestre"] for x in trimestres if x["variables_en_alarma"] > 0 and x["habilidad_brier"] > 0]
        comparacion.append([t, f"p{int(pct*100)}", len(trimestres), n_al, estado, ultimo["trimestre"], ultimo["habilidad_brier"], len(falsas), len(silenciosas), ", ".join(silenciosas) or "—"])
        res[pct] = {"estado": estado, "variables": estado_v, "trimestres": trimestres, "falsas_alarmas": falsas, "degradaciones_sin_alarma": silenciosas}
    por_activo[t] = res[PCT]
    # 3) registro con versión y razones
    ruta = f"modelos/vol_{t}.joblib"; joblib.dump(m, ruta); h_modelo = huella(open(ruta, "rb").read())
    h_datos = huella(pd.util.hash_pandas_object(X, index=True).values.tobytes())
    version = huella(f"vol_{t}" + str(m.get_params()) + h_datos)[:12]
    phi, _ = shap_arboles(m, X.dropna().iloc[-10:])
    for fecha, fila in X.dropna().iloc[-10:].iterrows():
        top = phi.loc[fecha].abs().nlargest(3).index
        lineas.append({"fecha": str(fecha.date()), "activo": t, "version": version, "sha256_modelo": h_modelo, "sha256_datos": h_datos,
                       "variables": {k: float(v) for k, v in fila.items()}, "probabilidad": float(m.predict_proba(fila.to_frame().T)[0, 1]),
                       "razones": [{"variable": v, "shap_logodds": round(float(phi.loc[fecha, v]), 6)} for v in top]})
    huellas.append({"nombre": ruta, "sha256": h_modelo[:16]})
    huellas.append({"nombre": f"datos {t}", "sha256": h_datos[:16]})
    modelos_[t] = (m, ruta, h_modelo, VARS, pru, p, ent)

with open("predicciones_log.jsonl", "w", encoding="utf-8") as f:
    for g in lineas:
        f.write(json.dumps(g, ensure_ascii=False) + "\n")


def auditar(registros):
    """Devuelve la lista de registros que no se reproducen con el modelo guardado."""
    fallos = []
    for g in registros:
        _, ruta, h, VARS, *_resto = modelos_[g["activo"]]
        if huella(open(ruta, "rb").read()) != g["sha256_modelo"]:
            fallos.append((g["activo"], g["fecha"], "huella del modelo")); continue
        prob = joblib.load(ruta).predict_proba(pd.DataFrame([g["variables"]])[VARS])[0, 1]
        if abs(prob - g["probabilidad"]) > 1e-12:
            fallos.append((g["activo"], g["fecha"], f"probabilidad registrada {g['probabilidad']:.6f}, reproducida {prob:.6f}"))
    return fallos


regs = [json.loads(l) for l in open("predicciones_log.jsonl", encoding="utf-8")]
fallos = auditar(regs); reprod = not fallos
alterados = json.loads(json.dumps(regs)); alterados[3]["probabilidad"] += 0.001; alterados[15]["sha256_modelo"] = "0" * 64
detectados = auditar(alterados)
print("(b) Percentil 95 frente a percentil 90")
print(pd.DataFrame(comparacion, columns=["activo", "umbral", "trimestres", "vars. en alarma hoy", "estado", "último trim.", "habilidad", "falsas alarmas", "degrad. sin alarma", "cuáles"]).to_string(index=False))
print(f"\nAuditoría: {len(regs)} predicciones reproducidas: {'SÍ' if reprod else 'NO ' + str(fallos)}")
print(f"Prueba de alteración (2 registros modificados a propósito): detectados {len(detectados)}")
for d_ in detectados:
    print("  ", d_)
if len(detectados) != 2:
    raise SystemExit("La auditoría no detectó las alteraciones")
t = activos[0]; _, _, _, VARS, pru, p, ent = modelos_[t]; X = variables_activo(*tablas, t)[0]
prin = por_activo[t]; estado = prin["estado"]; estado_v = prin["variables"]; trimestres = prin["trimestres"]; silenciosas = prin["degradaciones_sin_alarma"]
# 4) unir las misiones, validar y publicar
union = {"contrato": CONTRATO, "origen": f"TG14 del grupo (activo de monitoreo {t})", "corte": str(X.dropna().index[-1].date()), "aviso": AVISO,
         "fichas": [], "explicaciones": [], "optimizacion": []}
for archivo in ("m1_clasificacion.json", "m2_regresion.json", "m3_optimizacion.json"):
    if os.path.exists(archivo):
        d = json.load(open(archivo, encoding="utf-8"))
        for k in ("fichas", "explicaciones", "optimizacion"):
            union[k] += d.get(k, [])
    else:
        print("AVISO: falta", archivo, "(ejecute la misión correspondiente)")
if not any(f["id"] == f"vol_{t}" for f in union["fichas"]):
    auc = roc_auc_score(pru["alta_vol"], p); lo, hi = ic_auc(pru["alta_vol"], p)
    union["fichas"].append(ficha(f"vol_{t}", f"{t} · alta volatilidad (XGBoost)", "clasificacion", "AUC prueba", auc, "azar", 0.5,
                                 "con señal en la prueba" if lo > 0.5 else "sin señal demostrada", ic=(lo, hi)))
union["monitoreo"] = {"estado": estado, "regla": REGLA, "activo": t, "activos": por_activo,
                      "variables": estado_v, "trimestres": trimestres, "lectura": "VERDE no significa mercado en calma; hubo trimestres peores que la tasa base sin alarmas." if silenciosas else "VERDE no significa mercado en calma."}
union["auditoria"] = {"reproduccion": {"ok": reprod, "registros": len(regs)}, "alteracion": {"modificados": 2, "detectados": len(detectados)}, "huellas": huellas}
errores = validar(union)
if errores:
    print("El contrato NO pasa la validación:", errores[:10]); sys.exit(1)
guardar("investing_ai_transparencia.json", union)
for carpeta in (".", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")):
    pj, pt = os.path.join(carpeta, "panel_transparencia.js"), os.path.join(carpeta, "plantilla_tablero.html")
    if os.path.exists(pj) and os.path.exists(pt):
        js = open(pj, encoding="utf-8").read(); css = re.search(r"const ESTILOS = `(.*?)`;", js, re.S).group(1)
        html = open(pt, encoding="utf-8").read().replace("__ESTILOS__", css).replace("__JS__", js).replace(
            "__DATA__", json.dumps(union, ensure_ascii=False).replace("</", "<\\/"))
        open("tablero_grupo.html", "w", encoding="utf-8").write(html); print("Tablero: tablero_grupo.html")
        break
