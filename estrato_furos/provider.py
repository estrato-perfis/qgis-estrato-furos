# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import configparser
import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .alg_carregar_csv import CarregarCsvAlgorithm
from .alg_dxf import ExportarDxfAlgorithm
from .alg_gradiente import GradienteTresPocosAlgorithm
from .alg_potenciometrico import MapaPotenciometricoAlgorithm
from .alg_secao import FurosNaSecaoAlgorithm
from .comum import PASTA

ALGORITMOS = (CarregarCsvAlgorithm, MapaPotenciometricoAlgorithm, GradienteTresPocosAlgorithm, FurosNaSecaoAlgorithm, ExportarDxfAlgorithm)


def versao():
    dados = configparser.ConfigParser(interpolation=None)
    dados.read(os.path.join(PASTA, "metadata.txt"), encoding="utf-8")
    return dados.get("general", "version", fallback="")


class EstratoFurosProvider(QgsProcessingProvider):
    def loadAlgorithms(self):  # noqa: N802
        for algoritmo in ALGORITMOS:
            self.addAlgorithm(algoritmo())

    def id(self):
        return "estrato_furos"

    def name(self):
        return "Estrato: furos e poços"

    def longName(self):  # noqa: N802
        return "Estrato: furos e poços (Estrato Perfis)"

    def icon(self):
        return QIcon(os.path.join(PASTA, "icon.png"))

    def versionInfo(self):  # noqa: N802
        return versao()
