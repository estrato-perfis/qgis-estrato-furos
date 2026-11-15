# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingOutputString,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsWkbTypes,
)

from .campos import DATA, DECIMAL, INTEIRO, TEXTO, campo
from .nucleo import fluxo, hidraulica

AJUDA = """
<p>Calcula o <b>gradiente hidráulico</b> e o <b>sentido do fluxo</b> da água subterrânea a partir de <b>três poços</b>: ajusta um plano pelas três cargas hidráulicas e devolve o gradiente (m/m), o azimute do fluxo (graus a partir do norte, sentido horário, da carga maior para a menor) e uma <b>seta</b> sobre o mapa.</p>
<p><b>Como usar:</b> escolha a camada de pontos (por exemplo, a criada por "Carregar furos e poços de CSV"), indique o campo da carga e <b>selecione exatamente 3 poços</b> com a ferramenta de seleção, marcando "Somente feições selecionadas". Se a camada tem só 3 pontos, não precisa selecionar.</p>
<p><b>Cuidados:</b> a camada precisa estar em coordenadas projetadas em metros (como UTM); os três poços devem formar um triângulo bem aberto (poços alinhados são recusados); e os três devem ser da <b>mesma campanha</b> de medição. Com o campo de data, o algoritmo avisa se as datas forem diferentes.</p>
<p>O mapa de isolinhas e a interpretação estão no guia <a href="https://estratoperfis.com.br/guias/como-fazer-mapa-potenciometrico">Como fazer um mapa potenciométrico</a>. Com o gradiente em mãos, a <a href="https://estratoperfis.com.br/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo">calculadora gratuita</a> estima a velocidade de fluxo a partir do K e da porosidade efetiva.</p>
<p>Apoio ao cálculo: não substitui o responsável técnico. Plugin do <a href="https://estratoperfis.com.br">Estrato Perfis</a>.</p>
"""


