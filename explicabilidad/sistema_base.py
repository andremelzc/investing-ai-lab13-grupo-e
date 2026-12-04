# -*- coding: utf-8 -*-
"""Explica TODOS los modelos del sistema base en Modo real: 18 clasificadores, 18 regresores y las carteras del optimizador.

Reentrena cada modelo con el código del pipeline (sin modificarlo) sobre data_real/, mide su desempeño en la prueba externa
y exporta data_explica/sistema_base.json con el contrato investing-ai-transparencia/1.0.

Uso (desde la raíz del repo, con las librerías de pipeline/requirements.txt y explicabilidad/requirements-base.txt):
    python explicabilidad/sistema_base.py
"""
import hashlib
import itertools
import json
import sys
import time
from math import lgamma
from pathlib import Path

import numpy as np
import pandas as pd
import shap
import torch
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf
from sklearn.metrics import roc_auc_score
from sklearn.multioutput import MultiOutputRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.base import clone
from threadpoolctl import threadpool_limits

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "explicabilidad" / "ejecutables"))
from pipeline.modelos import CLAS, REG, DL, H, algoritmos          # noqa: E402
from pipeline.modelos_dl import fit as ajustar_red, escalar          # noqa: E402
from pipeline.variables import construir, indices, filas             # noqa: E402
from validar_contrato_transparencia import validar                   # noqa: E402

SEMILLA = 2026
AVISO = "Material educativo. No es asesoría de inversión. Explicar un modelo no demuestra que acierte."
M_MUESTRAS = 128          # permutaciones del Shapley aproximado
FILAS_PERM = 1500         # filas de la prueba usadas en la importancia por permutación
REPETICIONES = 5
RF, TOPE = 0.04, 0.25
PESO_MINIMO = 0.001      # pesos menores (residuo numérico del optimizador) se omiten y el resto se renormaliza
LINEALES = {"Regresion logistica", "Regresion lineal", "Ridge", "Lasso", "Elastic Net"}
ARBOLES = {"Arbol de decision", "Random Forest", "Extra Trees", "Gradient Boosting", "XGBoost", "LightGBM"}


def leer(ruta):
    return json.loads((RAIZ / ruta).read_text(encoding="utf-8"))


def huella(*partes):
    h = hashlib.sha256()
    for p in partes:
        h.update(p if isinstance(p, bytes) else str(p).encode())
    return h.hexdigest()


def ic_bloques(estadistico, n, bloque, reps=500):
    r = np.random.default_rng(SEMILLA)
    vals = []
    for _ in range(reps):
        idx = np.concatenate([np.arange(i, i + bloque) for i in r.integers(0, n - bloque + 1, int(np.ceil(n / bloque)))])[:n]
        v = estadistico(idx)
        if v is not None:
            vals.append(v)
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


# ───────────────────────── Datos ─────────────────────────
def vix(fechas, corte):
    cache = RAIZ / "explicabilidad" / "salidas" / f"vix-{corte}.json"
    if cache.exists():
        s = pd.Series(json.loads(cache.read_text()))
        s.index = pd.to_datetime(s.index)
    else:
        import yfinance as yf
        fin = (pd.Timestamp(corte) + pd.Timedelta(days=1)).date().isoformat()
        d = yf.Ticker("^VIX").history(start="2010-01-01", end=fin, auto_adjust=True, actions=False, timeout=30)
        if d.empty:
            raise SystemExit("No se pudo descargar ^VIX; no se genera nada")
        s = d["Close"]
        s.index = pd.to_datetime(s.index.date)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({str(k.date()): float(v) for k, v in s.items()}))
    s = s.reindex(fechas).ffill(limit=2)
    if s.iloc[-300:].isna().any():
        raise SystemExit("^VIX incompleto; no se genera nada")
    return s


