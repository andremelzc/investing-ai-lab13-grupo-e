# -*- coding: utf-8 -*-
"""Funciones comunes de los scripts del Trabajo Grupal del Tema 14 (Investing AI). Semilla 2026.
Los scripts usan primero los 4 CSV del curso (junto al script o en la carpeta actual); si no, descargan de Yahoo Finance."""
import hashlib, itertools, json, os, sys, warnings
from math import factorial
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression, LinearRegression
from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error, r2_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import xgboost as xgb
from xgboost import XGBClassifier, XGBRegressor

warnings.filterwarnings("ignore")
SEMILLA = 2026
SUF = "_28_activos_2010-01-04_2026-11-19.csv"
ARCH = {k: f"26.11.20.{v}{SUF}" for k, v in [("cierres", "cierres_ajustados"), ("altos", "altos_ajustados"), ("bajos", "bajos_ajustados"), ("volumenes", "volumenes")]}
CONTRATO = "investing-ai-transparencia/1.0"
AVISO = "Material educativo. No es asesoría de inversión. Explicar un modelo no demuestra que acierte."
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def argumentos(defecto):
    t = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else defecto
    return [x.strip().upper() for x in t.split(",") if x.strip()]


def cargar(tickers):
    """Devuelve (cierres, altos, bajos, volumenes). CSV del curso primero; si faltan activos, Yahoo Finance."""
    aqui = os.path.dirname(os.path.abspath(__file__))
    for carpeta in (os.getcwd(), aqui, os.path.join(aqui, "..", "datos")):
        rutas = {k: os.path.join(carpeta, v) for k, v in ARCH.items()}
        if all(os.path.exists(r) for r in rutas.values()):
            tablas = [pd.read_csv(rutas[k], index_col=0, parse_dates=True) for k in ("cierres", "altos", "bajos", "volumenes")]
            # Grupo E: NVDA, VT, TSLA y GOOGL no están en los 28 activos; se agregan desde los CSV de preparar_datos_grupoE.py
            for i, k in enumerate(("cierres", "altos", "bajos", "volumenes")):
                extra = os.path.join(carpeta, f"grupoE_extra_{k}.csv")
                if os.path.exists(extra):
                    tablas[i] = tablas[i].join(pd.read_csv(extra, index_col=0, parse_dates=True))
            if all(t in tablas[0].columns for t in tickers):
                print("Datos: CSV del curso (cierre del 19-nov-2026)")
                return tablas
    import yfinance as yf
    pedidos = sorted(set(tickers) | {"^VIX"})
    d = yf.download(pedidos, start="2010-01-01", end="2026-11-20", auto_adjust=True, progress=False)
    print("Datos: descarga de Yahoo Finance (pueden diferir en centésimas)")
    return [d[c] for c in ("Close", "High", "Low", "Volume")]


def variables_activo(cierres, altos, bajos, volumenes, ticker):
    """Las 12 variables causales del Tema 13."""
    cierre = cierres[ticker].dropna()
    alto, bajo, volumen = altos[ticker].reindex(cierre.index), bajos[ticker].reindex(cierre.index), volumenes[ticker].reindex(cierre.index)
    vix = cierres["^VIX"].reindex(cierre.index).ffill()
    r = np.log(cierre).diff() * 100
    X = pd.DataFrame({"ret_1": r, "ret_5": r.rolling(5).sum(), "ret_22": r.rolling(22).sum(), "vol_5": r.rolling(5).std(),
                      "vol_22": r.rolling(22).std(), "vol_66": r.rolling(66).std(), "vix": vix, "d_vix": vix.diff(5),
                      "parkinson": (np.log(alto / bajo) / np.sqrt(4 * np.log(2)) * 100).rolling(5).mean(),
                      "dist_sma50": (cierre / cierre.rolling(50).mean() - 1) * 100,
                      "rango_22": (cierre - bajo.rolling(22).min()) / (alto.rolling(22).max() - bajo.rolling(22).min()),
                      "d_volumen": np.log(volumen / volumen.rolling(22).mean())}).replace([np.inf, -np.inf], np.nan).loc["2012-01-01":]
    return X, cierre, r


