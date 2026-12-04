# Capa de explicabilidad, monitoreo y auditoría (Trabajo Grupal del Tema 14)

```
python -m pip install -r explicabilidad/requirements.txt   # Python 3.11
python explicabilidad/generar.py
```

- `ejecutables/`: las cuatro misiones modificadas y el validador (parten de los scripts del curso, E. D. Cancho-Rodríguez, CC BY 4.0).
- `datos/`: precios hasta el cierre del 19-nov-2026. Los archivos `26.11.20.*` son los del curso; `grupoE_extra_*` (NVDA, VT, TSLA, GOOGL) se descargaron de Yahoo Finance (en el Tema 13 el grupo usó Google Finance para estos cuatro, así que sus cifras no son directamente comparables). **Los precios no están cubiertos por la licencia** y se usan con fines educativos.
- La salida validada va a `data_explica/`, fuera de `data_real/`, porque el flujo diario reemplaza esa carpeta.
- Semilla global 2026. Alcance: cubre los modelos de las misiones, no los 18 clasificadores ni los 18 regresores del sistema base.

Nada de esto es asesoría de inversión.
