# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import os
import shutil

from qgis.core import Qgis, QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction, QFileDialog, QMenu, QToolButton

from .comum import PASTA, link
from .nucleo.i18n import _, definir_idioma, idioma
from .provider import ALGORITMOS, EstratoFurosProvider

NOME = "Estrato: furos e poços"
MANUAL = "https://github.com/estrato-perfis/qgis-estrato-furos#readme"


class EstratoFurosPlugin:
    """Provedor de Processing (Caixa de Ferramentas), menu em Complementos e um botão com as mesmas funções."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.menu = None
        self.acoes = []
        self.acao_da_barra = None
        definir_idioma(QgsApplication.locale())

    def initProcessing(self):  # noqa: N802
        self.provider = EstratoFurosProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):  # noqa: N802
        self.initProcessing()
        janela = self.iface.mainWindow()
        icone = QIcon(os.path.join(PASTA, "icon.png"))
        self.menu = QMenu(NOME, janela)

        def acao(texto, funcao):
            a = QAction(icone, texto, janela)
            a.triggered.connect(lambda _marcado=False: funcao())
            self.menu.addAction(a)
            self.acoes.append(a)
            self.iface.addPluginToMenu(NOME, a)

        for algoritmo in ALGORITMOS:
            acao(algoritmo().displayName() + "…", lambda nome=algoritmo.NOME: self.abrir(nome))
        self.menu.addSeparator()
        acao(_("Abrir o exemplo (dados fictícios)"), self.abrir_exemplo)
        acao(_("Salvar a planilha-modelo…"), self.salvar_modelo)
        self.menu.addSeparator()
        acao(_("Manual"), lambda: QDesktopServices.openUrl(QUrl(MANUAL)))
        acao(_("Site do Estrato Perfis"), lambda: QDesktopServices.openUrl(QUrl(link("/", "menu", "site"))))

        botao = QToolButton(janela)
        botao.setIcon(icone)
        botao.setToolTip(NOME)
        botao.setMenu(self.menu)
        botao.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.acao_da_barra = self.iface.addToolBarWidget(botao)

    def abrir(self, nome, parametros=None):
        import processing

        parametros = dict(parametros or {})
        pocos = self.camada_de_pocos() if nome != "carregar_csv" else None
        if pocos is not None:
            parametros.setdefault("ENTRADA", pocos.id())
        processing.execAlgorithmDialog(f"estrato_furos:{nome}", parametros)

    def camada_de_pocos(self):
        """A camada que a pessoa quer usar: a ativa, se veio de "Carregar furos e poços", ou a primeira assim da lista."""
        camadas = [self.iface.activeLayer()] + [n.layer() for n in QgsProject.instance().layerTreeRoot().findLayers()]
        for camada in camadas:
            if isinstance(camada, QgsVectorLayer) and {"nome", "carga_hidraulica"} <= set(camada.fields().names()):
                return camada
        return None

    def abrir_exemplo(self):
        """Carrega os poços fictícios e já desenha o mapa: em um clique dá para ver o que o plugin entrega."""
        import processing

        try:
            pocos = processing.runAndLoadResults("estrato_furos:carregar_csv", {
                "ENTRADA": os.path.join(PASTA, "exemplos", "rede-ficticia.csv"), "SAIDA": "TEMPORARY_OUTPUT"})
            processing.runAndLoadResults("estrato_furos:mapa_potenciometrico", {
                "ENTRADA": pocos["SAIDA"], "CAMPO_CARGA": "carga_hidraulica", "CAMPO_NOME": "nome", "CAMPO_DATA": "data",
                "ISOLINHAS": "TEMPORARY_OUTPUT", "SETAS": "TEMPORARY_OUTPUT"})
        except Exception as erro:  # noqa: BLE001 (o erro vai para a barra de mensagens, em vez de uma janela de Python)
            self.iface.messageBar().pushMessage(NOME, str(erro), Qgis.MessageLevel.Critical if hasattr(Qgis, "MessageLevel") else Qgis.Critical)
            return
        self.poe_no_alto(pocos["SAIDA"])
        self.iface.zoomToActiveLayer()

    def poe_no_alto(self, camada):
        """Os poços por cima das linhas e das setas, e como camada ativa."""
        raiz = QgsProject.instance().layerTreeRoot()
        no = raiz.findLayer(camada)
        if no is None:
            return
        copia = no.clone()
        raiz.insertChildNode(0, copia)
        no.parent().removeChildNode(no)
        self.iface.setActiveLayer(copia.layer())

    def salvar_modelo(self):
        destino, _filtro = QFileDialog.getSaveFileName(
            self.iface.mainWindow(), _("Salvar a planilha-modelo"), os.path.join(os.path.expanduser("~"), "modelo-furos-e-pocos.csv"), "CSV (*.csv)")
        if not destino:
            return
        try:
            shutil.copyfile(os.path.join(PASTA, "exemplos", {"en": "template.csv", "es": "plantilla.csv"}.get(idioma(), "modelo.csv")), destino)
        except OSError as erro:
            self.iface.messageBar().pushWarning(NOME, _("Não consegui salvar: {erro}", erro=erro))
            return
        self.iface.messageBar().pushSuccess(NOME, _("Planilha-modelo salva em {caminho}. Troque as linhas de exemplo pelas suas.", caminho=destino))

    def unload(self):
        for a in self.acoes:
            self.iface.removePluginMenu(NOME, a)
        self.acoes = []
        if self.acao_da_barra is not None:
            self.iface.removeToolBarIcon(self.acao_da_barra)
            self.acao_da_barra = None
        if self.menu is not None:
            self.menu.deleteLater()
            self.menu = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
