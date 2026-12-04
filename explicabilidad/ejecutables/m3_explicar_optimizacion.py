# -*- coding: utf-8 -*-
"""Misión 3 (TG14): explicar la OPTIMIZACIÓN del portafolio (Euler, Shapley exacto, fragilidad) con su prueba fuera de muestra.
Uso: python m3_explicar_optimizacion.py BVN,FSM,SCCO,BHP,B,AAPL,JPM,XOM,KO,PFE     (de 4 a 12 activos)  Salida: m3_optimizacion.json"""
from comun_t14 import *
from sklearn.covariance import LedoitWolf

port = argumentos("FSM,BVN,SCCO,NVDA,VT,SPY,TSLA,B,GOOGL,QQQ")   # (a) portafolio del Grupo E
if not 4 <= len(port) <= 12:
    raise SystemExit("Use de 4 a 12 activos (Shapley exacto crece como 2^n).")
cierres = cargar(port + ["SPY"])[0]
RET = cierres[port].pct_change().dropna()
X, c_spy, r_spy = variables_activo(*cargar(["SPY"]), "SPY")
corte = particion(X, c_spy, r_spy)[2].index.min()          # inicio de la prueba del Tema 13


def estimar(v):
    return v.mean().values * 252, LedoitWolf().fit(v.values).covariance_ * 252


mu_p, cov_p = estimar(RET.loc[:corte].iloc[-756:])
fuera = RET.loc[corte:]
mu, cov = estimar(RET.iloc[-756:])
n = len(port)


def min_vol(cv, tope):
    from scipy.optimize import minimize
    k = len(cv); tope = max(tope, 1 / k)
    sol = minimize(lambda w: w @ cv @ w, np.full(k, 1 / k), method="SLSQP", bounds=[(0, tope)] * k,
                   constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}], options={"maxiter": 300, "ftol": 1e-12})
    w = np.clip(sol.x, 0, None)
    return w / w.sum()


def shapley_min_vol(cv, tope):
    """(c) v(S) = vol. del activo más volátil - vol. mínima alcanzable con S; v(vacío) = 0. La constante no cambia el ranking."""
    ref = float(np.sqrt(np.diag(cv)).max()); v = {(): 0.0}
    for k in range(1, n + 1):
        for S in itertools.combinations(range(n), k):
            c = cv[np.ix_(S, S)]; w = min_vol(c, tope)
            v[S] = ref - float(np.sqrt(w @ c @ w))
    phi = np.zeros(n)
    for i in range(n):
        for S, vs in v.items():
            if i not in S:
                phi[i] += factorial(len(S)) * factorial(n - len(S) - 1) / factorial(n) * (v[tuple(sorted(S + (i,)))] - vs)
    return phi, v[tuple(range(n))], ref


