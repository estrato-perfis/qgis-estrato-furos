"""Abre o QGIS inteiro com o plugin instalado num perfil limpo, usa o menu e fotografa as telas. Roda no QGIS 3 e no QGIS 4.

    qgis --profiles-path PASTA --code tests/teste_interface.py      (a pasta de saída vem na variável ESTRATO_FOTOS)
"""
import os
import sys
import traceback

from qgis.core import Qgis, QgsApplication, QgsProject, QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QApplication, QDockWidget, QTextEdit, QWidget
from qgis.utils import iface, loadPlugin, plugins, startPlugin

FOTOS = os.environ["ESTRATO_FOTOS"]
diario = open(os.path.join(FOTOS, "interface.txt"), "w", encoding="utf-8")
falhas = []


def diz(ok, texto):
    diario.write(("ok: " if ok else "FALHOU: ") + texto + "\n")
    diario.flush()
    if not ok:
        falhas.append(texto)


def respira(vezes=30):
    for _i in range(vezes):
        QApplication.processEvents()


def foto(widget, nome):
    respira()
    widget.grab().save(os.path.join(FOTOS, nome + ".png"))


def tudo():
    diz(True, "QGIS " + Qgis.QGIS_VERSION + " em " + QgsApplication.locale())
    iface.mainWindow().resize(1360, 820)
    for painel in iface.mainWindow().findChildren(QDockWidget):
        if painel.objectName() != "Layers":
            painel.hide()  # a foto não mostra as pastas de quem testa
    if "processing" not in plugins:
        loadPlugin("processing")
        startPlugin("processing")
    diz(loadPlugin("estrato_furos") and startPlugin("estrato_furos"), "o plugin carrega e inicia")
    p = plugins["estrato_furos"]
    menu = [a.text() for a in p.menu.actions() if a.text()]
    diz(len(menu) == 9, "menu: " + " | ".join(menu))
    diz(any(p.menu.title() in a.text() for a in iface.pluginMenu().actions()), "aparece no menu Complementos")
    foto(p.menu, "menu")

    p.abrir_exemplo()
    camadas = {c.name(): c for c in QgsProject.instance().mapLayers().values()}
    diz(len(camadas) == 3 and all(c.labelsEnabled() for c in camadas.values()), "exemplo em um clique: " + ", ".join(sorted(camadas)))
    ordem = [n.name() for n in QgsProject.instance().layerTreeRoot().findLayers()]
    diz(True, "ordem das camadas: " + " > ".join(ordem))
    tela = iface.mapCanvas()
    tela.setExtent(max((c.extent() for c in camadas.values()), key=lambda e: e.width()))
    tela.zoomByFactor(1.25)
    tela.waitWhileRendering()
    respira(100)
    foto(iface.mainWindow(), "janela")

    linha = QgsVectorLayer("LineString?crs=EPSG:31982&field=nome:string", "Seção A-B", "memory")
    f = QgsFeature(linha.fields())
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(741690, 6944885), QgsPointXY(741912, 6944690)]))
    f.setAttributes(["A-B"])
    linha.dataProvider().addFeature(f)
    QgsProject.instance().addMapLayer(linha)

    import processing
    for nome in ("carregar_csv", "mapa_potenciometrico", "gradiente_tres_pocos", "furos_na_secao", "exportar_dxf"):
        d = processing.createAlgorithmDialog(f"estrato_furos:{nome}", {})
        # No QGIS 3 a tela é um QDialog; no QGIS 4 é um QWidget. Vale a que tem os campos deste algoritmo.
        diz(isinstance(d, QWidget) and d.algorithm().name() == nome and len(d.findChildren(QWidget)) > 20, f"tela de {nome}")
        d.resize(980, 640)
        d.show()
        foto(d, f"tela-{nome}")
        d.close()

    # Pelo menu, a tela já vem com a camada de poços e os campos preenchidos. Executa como a pessoa faria.
    original, abertas = processing.execAlgorithmDialog, []
    processing.execAlgorithmDialog = lambda nome, parametros: abertas.append((nome, parametros))
    p.abrir("mapa_potenciometrico")
    processing.execAlgorithmDialog = original
    d = processing.createAlgorithmDialog(*abertas[0])
    d.resize(980, 640)
    d.show()
    respira()
    preparados = d.createProcessingParameters() if hasattr(d, "createProcessingParameters") else d.mainWidget().createProcessingParameters()
    diario.write(f"parâmetros da tela: {preparados}\n")
    diz(preparados.get("CAMPO_CARGA") == "carga_hidraulica" and preparados.get("CAMPO_NOME") == "nome", "tela aberta com camada e campos certos")
    antes = set(QgsProject.instance().mapLayers())
    d.runAlgorithm()
    import time
    fim = time.time() + 20
    while time.time() < fim and len(set(QgsProject.instance().mapLayers()) - antes) < 2:
        respira()
        time.sleep(0.05)
    respira(50)
    diz(len(set(QgsProject.instance().mapLayers()) - antes) == 2, "execução pela tela abre as duas camadas")
    registro = max((t.toPlainText() for t in d.findChildren(QTextEdit)), key=len)
    diario.write(registro + "\n")
    diz("estratoperfis.com.br" in registro or "Estrato Perfis" in registro, "registro com o link no fim")
    foto(d, "registro")
    d.close()
    from qgis.utils import unloadPlugin
    diz(unloadPlugin("estrato_furos") and QgsApplication.processingRegistry().providerById("estrato_furos") is None, "desligar o plugin limpa tudo")


def main():
    try:
        tudo()
    except Exception:
        falhas.append("exceção")
        diario.write(traceback.format_exc())
    diario.write("FALHAS: " + "; ".join(falhas) if falhas else "INTERFACE CERTA")
    diario.close()
    os._exit(1 if falhas else 0)


QTimer.singleShot(1500, main)
