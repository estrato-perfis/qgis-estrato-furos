# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import warnings

from qgis.core import QgsField
from qgis.PyQt.QtCore import QVariant

TEXTO, DECIMAL, INTEIRO, DATA = QVariant.String, QVariant.Double, QVariant.Int, QVariant.Date


def campo(nome, tipo):
    """QgsField(nome, QVariant) funciona do QGIS 3.22 em diante; do 3.38 em diante avisa de depreciação, e aqui o aviso é calado."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return QgsField(nome, tipo)
