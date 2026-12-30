# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Campos das camadas, do QGIS 3.22 (QVariant) ao QGIS 4 (QMetaType)."""
from qgis.core import Qgis, QgsField

from .nucleo.i18n import _

if Qgis.QGIS_VERSION_INT >= 33800:
    from qgis.PyQt.QtCore import QMetaType

    TEXTO, DECIMAL, INTEIRO, DATA = QMetaType.Type.QString, QMetaType.Type.Double, QMetaType.Type.Int, QMetaType.Type.QDate
else:
    from qgis.PyQt.QtCore import QVariant

    TEXTO, DECIMAL, INTEIRO, DATA = QVariant.String, QVariant.Double, QVariant.Int, QVariant.Date


def rotulos():
    """Nome de cada campo no idioma da pessoa. O nome gravado não muda, para não quebrar projeto nem modelo."""
    return {
        "nome": _("nome"), "fuso": _("fuso"), "hemisferio": _("hemisfério"), "cota_boca": _("cota da boca"), "prof_na": _("profundidade do NA"),
        "data": _("data"), "carga_hidraulica": _("carga hidráulica"), "fuso_orig": _("fuso original"), "cota_ref": _("cota do topo do tubo"),
        "prof_total": _("profundidade do furo"), "data_furo": _("data do furo"), "tipo_na": _("tipo de NA"), "excluido": _("excluído"),
        "aviso": _("aviso"), "nivel": _("carga"), "campanha": _("campanha"), "tipo": _("tipo"), "gradiente": _("gradiente"), "azimute": _("azimute"),
        "sentido": _("sentido"), "pocos": _("poços"), "n_pocos": _("número de poços"), "carga_max": _("carga máxima"), "carga_min": _("carga mínima"),
        "secao": _("seção"), "furo": _("furo"), "distancia": _("distância"), "afastamento": _("afastamento"), "lado": _("lado"), "cota_na": _("cota do NA"),
    }


def campo(nome, tipo):
    return QgsField(nome, tipo)
