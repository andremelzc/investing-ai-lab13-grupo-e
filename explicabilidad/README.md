# Capa de explicabilidad, monitoreo y auditoría (Trabajo Grupal del Tema 14)

```
python -m pip install -r explicabilidad/requirements.txt   # Python 3.11
python explicabilidad/generar.py
```

- `ejecutables/`: las cuatro misiones modificadas y el validador (parten de los scripts del curso, E. D. Cancho-Rodríguez, CC BY 4.0).
- `datos/`: precios hasta el cierre del 19-nov-2026. Los archivos `26.11.20.*` son los del curso; `grupoE_extra_*` (NVDA, VT, TSLA, GOOGL) se descargaron de Yahoo Finance (en el Tema 13 el grupo usó Google Finance para estos cuatro, así que sus cifras no son directamente comparables). **Los precios no están cubiertos por la licencia** y se usan con fines educativos.
- La salida validada va a `data_explica/`, fuera de `data_real/`, porque el flujo diario reemplaza esa carpeta.
- Semilla global 2026.

## Todos los modelos del sistema base

```
python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r explicabilidad/requirements-base.txt   # Python 3.12 o superior
python explicabilidad/sistema_base.py
```

`sistema_base.py` reentrena con el código de `pipeline/` (sin modificarlo) los 18 clasificadores y los 18 regresores sobre `data_real/`, y explica además las carteras del optimizador. Salida: `data_explica/sistema_base.json`, solo si pasa el validador. Necesita descargar `^VIX` de Yahoo Finance.

- Lineales: SHAP lineal exacto. Árboles y boosting por gradiente: TreeSHAP exacto. SVM, kNN, Naive Bayes, AdaBoost y redes: Shapley por muestreo de permutaciones, declarado aproximado.
- Desempeño en la prueba externa con intervalo por bloques; permutación individual y de grupos sobre una submuestra con semilla.
- Carteras: Euler, Shapley exacto del Sharpe, rango de pesos ante el error de μ y evaluación fuera de muestra frente a 1/N con los cortes mensuales.
- Los modelos reentrenados pueden diferir en los decimales de los publicados; la diferencia queda registrada en el campo `reproduccion`.

Nada de esto es asesoría de inversión.
