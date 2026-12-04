# -*- coding: utf-8 -*-
"""Regenera el contrato de transparencia: ejecuta M1 a M4, valida y solo entonces lo copia a data_explica/.
Uso (desde la raíz del repositorio): python explicabilidad/generar.py"""
import os, shutil, subprocess, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
EJ, SAL = os.path.join(AQUI, "ejecutables"), os.path.join(AQUI, "salidas")
os.makedirs(SAL, exist_ok=True)


def correr(script, *args):
    print("==", script, flush=True)
    subprocess.run([sys.executable, "-X", "utf8", os.path.join(EJ, script), *args], cwd=SAL, check=True)


for s in ("m1_explicar_clasificacion", "m2_explicar_regresion", "m3_explicar_optimizacion", "m4_monitoreo_y_publicacion"):
    correr(s + ".py")
contrato = os.path.join(SAL, "investing_ai_transparencia.json")
correr("validar_contrato_transparencia.py", contrato)   # si rechaza, se detiene aquí y no se publica
shutil.copy(contrato, os.path.join(RAIZ, "data_explica", "investing_ai_transparencia.json"))
print("Publicable: data_explica/investing_ai_transparencia.json")
