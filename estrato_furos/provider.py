# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .alg_carregar_csv import CarregarCsvAlgorithm
from .alg_gradiente import GradienteTresPocosAlgorithm


class EstratoFurosProvider(QgsProcessingProvider):
    def loadAlgorithms(self):  # noqa: N802
        self.addAlgorithm(CarregarCsvAlgorithm())
        self.addAlgorithm(GradienteTresPocosAlgorithm())

    def id(self):
        return "estrato_furos"

    def name(self):
        return "Estrato: furos e poços"

    def longName(self):  # noqa: N802
        return "Estrato: furos e poços (Estrato Perfis)"

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))

    def versionInfo(self):  # noqa: N802
        return "0.1.0"
