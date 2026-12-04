# -*- coding: utf-8 -*-
"""Misión 1 (TG14): explicar la CLASIFICACIÓN de alta volatilidad de cada activo del grupo.
Uso: python m1_explicar_clasificacion.py QQQ,BVN,SCCO     Salida: m1_clasificacion.json (contrato investing-ai-transparencia/1.0)"""
from comun_t14 import *
from sklearn.inspection import permutation_importance
from lime.lime_tabular import LimeTabularExplainer

tickers = argumentos("FSM,BVN,SCCO,NVDA,VT,SPY,TSLA,B,GOOGL,QQQ")   # (a) activos del Grupo E
tablas = cargar(tickers)
GRUPOS = {"VIX": ["vix", "d_vix"], "volatilidad": ["vol_5", "vol_22", "vol_66", "parkinson"], "retornos": ["ret_1", "ret_5", "ret_22"],
          "tendencia": ["dist_sma50", "rango_22"], "volumen": ["d_volumen"]}
fichas, explicaciones, filas = [], [], []
R2_MIN, TOP3_MIN = 0.7, 0.9          # (b) puerta endurecida (original: 0.5 y 0.8)
pasan_orig, pasan_dura = [], []


def permutacion_grupos(m, X, y, reps=20):
    """Caída del AUC al permutar a la vez todas las columnas de cada grupo."""
    rg = np.random.default_rng(SEMILLA); ref = roc_auc_score(y, m.predict_proba(X)[:, 1]); res = {}
    for g_, c in GRUPOS.items():
        caidas = []
        for _ in range(reps):
            Z = X.copy(); Z[c] = X[c].values[rg.permutation(len(X))]
            caidas.append(ref - roc_auc_score(y, m.predict_proba(Z)[:, 1]))
        res[g_] = float(np.mean(caidas))
    return pd.Series(res).sort_values(ascending=False)