def cargar():
    meta = leer("data_real/meta.json")
    universo = leer("data/01_universo_tickers.json")
    c = leer("data_real/cierres_historicos.json")
    panel = pd.DataFrame(c["cierres"], index=pd.to_datetime(c["fechas"]))[[a["ticker"] for a in universo]].astype(float)
    panel = panel.dropna()
    datos = {}
    for t in panel:
        p = leer(f"data_real/precios/{t}.json")
        datos[t] = pd.DataFrame({"v": p["v"]}, index=pd.to_datetime(p["fechas"])).reindex(panel.index).astype(float)
    datos["^VIX"] = pd.DataFrame({"c": vix(panel.index, meta["fecha_corte"])})
    return meta, universo, panel, datos


# ───────────────────────── Modelos ─────────────────────────
class Predictor:
    """Envuelve un modelo entrenado. Recibe variables SIN escalar con forma (n, ventana, variables)."""

    def __init__(self, nombre, clas, modelo, escalador, es_red):
        self.nombre, self.clas, self.modelo, self.escalador, self.es_red = nombre, clas, modelo, escalador, es_red
        self.ventana = 60 if es_red else 1

    def tipo(self):
        if not self.es_red and self.nombre in LINEALES:
            return "lineal"
        if not self.es_red and self.nombre in ARBOLES:
            return "arbol"
        return "muestreo"

    def escalado(self, W):
        n, L, F = W.shape
        return self.escalador.transform(W.reshape(-1, F)).reshape(n, L, F)

    def predecir(self, W):
        """Probabilidad de SUBE, o retorno logarítmico a 30 sesiones."""
        Z = self.escalado(W)
        if self.es_red:
            salidas = []
            with torch.no_grad():
                for i in range(0, len(Z), 2048):
                    o = self.modelo(torch.from_numpy(Z[i:i + 2048].astype(np.float32)))
                    salidas.append((o.sigmoid()[:, 0] if self.clas else o[:, -1] / 10).numpy())
            return np.concatenate(salidas).astype(float)
        Z = Z[:, 0]
        if self.clas:
            return self.modelo.predict_proba(Z)[:, 1]
        return self.modelo.estimators_[-1].predict(Z)          # solo el horizonte de 30 sesiones (mismo valor, menos cálculo)

    def estimador(self):
        return self.modelo if self.clas or self.es_red else self.modelo.estimators_[-1]


def entrenar_ml(base, nombre, clas, x, y, dias):
    """Mismos pasos que pipeline.modelos.ajustar_ml, conservando el modelo."""
    fs = filas(dias, x.shape[1])
    if nombre in ("SVC (kernel RBF)", "SVR (RBF)", "k-vecinos (kNN)"):
        fs = fs[-12000:]
    xx, yy = x[fs[:, 0], fs[:, 1]], y[fs[:, 0], fs[:, 1]]
    esc = StandardScaler().fit(xx)
    modelo = clone(base) if clas else MultiOutputRegressor(clone(base), n_jobs=1)
    with threadpool_limits(limits=4):
        modelo.fit(esc.transform(xx), (yy[:, -1] > 0).astype(int) if clas else yy[:, H])
    return Predictor(nombre, clas, modelo, esc, False)


def entrenar_dl(tipo, nombre, clas, x, y, train, all_days, epocas):
    """Mismos pasos que pipeline.modelos_dl.ajustar_dl: (modelo de la prueba externa, modelo vigente)."""
    val = train[-126:]
    interno = train[train < val[0] - 30]
    esc, z = escalar(x, interno)
    modelo, elegidas = ajustar_red(tipo, z, y, interno, clas, epocas, val)
    modelo.eval()
    ev = Predictor(nombre, clas, modelo, esc, True)
    esc2, z2 = escalar(x, all_days)
    final, _ = ajustar_red(tipo, z2, y, all_days, clas, elegidas)
    final.eval()
    return ev, Predictor(nombre, clas, final, esc2, True)


def muestras(x, dias_activos, ventana):
    return np.stack([x[d - ventana + 1:d + 1, t] for d, t in dias_activos]).astype(float)


