# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Plugin do QGIS Estrato: furos e poços."""


def classFactory(iface):  # noqa: N802 (nome exigido pelo QGIS)
    from .plugin import EstratoFurosPlugin

    return EstratoFurosPlugin(iface)