def particion(X, cierre, r, H=22):
    """Objetivos y división cronológica con embargo del Tema 13."""
    y_dir5 = (cierre.shift(-5) / cierre > 1).astype(float)
    vol_fut = r.shift(-22).rolling(22).std()
    caida = pd.concat([cierre.shift(-k) / cierre - 1 for k in range(1, 11)], axis=1).min(axis=1)
    datos = X.join(y_dir5.rename("dir5")).join(vol_fut.rename("vol_fut")).join(caida.rename("caida")).dropna()
    corte = int(len(datos) * 0.7)
    ent, pru = datos.iloc[: corte - H].copy(), datos.iloc[corte:].copy()
    umbral = ent["vol_fut"].quantile(0.70)
    for t in (ent, pru):
        t["alta_vol"] = (t["vol_fut"] > umbral).astype(int)
    return datos, ent, pru, float(umbral)


def modelo_vol():
    """XGBoost con parámetros fijos y moderados (rápido para varios activos)."""
    return XGBClassifier(n_estimators=150, learning_rate=0.03, max_depth=2, subsample=0.8, min_child_weight=20, random_state=SEMILLA, n_jobs=1)


def shap_arboles(modelo, X):
    c = modelo.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)
    return pd.DataFrame(c[:, :-1], index=X.index, columns=X.columns), float(c[0, -1])


def sigmoide(z):
    return 1 / (1 + np.exp(-z))


def ic_bloques(estadistico, n, bloque=22, reps=1000, semilla=SEMILLA):
    r = np.random.default_rng(semilla); vals = []
    for _ in range(reps):
        idx = np.concatenate([np.arange(i, i + bloque) for i in r.integers(0, n - bloque + 1, int(np.ceil(n / bloque)))])[:n]
        v = estadistico(idx)
        if v is not None:
            vals.append(v)
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def ic_auc(y, p):
    y, p = np.asarray(y), np.asarray(p)
    return ic_bloques(lambda i: roc_auc_score(y[i], p[i]) if len(np.unique(y[i])) == 2 else None, len(y))


def huella(texto):
    return hashlib.sha256(texto if isinstance(texto, bytes) else str(texto).encode()).hexdigest()


def ficha(id_, nombre, familia, metrica, valor, ref_nombre, ref_valor, veredicto, ic=None, version=""):
    m = {"nombre": metrica, "valor": round(float(valor), 4)}
    if ic:
        m["ic95"] = [round(float(ic[0]), 4), round(float(ic[1]), 4)]
    return {"id": id_, "nombre": nombre, "familia": familia, "metrica": m, "referencia": {"nombre": ref_nombre, "valor": round(float(ref_valor), 4)},
            "veredicto": veredicto, "version": version or huella(id_ + str(valor))[:12]}


def lista(serie, k=None):
    s = serie.reindex(serie.abs().sort_values(ascending=False).index)
    return [{"variable": a, "valor": round(float(b), 6)} for a, b in (s if k is None else s.head(k)).items()]


def psi(ref, act, k=10):
    bordes = np.unique(np.quantile(ref, np.linspace(0, 1, k + 1))); bordes[0], bordes[-1] = -np.inf, np.inf
    p = np.clip(np.histogram(ref, bordes)[0] / len(ref), 1e-4, None); q = np.clip(np.histogram(act, bordes)[0] / len(act), 1e-4, None)
    return float(np.sum((q - p) * np.log(q / p)))


def optimizar(mu, cov, tope=0.30):
    from scipy.optimize import minimize
    k = len(mu); tope = max(tope, 1 / k)
    sol = minimize(lambda w: -(w @ mu) / np.sqrt(w @ cov @ w), np.full(k, 1 / k), method="SLSQP", bounds=[(0, tope)] * k,
                   constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}], options={"maxiter": 300, "ftol": 1e-10})
    w = np.clip(sol.x, 0, None)
    return w / w.sum()


def shapley_sharpe(mu, cov, tope=0.30):
    """Shapley exacto: v(S) = Sharpe máximo alcanzable optimizando solo el subconjunto S."""
    n = len(mu)
    v = {(): 0.0}
    for k in range(1, n + 1):
        for S in itertools.combinations(range(n), k):
            i = list(S); w = optimizar(mu[i], cov[np.ix_(i, i)], tope)
            v[S] = float((w @ mu[i]) / np.sqrt(w @ cov[np.ix_(i, i)] @ w))
    phi = np.zeros(n)
    for i in range(n):
        for S, vs in v.items():
            if i not in S:
                phi[i] += factorial(len(S)) * factorial(n - len(S) - 1) / factorial(n) * (v[tuple(sorted(S + (i,)))] - vs)
    return phi, v[tuple(range(n))]


def guardar(ruta, obj):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, allow_nan=False)
    print("Escrito:", ruta)
