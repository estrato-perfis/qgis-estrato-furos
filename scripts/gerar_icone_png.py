"""Gera estrato_furos/icon.png (64x64) a partir de icon.svg. Rode com o Python do QGIS:

    "C:\\Program Files\\QGIS 3.40.15\\bin\\python-qgis-ltr.bat" scripts\\gerar_icone_png.py
"""
import os
import sys

from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QGuiApplication, QImage, QPainter
from qgis.PyQt.QtSvg import QSvgRenderer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
app = QGuiApplication(sys.argv)
raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
svg = os.path.join(raiz, "estrato_furos", "icon.svg")
png = os.path.join(raiz, "estrato_furos", "icon.png")
imagem = QImage(QSize(64, 64), QImage.Format_ARGB32)
imagem.fill(0)
pintor = QPainter(imagem)
QSvgRenderer(svg).render(pintor)
pintor.end()
assert imagem.save(png), "não consegui salvar o PNG"
print("Gerado:", png)
