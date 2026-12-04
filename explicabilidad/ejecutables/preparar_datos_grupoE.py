# -*- coding: utf-8 -*-
"""Grupo E: descarga de Yahoo Finance los 4 activos que no están en los CSV del curso (NVDA, VT, TSLA, GOOGL)
y los guarda alineados a las mismas fechas, hasta el cierre del 19-nov-2026. Solo hace falta ejecutarlo una vez."""
import os
import pandas as pd
import yfinance as yf

EXTRA = ["NVDA", "VT", "TSLA", "GOOGL"]
DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datos")
base = pd.read_csv(os.path.join(DATOS, "26.11.20.cierres_ajustados_28_activos_2010-01-04_2026-11-19.csv"), index_col=0, parse_dates=True)
d = yf.download(EXTRA, start="2010-01-01", end="2026-11-20", auto_adjust=True, progress=False)
for campo, k in [("Close", "cierres"), ("High", "altos"), ("Low", "bajos"), ("Volume", "volumenes")]:
    t = d[campo][EXTRA].reindex(base.index)
    if t.dropna().empty or t.iloc[-1].isna().any():
        raise SystemExit(f"Descarga incompleta en {campo}; no se guarda")
    t.to_csv(os.path.join(DATOS, f"grupoE_extra_{k}.csv"))
    print(k, "filas:", len(t), "| faltantes:", t.isna().sum().to_dict())
c = d["Close"][EXTRA].reindex(base.index)
print("Cierre del último día:", c.iloc[-1].round(2).to_dict())
