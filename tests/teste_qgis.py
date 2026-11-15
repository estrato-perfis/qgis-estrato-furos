"""Teste do plugin dentro do QGIS, sem interface (headless).

    "C:\\Program Files\\QGIS 3.40.15\\bin\\python-qgis-ltr.bat" tests\\teste_qgis.py

Usa o CSV fictício de 4 poços em exemplos/pocos-ficticios.csv e confere a camada, a carga e o gradiente.
Sai com código 0 se tudo passou.
"""
import math
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeatureRequest,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingFeedback,
    QgsProject,
    QgsProcessingException,
)

QgsApplication.setPrefixPath(os.environ.get("QGIS_PREFIX_PATH", "C:/Program Files/QGIS 3.40.15/apps/qgis-ltr"), True)
app = QgsApplication([], False)
app.initQgis()

sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()

import estrato_furos  # noqa: E402

plugin = estrato_furos.classFactory(None)
plugin.initProcessing()


class Feedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.avisos, self.infos = [], []

    def pushWarning(self, msg):  # noqa: N802
        self.avisos.append(msg)
        super().pushWarning(msg)

    def pushInfo(self, msg):  # noqa: N802
        self.infos.append(msg)
        super().pushInfo(msg)


def confere(condicao, mensagem):
    if not condicao:
        print("FALHOU:", mensagem)
        sys.exit(1)
    print("ok:", mensagem)


def perto(a, b, tol=1e-6):
    return abs(a - b) <= tol


ids = {a.id() for a in QgsApplication.processingRegistry().algorithms()}
confere({"estrato_furos:carregar_csv", "estrato_furos:gradiente_tres_pocos"} <= ids, "os dois algoritmos estão registrados na Caixa de Ferramentas")

# 1) Carregar o CSV fictício
csv = os.path.join(RAIZ, "exemplos", "pocos-ficticios.csv")
fb = Feedback()
r = processing.run("estrato_furos:carregar_csv", {"ENTRADA": csv, "SEPARADOR": 0, "SAIDA": "memory:"}, feedback=fb)
camada = r["SAIDA"]
confere(camada.featureCount() == 4, "camada com 4 pontos")
confere(camada.crs().authid() == "EPSG:31982", f"CRS da camada: {camada.crs().authid()} ({camada.crs().description()})")
por_nome = {f["nome"]: f for f in camada.getFeatures()}
confere(sorted(por_nome) == ["PM-01", "PM-02", "PM-03", "PM-04"], "nomes PM-01 a PM-04")
pm1 = por_nome["PM-01"]
confere(perto(pm1.geometry().asPoint().x(), 741816.18, 1e-6) and perto(pm1.geometry().asPoint().y(), 6944710.16, 1e-6), "geometria de PM-01 em E 741816.18 N 6944710.16")
confere([round(por_nome[n]["carga_hidraulica"], 3) for n in sorted(por_nome)] == [97.5, 97.0, 97.0, 97.0], "cargas 97,5 / 97,0 / 97,0 / 97,0")
confere(pm1["data"].toString("yyyy-MM-dd") == "2026-11-12", "data lida como 12/11/2026")
confere(not fb.avisos, "CSV limpo não gera aviso")

# 2) Gradiente por três poços: camada inteira não serve (4 poços) e a seleção de 3 serve
try:
    processing.run("estrato_furos:gradiente_tres_pocos", {"ENTRADA": camada, "CAMPO_CARGA": "carga_hidraulica", "SAIDA": "memory:"})
    confere(False, "4 poços deveria ser recusado")
except QgsProcessingException as e:
    confere("exatamente 3" in str(e), "recusa 4 poços com mensagem clara")