# ───────────────────────── Explicación ─────────────────────────
def shap_muestreo(f, X, fondo):
    """Shapley por muestreo de permutaciones (aproximado). Suma exactamente salida - base."""
    r = np.random.default_rng(SEMILLA)
    M, F = len(fondo), X.shape[2]
    ordenes = np.array([r.permutation(F) for _ in range(M)])
    base = float(f(fondo).mean())
    phis = np.zeros((len(X), F))
    for i, fila in enumerate(X):
        camino = np.repeat(fondo[:, None, :, :], F + 1, axis=1)          # (M, F+1, L, F)
        for m in range(M):
            for k, var in enumerate(ordenes[m]):
                camino[m, k + 1:, :, var] = fila[:, var]
        v = f(camino.reshape(-1, *X.shape[1:])).reshape(M, F + 1)
        dif = np.diff(v, axis=1)
        for m in range(M):
            phis[i, ordenes[m]] += dif[m]
        phis[i] /= M
    return phis, np.full(len(X), base)


def explicar(p, X, referencia):
    """(contribuciones, base, salida en el espacio de la explicación, unidades, método, exacto)."""
    tipo = p.tipo()
    if tipo == "lineal":
        est, Z = p.estimador(), p.escalado(X)[:, 0]
        media = p.escalado(referencia)[:, 0].mean(axis=0)
        coef = np.ravel(est.coef_).astype(float)
        b0 = float(np.ravel(est.intercept_)[0])
        phi = (Z - media) * coef
        base = np.full(len(X), b0 + float(coef @ media))
        salida = Z @ coef + b0
        return phi, base, salida, "log-odds" if p.clas else "retorno log 30 sesiones", "SHAP lineal exacto", True
    if tipo == "arbol":
        est, Z = p.estimador(), p.escalado(X)[:, 0]
        if p.nombre == "XGBoost":
            import xgboost as xgb
            c = est.get_booster().predict(xgb.DMatrix(Z), pred_contribs=True)
            phi, base = c[:, :-1].astype(float), c[:, -1].astype(float)
            salida = est.predict(Z, output_margin=True).astype(float)
            unidades = "log-odds" if p.clas else "retorno log 30 sesiones"
        elif p.nombre == "LightGBM":
            c = est.booster_.predict(Z, pred_contrib=True)
            phi, base = c[:, :-1], c[:, -1]
            salida = est.booster_.predict(Z, raw_score=True)
            unidades = "log-odds" if p.clas else "retorno log 30 sesiones"
        else:
            ex = shap.TreeExplainer(est)
            v = ex.shap_values(Z, check_additivity=False)
            esperado = np.ravel(ex.expected_value)
            if isinstance(v, list):
                v = v[1]
            v = np.asarray(v, dtype=float)
            if v.ndim == 3:
                v = v[:, :, 1]
            phi, base = v, np.full(len(X), float(esperado[-1]))
            if p.clas and p.nombre == "Gradient Boosting":
                salida, unidades = est.decision_function(Z), "log-odds"
            elif p.clas:
                salida, unidades = est.predict_proba(Z)[:, 1], "probabilidad"
            else:
                salida, unidades = est.predict(Z), "retorno log 30 sesiones"
        return phi, base, np.asarray(salida, dtype=float), unidades, "TreeSHAP exacto", True
    r = np.random.default_rng(SEMILLA)
    fondo = referencia[r.choice(len(referencia), M_MUESTRAS, replace=False)]
    phi, base = shap_muestreo(p.predecir, X, fondo)
    return (phi, base, p.predecir(X), "probabilidad" if p.clas else "retorno log 30 sesiones",
            f"Shapley por muestreo de permutaciones, aproximado ({M_MUESTRAS} permutaciones)", False)


def permutacion(p, W, real, grupos):
    """Caída de AUC o aumento del error (pp) al permutar cada variable y cada grupo, en la prueba externa."""
    r = np.random.default_rng(SEMILLA)

    def calidad(M):
        s = p.predecir(M)
        if p.clas:
            return roc_auc_score(real > 0, s)
        return -float(np.mean(np.abs(np.expm1(s) - np.expm1(real))) * 100)

    ref = calidad(W)

    def caida(cols):
        total = 0.0
        for _ in range(REPETICIONES):
            M = W.copy()
            M[:, :, cols] = W[r.permutation(len(W))][:, :, cols]
            total += ref - calidad(M)
        return float(total / REPETICIONES)

    individual = [caida([j]) for j in range(W.shape[2])]
    return individual, {g: caida(c) for g, c in grupos.items()}


