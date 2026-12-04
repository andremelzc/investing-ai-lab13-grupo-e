# -*- coding: utf-8 -*-
"""Misión 2 (TG14): explicar la REGRESIÓN de volatilidad futura (y mostrar el caso sin señal: retorno a 22 sesiones).
Uso: python m2_explicar_regresion.py QQQ,BVN     Salida: m2_regresion.json"""
from comun_t14 import *

tickers = argumentos("QQQ,BVN,TSLA")   # (a) TSLA agrega otro sector (automotriz/consumo)
tablas = cargar(tickers)
fichas, explicaciones, filas, comparacion = [], [], [], []
VL = ["vol_5", "vol_22", "vol_66"]
params = dict(n_estimators=300, max_depth=3, learning_rate=0.03, subsample=0.8, min_child_weight=20, random_state=SEMILLA, n_jobs=1)
for t in tickers:
    X, cierre, r = variables_activo(*tablas, t)
    datos, ent0, pru0, _ = particion(X, cierre, r)
    VARS = list(X.columns)
    y_ret = ((cierre.shift(-22) / cierre - 1) * 100).reindex(datos.index)
    m_ret = XGBRegressor(**params).fit(ent0[VARS], y_ret.reindex(ent0.index))
    r2_ret = r2_score(y_ret.reindex(pru0.index), m_ret.predict(pru0[VARS]))
    hoy = X.dropna().iloc[[-1]]
    for H in (22, 5):                                   # (b) volatilidad a 22 y a 5 sesiones
        obj = r.shift(-H).rolling(H).std()
        ent, pru = ent0.assign(obj=obj.reindex(ent0.index)).dropna(), pru0.assign(obj=obj.reindex(pru0.index)).dropna()
        ref = f"vol_{H}"                                # persistencia del mismo horizonte
        m = XGBRegressor(**params).fit(ent[VARS], ent["obj"])
        lin = LinearRegression().fit(ent[VL], ent["obj"])
        y, pers = pru["obj"].values, pru[ref].values
        p, pl = m.predict(pru[VARS]), lin.predict(pru[VL])
        mae_p = mean_absolute_error(y, pers)
        phi_pru, base = shap_arboles(m, pru[VARS])
        err = np.abs(base + phi_pru.sum(axis=1).values - p).max()
        phi_hoy, base = shap_arboles(m, hoy)
        # (c) SHAP lineal exacto: coef * (x - media del entrenamiento)
        media = ent[VL].mean()
        base_l = float(lin.intercept_ + lin.coef_ @ media.values)
        phil_pru = (pru[VL] - media) * lin.coef_
        phil_hoy = (hoy[VL] - media) * lin.coef_
        err_l = np.abs(base_l + phil_pru.sum(axis=1).values - pl).max()
        for tipo, nombre, pred_pru, glob, loc, b0, salida, e_ in [
                ("volreg", "XGBoost", p, phi_pru, phi_hoy, base, float(m.predict(hoy)[0]), err),
                ("linreg", "lineal", pl, phil_pru, phil_hoy, base_l, float(lin.predict(hoy[VL])[0]), err_l)]:
            mae = mean_absolute_error(y, pred_pru)
            mejora = 100 * (1 - mae / mae_p)
            lo, hi = ic_bloques(lambda i: 100 * (1 - np.abs(y[i] - pred_pru[i]).mean() / np.abs(y[i] - pers[i]).mean()), len(y))
            verdict = "con señal frente a la persistencia (IC sobre 0)" if lo > 0 else "sin señal demostrada (el IC incluye 0)"
            if hi < 0:
                verdict = "sin señal: peor que la persistencia (IC bajo 0)"
            id_ = f"{tipo}{H}_{t}"
            titulo = f"{t} · volatilidad de las próximas {H} sesiones ({nombre})"
            fichas.append(ficha(id_, titulo, "regresion", "mejora del MAE % sobre persistencia", mejora, "persistencia", 0.0, verdict, ic=(lo, hi),
                                version=huella(id_ + str(params) + huella(pd.util.hash_pandas_object(X).values.tobytes()))[:12]))
            explicaciones.append({"id": id_, "familia": "regresion", "nombre": titulo, "unidades": "% diario",
                                  "global": lista(glob.abs().mean(), 8),
                                  "locales": [{"activo": t, "fecha": str(hoy.index[0].date()), "base": round(b0, 6), "salida": round(salida, 6), "contribuciones": lista(loc.iloc[0])}],
                                  "nota": f"Referencia: persistencia ({ref}). Retorno a 22 sesiones: R² {r2_ret:.2f} (no usar sus explicaciones). Aditividad: {e_:.1e}."})
            filas.append([t, H, nombre, mae_p, mae, mejora, lo, hi, r2_score(y, pred_pru), salida * np.sqrt(252), r2_ret])
        tx, tl = list(phi_hoy.iloc[0].abs().nlargest(3).index), list(phil_hoy.iloc[0].abs().nlargest(3).index)
        gx, gl = list(phi_pru.abs().mean().nlargest(3).index), list(phil_pru.abs().mean().nlargest(3).index)
        comparacion.append([t, H, ", ".join(tx), ", ".join(tl), len(set(tx) & set(tl)), ", ".join(gx), ", ".join(gl), len(set(gx) & set(gl))])
tabla = pd.DataFrame(filas, columns=["activo", "H", "modelo", "MAE persist.", "MAE", "mejora %", "IC inf", "IC sup", "R2", "vol. hoy % anual", "R2 retorno 22"])
print(tabla.round(3).to_string(index=False))
print("\n(c) Top-3 SHAP: XGBoost frente a lineal (el lineal solo usa vol_5, vol_22 y vol_66)")
print(pd.DataFrame(comparacion, columns=["activo", "H", "hoy XGB", "hoy lineal", "comunes", "global XGB", "global lineal", "comunes g."]).to_string(index=False))
guardar("m2_regresion.json", {"contrato": CONTRATO, "origen": "TG14 Misión 2", "corte": str(hoy.index[0].date()), "aviso": AVISO,
                              "fichas": fichas, "explicaciones": explicaciones})