QgsProject.instance().addMapLayer(camada)
camada.selectByIds([por_nome[n].id() for n in ("PM-01", "PM-02", "PM-03")])
fb = Feedback()
g = processing.run(
    "estrato_furos:gradiente_tres_pocos",
    {"ENTRADA": QgsProcessingFeatureSourceDefinition(camada.id(), True), "CAMPO_CARGA": "carga_hidraulica", "CAMPO_NOME": "nome", "CAMPO_DATA": "data", "COMPRIMENTO": 0.0, "SAIDA": "memory:"},
    feedback=fb,
)
confere(perto(g["GRADIENTE"], 0.0070710678, 1e-8), f"gradiente = {g['GRADIENTE']:.8f} m/m")
confere(perto(g["AZIMUTE"], 45.0, 1e-6), f"azimute = {g['AZIMUTE']:.4f} graus")
confere(g["SENTIDO"].startswith("Nordeste"), f"sentido: {g['SENTIDO']}")
seta = g["SAIDA"]
confere(seta.featureCount() == 1 and seta.crs().authid() == "EPSG:31982", "uma seta na camada de saída, no mesmo CRS")
f = next(seta.getFeatures())
vertices = f.geometry().asPolyline()
confere(len(vertices) == 5, "polilinha da seta com 5 vértices")
dx, dy = vertices[1].x() - vertices[0].x(), vertices[1].y() - vertices[0].y()
confere(dx > 0 and dy > 0 and perto(dx, dy, 1e-6), "a seta aponta para nordeste")
confere(perto(f["carga_max"], 97.5) and perto(f["carga_min"], 97.0), "carga máxima e mínima na seta")

# 3) CSV difícil: fusos misturados, campanhas misturadas, repetido, sem cota
dificil = (
    "nome,E,N,fuso,hemisferio,cota_boca,prof_na,data\n"
    "PM-01,741816.18,6944710.16,22,S,100.0,2.5,2026-10-01\n"
    "PM-02,741916.18,6944710.16,22,S,99.5,2.5,2026-11-12\n"
    "PM-02,741916.18,6944710.16,22,S,99.5,2.5,2026-11-12\n"
    "PM-03,741816.18,6944810.16,22,S,,3.0,2026-11-12\n"
    "PM-04,203418.5,6944710.16,23,S,99.0,2.0,2026-11-12\n"
)
tmp = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
tmp.write(dificil)
tmp.close()
fb = Feedback()
r2 = processing.run("estrato_furos:carregar_csv", {"ENTRADA": tmp.name, "SEPARADOR": 2, "SAIDA": "memory:"}, feedback=fb)
os.unlink(tmp.name)
texto = "\n".join(fb.avisos)
confere("Campanhas misturadas" in texto, "avisa de campanhas misturadas")
confere("sem nivelamento" in texto and "PM-03" in texto, "avisa de PM-03 sem cota da boca")
confere("repetido" in texto and "PM-02" in texto, "avisa de PM-02 repetido")
confere("mistura fusos" in texto, "avisa de fusos misturados")
confere(r2["SAIDA"].crs().authid() == "EPSG:31982", "reprojeta para o fuso 22S (maioria)")
confere(r2["SAIDA"].featureCount() == 5, "5 linhas viram 5 pontos (o repetido só é avisado)")

# 4) Erros claros
errado = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
errado.write("foo;bar\n1;2\n")
errado.close()
try:
    processing.run("estrato_furos:carregar_csv", {"ENTRADA": errado.name, "SEPARADOR": 0, "SAIDA": "memory:"})
    confere(False, "CSV sem as colunas de poços deveria ser recusado")
except QgsProcessingException as e:
    print("mensagem:", str(e).replace("\n", " | "))
    confere(True, "CSV sem as colunas obrigatórias é recusado")
finally:
    os.unlink(errado.name)

plugin.unload()
confere("estrato_furos:carregar_csv" not in {a.id() for a in QgsApplication.processingRegistry().algorithms()}, "descarregar o plugin remove os algoritmos")
from qgis.core import Qgis  # noqa: E402

print("\nTUDO CERTO NO QGIS", Qgis.QGIS_VERSION)
app.exitQgis()