def ordenar(nombres, valores, k=None, clave="variable"):
    pares = sorted(zip(nombres, valores), key=lambda a: -abs(a[1]))
    return [{clave: n, "valor": round(float(v), 6)} for n, v in pares[:k]]


def agrupar(nombres):
    def de(n):
        if n.startswith("logret"):
            return "retornos"
        if n in ("vol_21", "vol_63"):
            return "volatilidad"
        if n in ("rsi14", "macd", "media_50", "media_200"):
            return "técnicos"
        if n == "volumen_z":
            return "volumen"
        if n in ("beta63", "corr63", "spy_ret21", "spy_vol21"):
            return "mercado"
        if n.startswith("vix"):
            return "VIX"
        return "grupo del activo"
    grupos = {}
    for j, n in enumerate(nombres):
        grupos.setdefault(de(n), []).append(j)
    return grupos


def modelos(meta, panel, universo, datos):
    x, y, nombres = construir(universo, datos, panel)
    train, test, todos, actual = indices(x, y)
    tickers = list(panel)
    n = len(tickers)
    grupos = agrupar(nombres)
    pub = {"c": leer("data_real/05_clasificadores_binarios.json"), "r": leer("data_real/06_regresores_precio_30d.json")}
    fecha = str(panel.index[-1].date())
    epocas = int(meta["metodologia"].get("epocas_max_dl", 3))
    datos_hash = huella(x.tobytes())
    r = np.random.default_rng(SEMILLA)
    f_test = filas(test, n)
    sub = np.sort(r.choice(len(f_test), min(FILAS_PERM, len(f_test)), replace=False))
    f_ref = filas(todos, n)
    f_ref = f_ref[np.sort(r.choice(len(f_ref), 600, replace=False))]
    real = y[f_test[:, 0], f_test[:, 1], -1].astype(float).reshape(len(test), n)
    fichas, explicaciones, reproduccion = [], [], []
    for clas in (True, False):
        lista = (CLAS if clas else REG) + DL
        bases = algoritmos(clas)
        publicado = pub["c" if clas else "r"]
        for i, nombre in enumerate(lista):
            t0 = time.monotonic()
            if i < 11:
                evaluado = entrenar_ml(bases[i], nombre, clas, x, y, train)
                vigente = entrenar_ml(bases[i], nombre, clas, x, y, todos)
            else:
                evaluado, vigente = entrenar_dl(i - 11, nombre, clas, x, y, train, todos, epocas)
            id_ = f"base_{'clas' if clas else 'reg'}_{i:02d}"
            titulo = f"{nombre} · {'SUBE/BAJA a 30 sesiones' if clas else 'precio a 30 sesiones'}"
            version = huella(id_, nombre, datos_hash, fecha)[:12]
            # desempeño en la prueba externa
            pred = evaluado.predecir(muestras(x, f_test, evaluado.ventana)).reshape(len(test), n)
            fila_pub = publicado["modelos"][i]
            assert fila_pub["modelo"] == nombre, (fila_pub["modelo"], nombre)
            if clas:
                yb = (real > 0).astype(int)
                valor = float(roc_auc_score(yb.ravel(), pred.ravel()))
                ic = ic_bloques(lambda d: roc_auc_score(yb[d].ravel(), pred[d].ravel()) if len(np.unique(yb[d])) == 2 else None, len(test), 30)
                veredicto = "con señal en la prueba (IC sobre 0,50)" if ic[0] > 0.5 else "sin señal demostrada (el IC no supera 0,50)"
                metrica, referencia = ("AUC prueba externa", valor), ("azar", 0.5)
                publicado_valor = fila_pub["auc"]
                extra = f"Tasa base de SUBE en la prueba: {yb.mean():.3f}."
            else:
                er, ep = np.abs(np.expm1(pred) - np.expm1(real)), np.abs(np.expm1(real))
                valor = float((1 - er.mean() / ep.mean()) * 100)
                ic = ic_bloques(lambda d: 100 * (1 - er[d].mean() / ep[d].mean()), len(test), 30)
                veredicto = "con señal frente a la persistencia (IC sobre 0)" if ic[0] > 0 else "sin señal demostrada (el IC no supera 0)"
                metrica, referencia = ("mejora del error frente a persistencia %", valor), ("persistencia", 0.0)
                publicado_valor = fila_pub["mejora_vs_persistencia_pct"]
                extra = f"R² de retornos a 30 sesiones: {1 - ((np.expm1(pred) - np.expm1(real)) ** 2).sum() / ((np.expm1(real) - np.expm1(real).mean()) ** 2).sum():.3f}."
            fichas.append({"id": id_, "nombre": titulo, "familia": "clasificacion" if clas else "regresion",
                           "metrica": {"nombre": metrica[0], "valor": round(metrica[1], 4), "ic95": [round(ic[0], 4), round(ic[1], 4)]},
                           "referencia": {"nombre": referencia[0], "valor": referencia[1]}, "veredicto": veredicto, "version": version})
            # explicación local del modelo vigente en cada activo
            X = muestras(x, [(actual[0], t) for t in range(n)], vigente.ventana)
            ref = muestras(x, f_ref, vigente.ventana)
            phi, base, salida, unidades, metodo, exacto = explicar(vigente, X, ref)
            error = float(np.abs(base + phi.sum(axis=1) - salida).max())
            if error > 1e-3:
                raise SystemExit(f"{nombre}: la explicación no suma (error {error:.2e}); no se exporta")
            vivo = vigente.predecir(X)
            escala = 1.0 if clas else 100.0
            if not clas:
                unidades = "retorno logarítmico a 30 sesiones, en %"
            locales = []
            for j, t in enumerate(tickers):
                loc = {"activo": t, "fecha": fecha, "base": round(float(base[j]) * escala, 6), "salida": round(float(salida[j]) * escala, 6),
                       "contribuciones": ordenar(nombres, phi[j] * escala)}
                if clas:
                    loc["probabilidad"] = round(float(vivo[j]), 4)
                    otro = publicado["predicciones"][t]["modelos"][i]["prob_sube"]
                    reproduccion.append(("clasificacion", nombre, abs(float(vivo[j]) - otro)))
                else:
                    pr = publicado["predicciones"][t]
                    precio = pr["precio_ultimo"] * float(np.exp(vivo[j]))
                    loc["precio_modelo"] = round(precio, 4)
                    loc["banda"] = {"mediana": pr["ensamble_mediana"][-1], "p10": pr["banda_p10"][-1], "p90": pr["banda_p90"][-1],
                                    "cono_inf": pr["cono_volatilidad_inf"][-1], "cono_sup": pr["cono_volatilidad_sup"][-1]}
                    reproduccion.append(("regresion", nombre, abs(precio / pr["modelos"][i]["precios"][-1] - 1)))
                locales.append(loc)
            # importancia por permutación en la prueba externa
            W = muestras(x, f_test[sub], evaluado.ventana)
            ind, gr = permutacion(evaluado, W, real.ravel()[sub], grupos)
            explicaciones.append({
                "id": id_, "familia": "clasificacion" if clas else "regresion", "nombre": titulo, "unidades": unidades,
                "metodo": metodo, "exacto": exacto, "locales": locales,
                "global": ordenar(nombres, np.abs(phi).mean(axis=0) * escala, 10),
                "permutacion": ordenar(nombres, ind, 10),
                "permutacion_grupos": ordenar(list(gr), list(gr.values()), None, "grupo"),
                "nota": f"{extra} Importancia global: media de |contribución| en los {n} activos al corte. Permutación: "
                        f"{'caída del AUC' if clas else 'aumento del error en puntos porcentuales'} en {len(sub)} filas de la prueba externa. "
                        f"Valor publicado por el sistema base: {publicado_valor:.4f}."})
            print(f"{id_} {nombre}: {metrica[1]:.4f} (publicado {publicado_valor:.4f}) | {metodo} | suma {error:.1e} | {time.monotonic() - t0:.0f} s", flush=True)
    resumen = {}
    for familia, clave in (("clasificacion", "max_diferencia_probabilidad"), ("regresion", "max_diferencia_relativa_precio")):
        d = [v for f, _, v in reproduccion if f == familia]
        resumen[clave] = round(float(max(d)), 6)
        resumen[clave.replace("max", "mediana")] = round(float(np.median(d)), 6)
    return fichas, explicaciones, resumen