for t in tickers:
    X, cierre, r = variables_activo(*tablas, t)
    datos, ent, pru, _ = particion(X, cierre, r)
    VARS = list(X.columns)
    m = modelo_vol().fit(ent[VARS], ent["alta_vol"])
    p = m.predict_proba(pru[VARS])[:, 1]
    auc = roc_auc_score(pru["alta_vol"], p); lo, hi = ic_auc(pru["alta_vol"], p)
    verdict = "con señal en la prueba (IC sobre 0,50)" if lo > 0.5 else "sin señal demostrada (el IC incluye 0,50)"
    phi_pru, base = shap_arboles(m, pru[VARS])
    err = np.abs(base + phi_pru.sum(axis=1).values - m.predict(pru[VARS], output_margin=True)).max()
    perm = permutation_importance(m, pru[VARS], pru["alta_vol"], n_repeats=20, random_state=SEMILLA, scoring="roc_auc")
    imp = pd.Series(perm.importances_mean, index=VARS).sort_values(ascending=False)
    hoy = X.dropna().iloc[[-1]]
    phi_hoy, base = shap_arboles(m, hoy)
    salida = float(m.predict(hoy, output_margin=True)[0])
    # LIME con puerta de estabilidad (30 semillas) y fidelidad
    pesos, r2 = [], []
    for s in range(30):
        ex = LimeTabularExplainer(ent[VARS].values, mode="classification", feature_names=VARS, random_state=s).explain_instance(
            hoy.values[0], lambda Z: m.predict_proba(pd.DataFrame(Z, columns=VARS)), num_features=len(VARS), num_samples=3000)
        pesos.append(pd.Series({VARS[i]: w for i, w in ex.local_exp[1]}).reindex(VARS)); r2.append(ex.score)
    W = pd.DataFrame(pesos)
    top3 = (W.abs().rank(axis=1, ascending=False) <= 3).mean()
    signo = np.sign(W).apply(lambda c: (c == c.mode().iloc[0]).mean())
    r2m = float(np.mean(r2))
    def puerta(r2_min, top3_min):
        return [v for v in top3.sort_values(ascending=False).index if top3[v] >= top3_min and signo[v] >= 0.95] if r2m >= r2_min else []
    if puerta(0.5, 0.8):
        pasan_orig.append(t)
    razones = puerta(R2_MIN, TOP3_MIN)
    if razones:
        pasan_dura.append(t)
    shap_g = pd.Series({g_: float(phi_hoy.iloc[0][c].sum()) for g_, c in GRUPOS.items()})
    # comprobación antes de exportar: el SHAP agrupado también debe sumar
    if abs(base + shap_g.sum() - salida) > 2e-3:
        raise SystemExit(f"{t}: el SHAP agrupado no suma la salida; no se exporta")
    perm_g = permutacion_grupos(m, pru[VARS], pru["alta_vol"])
    id_ = f"vol_{t}"
    ver = huella(id_ + str(m.get_params()) + huella(pd.util.hash_pandas_object(X, index=True).values.tobytes()))[:12]
    fichas.append(ficha(id_, f"{t} · alta volatilidad (XGBoost)", "clasificacion", "AUC prueba", auc, "azar", 0.5, verdict, ic=(lo, hi), version=ver))
    explicaciones.append({"id": id_, "familia": "clasificacion", "nombre": f"{t} · alta volatilidad (XGBoost)", "unidades": "log-odds",
                          "global": lista(phi_pru.abs().mean(), 8), "permutacion": lista(imp, 8),
                          "grupos": [{"grupo": g_, "valor": round(float(phi_hoy.iloc[0][c].sum()), 6)} for g_, c in GRUPOS.items()],
                          "locales": [{"activo": t, "fecha": str(hoy.index[0].date()), "base": round(base, 6), "salida": round(salida, 6),
                                       "probabilidad": round(float(sigmoide(salida)), 4), "contribuciones": lista(phi_hoy.iloc[0])}],
                          "lime": {"r2": round(r2m, 4), "se_muestra": r2m >= R2_MIN, "razones": razones, "puerta": f"R2>={R2_MIN} y top-3>={TOP3_MIN:.0%}"},
                          "permutacion_grupos": [{"grupo": k, "valor": round(float(v), 6)} for k, v in perm_g.items()],
                          "nota": f"Aditividad TreeSHAP: error máximo en la prueba {err:.1e}."})
    filas.append([t, pru["alta_vol"].mean(), auc, lo, hi, float(sigmoide(salida)), ", ".join(phi_hoy.iloc[0].abs().nlargest(3).index),
                  r2m, ", ".join(razones) or "—",
                  " | ".join(f"{k} {v:+.2f}" for k, v in shap_g.reindex(shap_g.abs().sort_values(ascending=False).index).items()),
                  ", ".join(imp.index[:3]), ", ".join(perm_g.index[:3])])
tabla = pd.DataFrame(filas, columns=["activo", "tasa base", "AUC", "IC inf", "IC sup", "P hoy", "top-3 SHAP hoy", "R2 LIME", "razones estables", "SHAP agrupado hoy", "top-3 permutación", "top-3 grupos (perm.)"])
print(tabla.iloc[:, :9].round(3).to_string(index=False))
print("\n(c) SHAP agrupado del último día (log-odds)")
print(tabla[["activo", "SHAP agrupado hoy"]].to_string(index=False))
print("\nPermutación individual y por grupos")
print(tabla[["activo", "top-3 permutación", "top-3 grupos (perm.)"]].to_string(index=False))
print(f"\n(b) Puerta original (R2>=0.5, top-3>=80%): pasan {len(pasan_orig)} de {len(tickers)}: {pasan_orig}")
print(f"(b) Puerta endurecida (R2>={R2_MIN}, top-3>={TOP3_MIN:.0%}): pasan {len(pasan_dura)} de {len(tickers)}: {pasan_dura}")
guardar("m1_clasificacion.json", {"contrato": CONTRATO, "origen": "TG14 Misión 1", "corte": str(hoy.index[0].date()), "aviso": AVISO,
                                  "fichas": fichas, "explicaciones": explicaciones})