class GradienteTresPocosAlgorithm(QgsProcessingAlgorithm):
    ENTRADA = "ENTRADA"
    CAMPO_CARGA = "CAMPO_CARGA"
    CAMPO_NOME = "CAMPO_NOME"
    CAMPO_DATA = "CAMPO_DATA"
    COMPRIMENTO = "COMPRIMENTO"
    SAIDA = "SAIDA"
    GRADIENTE = "GRADIENTE"
    AZIMUTE = "AZIMUTE"
    SENTIDO = "SENTIDO"

    def createInstance(self):  # noqa: N802
        return GradienteTresPocosAlgorithm()

    def name(self):
        return "gradiente_tres_pocos"

    def displayName(self):  # noqa: N802
        return "Gradiente hidráulico por três poços"

    def group(self):
        return "Furos e poços"

    def groupId(self):  # noqa: N802
        return "furos_pocos"

    def shortHelpString(self):  # noqa: N802
        return AJUDA

    def helpUrl(self):  # noqa: N802
        return "https://estratoperfis.com.br/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo"

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFeatureSource(self.ENTRADA, "Camada de poços (pontos)", [QgsProcessing.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_CARGA, "Campo da carga hidráulica (m)", parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.Numeric, defaultValue="carga_hidraulica"))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_NOME, "Campo do nome do poço (opcional)", parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.Any, defaultValue="nome", optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_DATA, "Campo da data da medição (opcional, para avisar de campanhas misturadas)",
            parentLayerParameterName=self.ENTRADA, type=QgsProcessingParameterField.Any, defaultValue="data", optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.COMPRIMENTO, "Comprimento da seta, nas unidades do mapa (0 = automático)",
            type=QgsProcessingParameterNumber.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.SAIDA, "Seta do sentido do fluxo", type=QgsProcessing.TypeVectorLine))
        self.addOutput(QgsProcessingOutputNumber(self.GRADIENTE, "Gradiente hidráulico (m/m)"))
        self.addOutput(QgsProcessingOutputNumber(self.AZIMUTE, "Azimute do fluxo (graus)"))
        self.addOutput(QgsProcessingOutputString(self.SENTIDO, "Sentido do fluxo"))

    @staticmethod
    def campos():
        f = QgsFields()
        f.append(campo("gradiente", DECIMAL))
        f.append(campo("azimute", DECIMAL))
        f.append(campo("sentido", TEXTO))
        f.append(campo("pocos", TEXTO))
        f.append(campo("carga_max", DECIMAL))
        f.append(campo("carga_min", DECIMAL))
        return f

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        fonte = self.parameterAsSource(parameters, self.ENTRADA, context)
        if fonte is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.ENTRADA))
        if fonte.sourceCrs().isGeographic():
            raise QgsProcessingException(
                "A camada está em coordenadas geográficas (graus). Reprojete para UTM SIRGAS 2000 (metros) antes de calcular o gradiente.")
        campo_carga = self.parameterAsString(parameters, self.CAMPO_CARGA, context)
        campo_nome = self.parameterAsString(parameters, self.CAMPO_NOME, context)
        campo_data = self.parameterAsString(parameters, self.CAMPO_DATA, context)
        nomes_campos = fonte.fields().names()
        if campo_carga not in nomes_campos:
            raise QgsProcessingException(f"O campo da carga ({campo_carga!r}) não existe na camada.")

        feicoes = list(fonte.getFeatures())
        if len(feicoes) != 3:
            raise QgsProcessingException(
                f"Preciso de exatamente 3 poços e vieram {len(feicoes)}. Selecione 3 poços da mesma campanha na camada e marque "
                "'Somente feições selecionadas' (ou use uma camada que tenha só 3 pontos).")

        pontos, nomes, datas = [], [], set()
        for i, f in enumerate(feicoes, 1):
            geom = f.geometry()
            if geom is None or geom.isEmpty():
                raise QgsProcessingException(f"O poço {i} está sem geometria.")
            p = geom.asPoint()
            carga = f[campo_carga]
            try:
                carga = float(carga)
            except (TypeError, ValueError):
                carga = None
            if carga is None or carga != carga:
                nome = f[campo_nome] if campo_nome in nomes_campos else i
                raise QgsProcessingException(
                    f"O poço {nome} está sem carga hidráulica (campo {campo_carga}). Falta cota da boca ou profundidade do NA: "
                    "sem nivelamento não dá para calcular o gradiente.")
            pontos.append((p.x(), p.y(), carga))
            nomes.append(str(f[campo_nome]) if campo_nome in nomes_campos else f"poço {i}")
            if campo_data in nomes_campos:
                v = f[campo_data]
                if v not in (None, "") and str(v) != "NULL":
                    datas.add(v.toString("dd/MM/yyyy") if hasattr(v, "toString") else str(v))
        if len(datas) > 1:
            feedback.pushWarning(
                f"Campanhas misturadas: os três poços têm datas diferentes ({', '.join(sorted(datas))}). "
                "O gradiente só faz sentido com poços medidos na mesma campanha.")
        if len(set(nomes)) < 3:
            feedback.pushWarning("Há poços repetidos entre os três escolhidos: confira a seleção.")

        try:
            r = hidraulica.gradiente_tres_pocos(pontos)
        except ValueError as erro:
            raise QgsProcessingException(str(erro))

        cargas = [p[2] for p in pontos]
        sink, destino = self.parameterAsSink(parameters, self.SAIDA, context, self.campos(), QgsWkbTypes.LineString, fonte.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.SAIDA))

        if r["azimute"] is None:
            feedback.pushWarning("As três cargas são iguais: o gradiente é zero e não há sentido de fluxo. Nenhuma seta foi criada.")
            sentido = "sem fluxo (cargas iguais)"
            azimute = None
        else:
            comprimento = self.parameterAsDouble(parameters, self.COMPRIMENTO, context) or None
            vertices = fluxo.seta_do_fluxo([(p[0], p[1]) for p in pontos], r["azimute"], comprimento)
            f = QgsFeature(self.campos())
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in vertices]))
            sentido = f"{r['cardeal']} ({r['azimute']:.0f}°)"
            f.setAttributes([r["gradiente"], r["azimute"], sentido, ", ".join(nomes), max(cargas), min(cargas)])
            sink.addFeature(f, QgsFeatureSink.FastInsert)
            azimute = r["azimute"]

        feedback.pushInfo(
            f"Poços: {', '.join(nomes)}. Gradiente = {r['gradiente']:.6f} m/m ({r['gradiente'] * 100:.3f} %). "
            + (f"Fluxo para {sentido}, da carga maior para a menor." if azimute is not None else "Sem sentido de fluxo.")
        )
        return {self.SAIDA: destino, self.GRADIENTE: r["gradiente"], self.AZIMUTE: azimute, self.SENTIDO: sentido}