# ───────────────────────── Optimizador ─────────────────────────
def mu_cov(panel, c05, c06):
    """Misma construcción de μ y Σ que pipeline.optimizador."""
    ts = list(panel)
    ret = panel.pct_change().iloc[-252:].to_numpy()
    cov = LedoitWolf().fit(ret).covariance_ * 252
    spy = ret[:, ts.index("SPY")]
    beta = np.array([np.cov(ret[:, i], spy, ddof=0)[0, 1] / np.var(spy) for i in range(len(ts))])
    r = np.array([c06["predicciones"][t]["retorno_proyectado_30d_pct"] / 100 for t in ts])
    mu = 0.5 * np.clip(np.expm1(np.log1p(r) * 252 / 30), -0.5, 0.8) + 0.5 * (RF + beta * 0.05)
    return mu, cov


def carteras(c07, c08):
    """Las siete carteras que se explican, con la regla que elige cada una."""
    mejor = lambda lista: max(lista, key=lambda p: p["sharpe"])["pesos"]
    res = {"markowitz_universo": ("Markowitz, universo completo · máximo Sharpe", mejor(c07["markowitz_universo_completo"]), None),
           "markowitz_elegibles": ("Markowitz, elegibles · máximo Sharpe", mejor(c07["markowitz_elegibles"]), c07["elegibles"]),
           "nsga2": ("NSGA-II · máximo Sharpe del frente", mejor(c07["nsga2_elegibles"]), c07["elegibles"]),
           "nsga3": ("NSGA-III · máximo Sharpe del frente", mejor(c07["nsga3_elegibles"]), c07["elegibles"])}
    for nivel in c08["niveles"]:
        pesos = {a["ticker"]: a["peso_pct"] / 100 for a in nivel["detalle_activos"] if a["peso_pct"] > 0}
        res["nivel_" + nivel["nivel"].lower()] = (f"Portafolio {nivel['nivel']} ({nivel['origen']})", pesos, c07["elegibles"])
    return res


