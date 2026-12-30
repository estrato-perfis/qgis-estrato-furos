# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Aparência das camadas que saem prontas no mapa. Só mexe no desenho: os dados ficam como foram gravados."""
from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProcessingLayerPostProcessorInterface,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor, QFont

from .campos import rotulos
from .nucleo.i18n import _, idioma

AZUL, AZUL_ESCURO, CINZA, LARANJA = "#1f6fb2", "#0b3c66", "#8a8f98", "#d9480f"


class _Ajuste(QgsProcessingLayerPostProcessorInterface):
    vivos = []  # o QGIS só guarda o ponteiro: sem esta lista o Python apagaria o objeto antes da hora

    def __init__(self, funcao):
        super().__init__()
        self.funcao = funcao

    def postProcessLayer(self, layer, context, feedback):  # noqa: N802
        self.funcao(layer)
        if idioma() != "pt":
            nomes = rotulos()
            for i, campo in enumerate(layer.fields()):
                if campo.name() in nomes:
                    layer.setFieldAlias(i, nomes[campo.name()])
        layer.triggerRepaint()


def aplicar_ao_abrir(contexto, destino, funcao, nome=None):
    """Se a saída vai para o projeto, põe o estilo depois que ela abrir."""
    if not contexto.willLoadLayerOnCompletion(destino):
        return
    detalhes = contexto.layerToLoadOnCompletionDetails(destino)
    if nome:
        detalhes.name = nome
    ajuste = _Ajuste(funcao)
    del _Ajuste.vivos[:-20]
    _Ajuste.vivos.append(ajuste)
    detalhes.setPostProcessor(ajuste)


def campo_na_camada(camada, nome):
    """O nome do campo na camada gravada: o shapefile corta em 10 letras."""
    nomes = camada.fields().names()
    return nome if nome in nomes else next((n for n in nomes if n == nome[:10]), "")


def _rotulo(camada, expressao, cor, na_linha=False, tamanho=8.5, negrito=False):
    ajuste = QgsPalLayerSettings()
    ajuste.fieldName, ajuste.isExpression = expressao, True
    formato = QgsTextFormat()
    fonte = QFont()
    fonte.setBold(negrito)
    formato.setFont(fonte)
    formato.setSize(tamanho)
    formato.setColor(QColor(cor))
    halo = QgsTextBufferSettings()
    halo.setEnabled(True)
    halo.setSize(0.8)
    halo.setColor(QColor("white"))
    formato.setBuffer(halo)
    ajuste.setFormat(formato)
    posicoes = Qgis.LabelPlacement if hasattr(Qgis, "LabelPlacement") else QgsPalLayerSettings
    if na_linha:
        ajuste.placement = posicoes.Line
        if hasattr(Qgis, "LabelLinePlacementFlag"):
            ajuste.lineSettings().setPlacementFlags(Qgis.LabelLinePlacementFlag.OnLine | Qgis.LabelLinePlacementFlag.MapOrientation)
    else:
        ajuste.placement = posicoes.OrderedPositionsAroundPoint
        ajuste.dist = 1.8
    camada.setLabeling(QgsVectorLayerSimpleLabeling(ajuste))
    camada.setLabelsEnabled(True)


def _numero(campo, casas):
    """Expressão do QGIS que escreve o número com a vírgula ou o ponto do idioma."""
    texto = f'format_number("{campo}", places:={casas}, language:=\'en\', omit_group_separators:=true)'
    return texto if idioma() == "en" else f"replace({texto}, '.', ',')"


def pontos(camada):
    nome, carga = campo_na_camada(camada, "nome"), campo_na_camada(camada, "carga_hidraulica")

    def simbolo(cor, forma="circle"):
        return QgsMarkerSymbol.createSimple({"name": forma, "color": cor, "outline_color": "white", "outline_width": "0.4", "size": "3"})
    if carga:
        camada.setRenderer(QgsCategorizedSymbolRenderer(f'if("{carga}" IS NULL, 0, 1)', [
            QgsRendererCategory(1, simbolo(AZUL), _("com carga hidráulica")),
            QgsRendererCategory(0, simbolo(CINZA), _("sem carga hidráulica")),
        ]))
    if nome:
        texto = f'"{nome}"'
        if carga:
            texto = f'"{nome}" || if("{carga}" IS NULL, \'\', \'\\n\' || {_numero(carga, 2)})'
        _rotulo(camada, texto, AZUL_ESCURO)


def isolinhas(casas):
    def ajuste(camada):
        camada.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"color": AZUL, "width": "0.45", "joinstyle": "round", "capstyle": "round"})))
        nivel = campo_na_camada(camada, "nivel")
        if nivel:
            _rotulo(camada, _numero(nivel, casas), AZUL, na_linha=True, tamanho=8)
    return ajuste


def _linha(cor, largura):
    return QgsLineSymbol.createSimple({"color": cor, "width": str(largura), "joinstyle": "miter", "capstyle": "round"})


def setas(camada):
    tipo = campo_na_camada(camada, "tipo")
    if tipo:
        camada.setRenderer(QgsCategorizedSymbolRenderer(tipo, [
            QgsRendererCategory("local", _linha(CINZA, 0.4), _("fluxo em cada triângulo de poços")),
            QgsRendererCategory("geral", _linha(LARANJA, 0.9), _("fluxo geral (plano médio)")),
        ]))
        gradiente = campo_na_camada(camada, "gradiente")
        if gradiente:
            _rotulo(camada, f'if("{tipo}" = \'geral\', \'i = \' || {_numero(gradiente, 4)}, NULL)', LARANJA, na_linha=True, negrito=True)
    else:
        camada.setRenderer(QgsSingleSymbolRenderer(_linha(LARANJA, 0.9)))
        gradiente = campo_na_camada(camada, "gradiente")
        if gradiente:
            _rotulo(camada, f"'i = ' || {_numero(gradiente, 4)}", LARANJA, na_linha=True, negrito=True)


def projecoes(camada):
    camada.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"color": CINZA, "width": "0.35", "line_style": "dash"})))


def pontos_da_secao(camada):
    camada.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": LARANJA, "outline_color": "white", "outline_width": "0.4", "size": "3"})))
    furo, distancia = campo_na_camada(camada, "furo"), campo_na_camada(camada, "distancia")
    if furo and distancia:
        _rotulo(camada, f'"{furo}" || \'\\n\' || {_numero(distancia, 1)} || \' m\'', AZUL_ESCURO)
