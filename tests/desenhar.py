"""Desenha o mapa de exemplo e a página da seção em PNG, sem abrir a janela do QGIS (para conferir o visual).

    python-qgis-ltr.bat tests\\desenhar.py PASTA [pt|en|es]
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from qgis.core import (  # noqa: E402
    QgsApplication, QgsFeature, QgsGeometry, QgsMapRendererParallelJob, QgsMapSettings, QgsPointXY, QgsProject, QgsVectorLayer)
from qgis.PyQt.QtCore import QSize  # noqa: E402
from qgis.PyQt.QtGui import QColor, QFontDatabase, QImage, QPainter  # noqa: E402
from qgis.PyQt.QtSvg import QSvgRenderer  # noqa: E402

if os.name == "nt":
    QgsApplication.setPrefixPath("C:/Program Files/QGIS 3.40.15/apps/qgis-ltr", True)
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
app = QgsApplication([], True)
app.initQgis()
for nome_fonte in ("arial.ttf", "arialbd.ttf"):
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + nome_fonte)
sys.path += [os.path.join(p, "python", "plugins") for p in (QgsApplication.prefixPath(), QgsApplication.pkgDataPath())]
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()
import estrato_furos  # noqa: E402
from estrato_furos import estilos  # noqa: E402
from estrato_furos.nucleo import i18n  # noqa: E402

saida = sys.argv[1]
plugin = estrato_furos.classFactory(None)
i18n.definir_idioma(sys.argv[2] if len(sys.argv) > 2 else "pt")
plugin.initProcessing()
rede = processing.run("estrato_furos:carregar_csv", {"ENTRADA": os.path.join(RAIZ, "estrato_furos", "exemplos", "rede-ficticia.csv"), "SAIDA": "memory:"})["SAIDA"]
m = processing.run("estrato_furos:mapa_potenciometrico", {"ENTRADA": rede, "CAMPO_CARGA": "carga_hidraulica", "ISOLINHAS": "memory:", "SETAS": "memory:"})
linha = QgsVectorLayer("LineString?crs=EPSG:31982&field=nome:string", "secao", "memory")
f = QgsFeature(linha.fields())
f.setAttributes(["A-B"])
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(741690, 6944885), QgsPointXY(741800, 6944800), QgsPointXY(741912, 6944690)]))
linha.dataProvider().addFeature(f)
s = processing.run("estrato_furos:furos_na_secao", {"ENTRADA": rede, "LINHA": linha, "FAIXA": 30, "CAMPO_SECAO": "nome", "CAMPO_NOME": "nome", "CAMPO_COTA": "cota_boca", "CAMPO_PROF": "prof_total", "CAMPO_NA": "prof_na",
                                                    "SAIDA": "memory:", "PROJECOES": "memory:", "HTML": os.path.join(saida, "secao.html")})
for funcao, c in ((estilos.pontos, rede), (estilos.isolinhas(2), m["ISOLINHAS"]), (estilos.setas, m["SETAS"]), (estilos.projecoes, s["PROJECOES"]), (estilos.pontos_da_secao, s["SAIDA"])):
    funcao(c)


def desenha(camadas, nome):
    QgsProject.instance().addMapLayers(camadas, False)
    ms = QgsMapSettings()
    ms.setLayers(camadas)
    ms.setDestinationCrs(rede.crs())
    ms.setBackgroundColor(QColor("white"))
    ms.setOutputSize(QSize(1100, 900))
    ms.setOutputDpi(120)
    e = rede.extent()
    e.grow(28)
    ms.setExtent(e)
    job = QgsMapRendererParallelJob(ms)
    job.start()
    job.waitForFinished()
    job.renderedImage().save(os.path.join(saida, nome))


desenha([rede, m["SETAS"], m["ISOLINHAS"]], "mapa.png")
desenha([s["SAIDA"], s["PROJECOES"], linha], "secao-mapa.png")
with open(os.path.join(saida, "secao.html"), encoding="utf-8") as arquivo:
    pagina = arquivo.read()
desenho = QSvgRenderer(pagina[pagina.index("<svg"):pagina.index("</svg>") + 6].encode("utf-8"))
folha = QImage(1500, round(1500 * desenho.viewBoxF().height() / desenho.viewBoxF().width()), QImage.Format.Format_RGB32)
folha.fill(QColor("white"))
pincel = QPainter(folha)
desenho.render(pincel)
pincel.end()
folha.save(os.path.join(saida, "secao.png"))
print("ok")
sys.stdout.flush()
os._exit(0)