def shapley_sharpe(w, mu, cov):
    """Shapley exacto con v(S) = Sharpe de la subcartera S con sus pesos renormalizados; v(vacío) = 0."""
    k = len(w)
    if k > 22:
        raise SystemExit("Demasiados activos para el Shapley exacto")
    N = 1 << k
    v = np.zeros(N)
    for ini in range(0, N, 1 << 15):
        ids = np.arange(ini, min(N, ini + (1 << 15)))
        M = ((ids[:, None] >> np.arange(k)) & 1).astype(float) * w
        s = M.sum(axis=1)
        ok = s > 0
        M = M[ok] / s[ok, None]
        v[ids[ok]] = (M @ mu - RF) / np.sqrt(np.einsum("bi,ij,bj->b", M, cov, M))
    ids = np.arange(N)
    tam = ((ids[:, None] >> np.arange(k)) & 1).sum(axis=1)
    peso = np.array([np.exp(lgamma(s + 1) + lgamma(k - s) - lgamma(k + 1)) if s < k else 0.0 for s in range(k + 1)])
    phi = np.array([float(np.sum(peso[tam[sin]] * (v[sin | (1 << i)] - v[sin]))) for i in range(k) for sin in [ids[(ids >> i) & 1 == 0]]])
    return phi, float(v[N - 1])