fichas, optim, resumen = [], [], {}
for tope in (0.30, 0.20, 0.40):                          # (b) topes de 20 % y 40 % además del 30 % base
    w_ms = optimizar(mu_p, cov_p, tope)
    oos = []
    for nombre, w_ in [("Máximo Sharpe", w_ms), ("1/N", np.full(n, 1 / n))]:
        rr = fuera.values @ w_
        oos.append({"cartera": nombre, "Sharpe en la estimación": round(float((w_ @ mu_p) / np.sqrt(w_ @ cov_p @ w_)), 4),
                    "Sharpe fuera": round(float(rr.mean() / rr.std() * np.sqrt(252)), 4)})
    w = optimizar(mu, cov, tope)
    vol = float(np.sqrt(w @ cov @ w)); ret = float(w @ mu)
    rc = w * (cov @ w) / vol
    phi, v_total = shapley_sharpe(mu, cov, tope)
    phi_v, v_vol, ref = shapley_min_vol(cov, tope)
    for etiqueta, suma, total in [("Sharpe", phi.sum(), v_total), ("menor volatilidad", phi_v.sum(), v_vol)]:
        if abs(suma - total) > 1e-6:                      # bloque alt: no se exporta si no cuadra
            raise SystemExit(f"Shapley ({etiqueta}, tope {tope:.0%}) = {suma} ≠ v(todos) = {total}; no se exporta")
    rs = np.random.default_rng(SEMILLA)
    ee = np.sqrt(np.diag(cov) / 3)
    sim = np.array([optimizar(mu + rs.normal(0, ee), cov, tope) for _ in range(300)])
    p5, p95 = np.percentile(sim, 5, axis=0) * 100, np.percentile(sim, 95, axis=0) * 100
    tabla = pd.DataFrame({"peso %": w * 100, "retorno pp": w * mu * 100, "riesgo pp": rc * 100, "Shapley Sharpe": phi, "Shapley menor vol": phi_v,
                          "rank Sharpe": pd.Series(phi).rank(ascending=False).astype(int).values,
                          "rank vol": pd.Series(phi_v).rank(ascending=False).astype(int).values,
                          "p5 %": p5, "p95 %": p95, "error est. mu pp": ee * 100}, index=port)
    resumen[tope] = tabla
    print(f"\n=== Tope {tope:.0%}")
    print(tabla.sort_values("peso %", ascending=False).round(3).to_string())
    print(f"Sharpe {ret/vol:.4f} | Σ Shapley {phi.sum():.4f} = v(todos) {v_total:.4f} | Σ riesgo {rc.sum()*100:.4f} = volatilidad {vol*100:.4f}")
    print(f"Juego menor volatilidad: Σ Shapley {phi_v.sum():.4f} = v(todos) {v_vol:.4f} (referencia {ref*100:.2f} %)")
    print(pd.DataFrame(oos).to_string(index=False))
    mejor = oos[0]["Sharpe fuera"] > oos[1]["Sharpe fuera"]
    id_ = "maxsharpe_grupo" if tope == 0.30 else f"maxsharpe_grupo_tope{int(tope*100)}"
    activos = [{"activo": a, "peso_pct": round(float(w[i] * 100), 4), "contrib_riesgo_pp": round(float(rc[i] * 100), 5), "contrib_retorno_pp": round(float(w[i] * mu[i] * 100), 5),
                "shapley_sharpe": round(float(phi[i]), 6), "shapley_menor_vol": round(float(phi_v[i]), 6), "p5_peso_pct": round(float(p5[i]), 2), "p95_peso_pct": round(float(p95[i]), 2)}
               for i, a in enumerate(port)]
    fichas.append(ficha(id_, f"Portafolio del Grupo E ({n} activos) · máximo Sharpe, tope {tope:.0%}", "optimizacion", "Sharpe fuera de muestra", oos[0]["Sharpe fuera"], "1/N",
                        oos[1]["Sharpe fuera"], "con señal: supera a 1/N fuera de muestra" if mejor else "sin señal demostrada: no supera a 1/N fuera de muestra",
                        version=huella(id_ + str(w.round(6).tolist()))[:12]))
    optim.append({"id": id_, "nombre": f"Portafolio del Grupo E · máximo Sharpe (tope {tope:.0%})", "ventana": "756 sesiones", "sharpe": round(ret / vol, 4),
                  "valor_juego": round(v_total, 4), "valor_juego_menor_vol": round(v_vol, 6), "retorno_pct": round(ret * 100, 4), "volatilidad_pct": round(vol * 100, 4), "activos": activos,
                  "definicion_shapley": "v(S) = Sharpe máximo al optimizar solo los activos de S.",
                  "definicion_shapley_menor_vol": "v(S) = volatilidad del activo más volátil menos la volatilidad mínima alcanzable con S; v(vacío)=0.",
                  "origen_mu": "media histórica anualizada de 756 sesiones (no usa pronósticos ni CAPM)", "fuera_de_muestra": oos})
print("\n(b) Comparación entre topes")
for col in ("peso %", "riesgo pp", "Shapley Sharpe"):
    print(f"\n{col}")
    print(pd.DataFrame({f"tope {int(k*100)}%": resumen[k][col] for k in (0.20, 0.30, 0.40)}).round(3).to_string())
guardar("m3_optimizacion.json", {"contrato": CONTRATO, "origen": "TG14 Misión 3", "corte": str(RET.index[-1].date()), "aviso": AVISO,
                                 "fichas": fichas, "optimizacion": optim})
