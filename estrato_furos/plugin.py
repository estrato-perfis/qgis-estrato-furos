# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
from qgis.core import QgsApplication

from .provider import EstratoFurosProvider


class EstratoFurosPlugin:
    """Registra o provedor de Processing: os algoritmos aparecem na Caixa de Ferramentas, grupo "Estrato: furos e poços"."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None

    def initProcessing(self):  # noqa: N802
        self.provider = EstratoFurosProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):  # noqa: N802
        self.initProcessing()

    def unload(self):
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