def max_sharpe(mu, cov, inicio):
    k = len(mu)
    s = minimize(lambda w: -(w @ mu - RF) / np.sqrt(w @ cov @ w), inicio, method="SLSQP", bounds=[(0, TOPE)] * k,
                 constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}], options={"maxiter": 200})
    w = np.clip(s.x, 0, None)
    return w / w.sum()


def fuera_de_muestra(panel):
    """Cada corte mensual publicado se evalúa en las sesiones siguientes, hasta el corte posterior."""
    indice = leer("data_real/cortes/index.json")
    fechas = [pd.Timestamp(f) for f in indice["cortes"]] + [panel.index[-1]]
    ret = panel.pct_change()
    series = {}
    for ini, fin in zip(fechas[:-1], fechas[1:]):
        base = f"data_real/cortes/{ini.date()}/"
        c = carteras(leer(base + "07_optimizador_markowitz_nsga.json"), leer(base + "08_portafolios_3_niveles_riesgo.json"))
        tramo = ret.loc[(ret.index > ini) & (ret.index <= fin)]
        for clave, (_, pesos, _) in c.items():
            w = np.array([pesos.get(t, 0.0) for t in panel])
            s = series.setdefault(clave, ([], []))
            s[0].extend(tramo.to_numpy() @ (w / w.sum()))
            s[1].extend(tramo.to_numpy().mean(axis=1))
    return {k: (np.array(a), np.array(b)) for k, (a, b) in series.items()}, str(fechas[0].date()), len(fechas) - 1


def optimizacion(panel):
    c05, c06 = leer("data_real/05_clasificadores_binarios.json"), leer("data_real/06_regresores_precio_30d.json")
    c07, c08 = leer("data_real/07_optimizador_markowitz_nsga.json"), leer("data_real/08_portafolios_3_niveles_riesgo.json")
    mu_t, cov_t = mu_cov(panel, c05, c06)
    ts = list(panel)
    oos, desde, n_cortes = fuera_de_muestra(panel)
    sharpe = lambda r: float(r.mean() / r.std() * np.sqrt(252))
    fichas, lista = [], []
    r = np.random.default_rng(SEMILLA)
    for clave, (nombre, pesos, candidatos) in carteras(c07, c08).items():
        omitido = sum(v for v in pesos.values() if v < PESO_MINIMO) / sum(pesos.values())
        pesos = {a: v for a, v in pesos.items() if v >= PESO_MINIMO}
        t = list(pesos)
        ix = [ts.index(a) for a in t]
        w = np.array([pesos[a] for a in t])
        w = w / w.sum()
        mu, cov = mu_t[ix], cov_t[np.ix_(ix, ix)]
        vol = float(np.sqrt(w @ cov @ w))
        retorno = float(w @ mu)
        rc = w * (cov @ w) / vol
        phi, total = shapley_sharpe(w, mu, cov)
        # fragilidad: reoptimización de máximo Sharpe con μ perturbado en su error estándar (1 año de datos)
        cand = candidatos or ts
        ic = [ts.index(a) for a in cand]
        m, s = mu_t[ic], cov_t[np.ix_(ic, ic)]
        ee = np.sqrt(np.diag(s))
        inicio = np.full(len(cand), 1 / len(cand))
        sim = np.array([max_sharpe(m + r.normal(0, ee), s, inicio) for _ in range(100)])
        p5, p95 = np.percentile(sim, 5, axis=0) * 100, np.percentile(sim, 95, axis=0) * 100
        propia, igual = oos[clave]
        dif = ic_bloques(lambda d: sharpe(propia[d]) - sharpe(igual[d]), len(propia), 22)
        veredicto = "con señal: supera a 1/N fuera de muestra" if dif[0] > 0 else "sin señal demostrada: el IC de la diferencia con 1/N no supera 0"
        id_ = "base_opt_" + clave
        fichas.append({"id": id_, "nombre": nombre, "familia": "optimizacion",
                       "metrica": {"nombre": "Sharpe fuera de muestra", "valor": round(sharpe(propia), 4)},
                       "referencia": {"nombre": "1/N", "valor": round(sharpe(igual), 4)}, "veredicto": veredicto,
                       "version": huella(id_, w.round(8).tolist())[:12]})
        activos = [{"activo": a, "peso_pct": round(float(w[i] * 100), 4), "contrib_riesgo_pp": round(float(rc[i] * 100), 5),
                    "contrib_retorno_pp": round(float(w[i] * mu[i] * 100), 5), "shapley_sharpe": round(float(phi[i]), 6),
                    "p5_peso_pct": round(float(p5[cand.index(a)]), 2), "p95_peso_pct": round(float(p95[cand.index(a)]), 2)} for i, a in enumerate(t)]
        lista.append({"id": id_, "nombre": nombre, "sharpe": round((retorno - RF) / vol, 4), "valor_juego": round(total, 4),
                      "retorno_pct": round(retorno * 100, 4), "volatilidad_pct": round(vol * 100, 4), "activos": activos,
                      "definicion_shapley": f"v(S) = Sharpe de la subcartera S con sus pesos renormalizados; v(vacío) = 0. Cálculo exacto. "
                                          f"Se omiten pesos menores a {PESO_MINIMO:.1%} (suman {omitido:.2%}) y el resto se renormaliza.",
                      "origen_mu": "μ = 50 % pronóstico de los regresores anualizado y recortado + 50 % CAPM. Rango p5–p95: reoptimización de máximo Sharpe "
                                   "(aproximación común a todos los métodos) con μ perturbado en su error estándar, 100 simulaciones.",
                      "fuera_de_muestra": [{"cartera": nombre, "Sharpe en la estimación": round((retorno - RF) / vol, 4), "Sharpe fuera": round(sharpe(propia), 4)},
                                           {"cartera": "1/N (universo)", "Sharpe fuera": round(sharpe(igual), 4)}],
                      "periodo_fuera": f"{n_cortes} cortes mensuales publicados desde {desde}; {len(propia)} sesiones; sin costos. IC 95 % de la diferencia de Sharpe: {dif[0]:.2f} a {dif[1]:.2f}."})
        print(f"{id_}: Sharpe {total:.4f} | Σ Shapley {phi.sum():.4f} | fuera {sharpe(propia):.2f} frente a 1/N {sharpe(igual):.2f}", flush=True)
    return fichas, lista


