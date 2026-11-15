# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFile,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate

from .campos import DATA, DECIMAL, INTEIRO, TEXTO, campo
from .nucleo import csv_pocos

SEPARADORES = [None, ";", ",", "\t"]
SEPARADORES_NOMES = ["Detectar sozinho", "Ponto e vírgula ( ; )", "Vírgula ( , )", "Tabulação"]

AJUDA = """
<p>Lê um CSV de furos ou poços com coordenadas em <b>UTM SIRGAS 2000</b> e cria uma camada de pontos no sistema de coordenadas certo (SIRGAS 2000 / UTM do fuso). Quando o CSV tem cota da boca e profundidade do nível d'água, calcula a <b>carga hidráulica</b> (cota da boca menos a profundidade do NA).</p>
<p><b>Colunas do CSV</b> (a ordem não importa): <i>nome</i>, <i>E</i>, <i>N</i>, <i>fuso</i> (obrigatórias); <i>hemisfério</i> (S ou N; sem ela, assume S), <i>cota_boca</i>, <i>prof_na</i> e <i>data</i> (opcionais). O separador pode ser vírgula ou ponto e vírgula, e o decimal pode ser vírgula ou ponto.</p>
<p><b>Fusos misturados:</b> o plugin reprojeta tudo para o fuso da maioria e avisa no log.</p>
<p><b>Avisos no log:</b> campanhas misturadas (datas diferentes), poço sem cota da boca (sem nivelamento), poços repetidos e linhas ignoradas.</p>
<p>Para fazer o mapa de isolinhas a partir da camada, veja o guia <a href="https://estratoperfis.com.br/guias/como-fazer-mapa-potenciometrico">Como fazer um mapa potenciométrico</a>. Para calcular o gradiente e a velocidade de fluxo com o K, use a <a href="https://estratoperfis.com.br/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo">calculadora gratuita</a>.</p>
<p>Apoio ao cálculo: não substitui a norma nem o responsável técnico. Plugin do <a href="https://estratoperfis.com.br">Estrato Perfis</a>.</p>
"""


class CarregarCsvAlgorithm(QgsProcessingAlgorithm):
    ENTRADA = "ENTRADA"
    SEPARADOR = "SEPARADOR"
    SAIDA = "SAIDA"

    def createInstance(self):  # noqa: N802
        return CarregarCsvAlgorithm()

    def name(self):
        return "carregar_csv"

    def displayName(self):  # noqa: N802
        return "Carregar furos e poços de CSV (UTM SIRGAS 2000)"

    def group(self):
        return "Furos e poços"

    def groupId(self):  # noqa: N802
        return "furos_pocos"

    def shortHelpString(self):  # noqa: N802
        return AJUDA

    def helpUrl(self):  # noqa: N802
        return "https://estratoperfis.com.br/guias/como-fazer-mapa-potenciometrico"

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFile(self.ENTRADA, "CSV de furos e poços", extension="csv"))
        self.addParameter(QgsProcessingParameterEnum(self.SEPARADOR, "Separador de colunas", options=SEPARADORES_NOMES, defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.SAIDA, "Furos e poços", type=QgsProcessing.TypeVectorPoint))

    @staticmethod
    def campos():
        f = QgsFields()
        f.append(campo("nome", TEXTO))
        f.append(campo("e", DECIMAL))
        f.append(campo("n", DECIMAL))
        f.append(campo("fuso", INTEIRO))
        f.append(campo("hemisferio", TEXTO))
        f.append(campo("cota_boca", DECIMAL))
        f.append(campo("prof_na", DECIMAL))
        f.append(campo("data", DATA))
        f.append(campo("carga_hidraulica", DECIMAL))
        f.append(campo("fuso_orig", TEXTO))
        return f

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        caminho = self.parameterAsFile(parameters, self.ENTRADA, context)
        separador = SEPARADORES[self.parameterAsEnum(parameters, self.SEPARADOR, context)]
        try:
            with open(caminho, "rb") as arquivo:
                texto = csv_pocos.decodificar(arquivo.read())
            resultado = csv_pocos.carregar(texto, separador)
        except (OSError, csv_pocos.ErroCsv) as erro:
            raise QgsProcessingException(str(erro))

        for aviso in resultado.avisos:
            feedback.pushWarning(aviso)

        crs = QgsCoordinateReferenceSystem.fromEpsgId(resultado.epsg)
        if not crs.isValid():
            raise QgsProcessingException(f"O QGIS não conhece o EPSG:{resultado.epsg} (SIRGAS 2000 / UTM {resultado.fuso}{resultado.hemisferio}).")
        campos = self.campos()
        sink, destino = self.parameterAsSink(parameters, self.SAIDA, context, campos, QgsWkbTypes.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.SAIDA))

        for p in resultado.pocos:
            f = QgsFeature(campos)
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(p.e, p.n)))
            f.setAttributes([
                p.nome, p.e, p.n, p.fuso, p.hemisferio, p.cota_boca, p.prof_na,
                QDate(p.data.year, p.data.month, p.data.day) if p.data else None,
                p.carga, p.fuso_original,
            ])
            sink.addFeature(f, QgsFeatureSink.FastInsert)

        com_carga = sum(1 for p in resultado.pocos if p.carga is not None)
        feedback.pushInfo(
            f"{len(resultado.pocos)} ponto(s) em SIRGAS 2000 / UTM {resultado.fuso}{resultado.hemisferio} (EPSG:{resultado.epsg}); "
            f"{com_carga} com carga hidráulica calculada."
        )
        return {self.SAIDA: destino}
