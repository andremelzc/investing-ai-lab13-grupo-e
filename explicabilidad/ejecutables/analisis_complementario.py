# -*- coding: utf-8 -*-
"""Grupo E: cálculos de apoyo para las preguntas M2.4, M3.4, M4.1 y M4.2. Uso: python analisis_complementario.py"""
import os
import sys, json
E = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, E)
from comun_t14 import *
from sklearn.covariance import LedoitWolf
T = "FSM,BVN,SCCO,NVDA,VT,SPY,TSLA,B,GOOGL,QQQ".split(",")
tab = cargar(T)
print("VIX corte", round(float(tab[0]["^VIX"].dropna().iloc[-1]), 2))
# banda empírica M2 BVN
params = dict(n_estimators=300, max_depth=3, learning_rate=0.03, subsample=0.8, min_child_weight=20, random_state=SEMILLA, n_jobs=1)
X, c, r = variables_activo(*tab, "BVN"); d, ent, pru, _ = particion(X, c, r); V = list(X.columns); VL = ["vol_5", "vol_22", "vol_66"]
for nom, m, cols in [("xgb", XGBRegressor(**params), V), ("lin", LinearRegression(), VL)]:
    m.fit(ent[cols], ent.vol_fut); p = m.predict(pru[cols]); q = np.quantile(pru.vol_fut.values / p, [.1, .5, .9])
    hoy = float(m.predict(X.dropna().iloc[[-1]][cols])[0]) * np.sqrt(252)
    print("BVN", nom, round(hoy, 1), "banda p10/p50/p90", np.round(q * hoy, 1))
print("BVN vol22 hoy anual", round(float(X.vol_22.dropna().iloc[-1] * np.sqrt(252)), 1))
# M3.4 alternativas de mu fuera de muestra
RET = tab[0][T].pct_change().dropna(); Xs, cs, rs_ = variables_activo(*cargar(["SPY"]), "SPY"); corte = particion(Xs, cs, rs_)[2].index.min()
v = RET.loc[:corte].iloc[-756:]; mu = v.mean().values * 252; cov = LedoitWolf().fit(v.values).covariance_ * 252; f = RET.loc[corte:]
print("corte prueba", corte.date(), "sesiones fuera", len(f))
for nom, m_ in [("historica", mu), ("contraida 50%", .5 * mu + .5 * mu.mean()), ("mu igual (min. varianza)", np.full(len(T), mu.mean())), ("1/N", None)]:
    w = np.full(len(T), .1) if m_ is None else (optimizar(m_, cov) if "igual" not in nom else None)
    if w is None:
        from scipy.optimize import minimize
        s = minimize(lambda w: w @ cov @ w, np.full(10, .1), method="SLSQP", bounds=[(0, .3)] * 10, constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}], options={"ftol": 1e-12, "maxiter": 500}); w = s.x
    x = f.values @ w
    print(nom, "Sharpe fuera", round(float(x.mean() / x.std() * np.sqrt(252)), 3), "vol", round(float(x.std() * np.sqrt(252) * 100), 1))
# M4.2 señal adicional: PSI de la probabilidad predicha
for t in ["QQQ", "BVN", "NVDA"]:
    X, c, r = variables_activo(*tab, t); d, ent, pru, _ = particion(X, c, r)
    m = modelo_vol().fit(ent[V], ent.alta_vol); pe = pd.Series(m.predict_proba(ent[V])[:, 1], index=ent.index)
    qe = ent.index.to_period("Q"); u = np.quantile([psi(pe, pe[qe == q]) for q in sorted(set(qe)) if (qe == q).sum() >= 40], .9)
    pa = pd.Series(m.predict_proba(X.dropna()[V])[:, 1], index=X.dropna().index); pp = pd.Series(m.predict_proba(pru[V])[:, 1], index=pru.index)
    tasa = ent.alta_vol.mean(); al = []; deg = []
    for q in sorted(set(pru.index.to_period("Q"))):
        s = pru.index.to_period("Q") == q
        if s.sum() < 20: continue
        y = pru.alta_vol[s]; h = 1 - brier_score_loss(y, pp[s]) / brier_score_loss(y, np.full(len(y), tasa))
        if psi(pe, pa[pa.index.to_period("Q") == q]) > u: al.append(str(q))
        if h <= 0: deg.append(str(q))
    print(t, "PSI salida p90", round(float(u), 3), "alarmas", len(al), "degradados", deg, "cubiertos", [q for q in deg if q in al], "falsas", len([q for q in al if q not in deg]))