def main():
    torch.set_num_threads(4)
    meta, universo, panel, datos = cargar()
    corte = str(panel.index[-1].date())
    if corte != meta["fecha_corte"]:
        raise SystemExit(f"El panel termina en {corte} y meta.json declara {meta['fecha_corte']}")
    fo, opt = optimizacion(panel)
    fm, explicaciones, reproduccion = modelos(meta, panel, universo, datos)
    contrato = {"contrato": "investing-ai-transparencia/1.0", "origen": "Sistema base, Modo real (todos los modelos)", "corte": corte, "aviso": AVISO,
                "cobertura": {"clasificacion": 18, "regresion": 18, "optimizacion": 7},
                "fichas": fm + fo, "explicaciones": explicaciones, "optimizacion": opt, "reproduccion": reproduccion}
    cuenta = {f: sum(e["familia"] == f for e in explicaciones) for f in ("clasificacion", "regresion")}
    if cuenta != {"clasificacion": 18, "regresion": 18} or len(opt) != 7:
        raise SystemExit(f"Cobertura incompleta: {cuenta}, carteras {len(opt)}")
    errores = validar(contrato)
    if errores:
        print("El contrato NO pasa la validación:", errores[:10])
        sys.exit(1)
    destino = RAIZ / "data_explica" / "sistema_base.json"
    destino.write_text(json.dumps(contrato, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print("Reproducción frente a lo publicado:", reproduccion)
    print(f"Escrito: {destino} ({destino.stat().st_size / 1e6:.1f} MB) | cobertura {cuenta}, carteras {len(opt)}")


if __name__ == "__main__":
    main()
