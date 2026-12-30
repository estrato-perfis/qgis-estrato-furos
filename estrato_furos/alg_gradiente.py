# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
from qgis.core import (
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingOutputNumber,
    QgsProcessingOutputString,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsWkbTypes,
)

from . import estilos
from .campos import DECIMAL, TEXTO, campo
from .comum import Algoritmo, campo_escolhido, conferir_datas, exigir_fonte, fator_da_carga, leitor_de_datas, ler_pontos, numero_ou_nada, repetir_avisos
from .nucleo import fluxo, hidraulica
from .nucleo.i18n import _, dia_escrito, fmt


GIRO_MAXIMO = 15.0  # graus


class GradienteTresPocosAlgorithm(Algoritmo):
    NOME = "gradiente_tres_pocos"
    GUIA = "/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo"
    ENTRADA = "ENTRADA"
    CAMPO_CARGA = "CAMPO_CARGA"
    CAMPO_NOME = "CAMPO_NOME"
    CAMPO_DATA = "CAMPO_DATA"
    COMPRIMENTO = "COMPRIMENTO"
    SAIDA = "SAIDA"
    GRADIENTE = "GRADIENTE"
    AZIMUTE = "AZIMUTE"
    SENTIDO = "SENTIDO"

    def displayName(self):  # noqa: N802
        return _("Gradiente hidráulico por três poços")

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFeatureSource(self.ENTRADA, _("Camada de poços (pontos)"), [QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_CARGA, _("Campo da carga hidráulica (m)"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Numeric, defaultValue="carga_hidraulica"))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_NOME, _("Campo do nome do poço"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Any, defaultValue="nome", optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_DATA, _("Campo da data da medição (para avisar de campanhas misturadas)"),
            parentLayerParameterName=self.ENTRADA, type=QgsProcessingParameterField.DataType.Any, defaultValue="data", optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.COMPRIMENTO, _("Comprimento da seta em metros (0 = automático)"),
            type=QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.SAIDA, _("Seta do sentido do fluxo"), type=QgsProcessing.SourceType.TypeVectorLine))
        self.addOutput(QgsProcessingOutputNumber(self.GRADIENTE, _("Gradiente hidráulico (m/m)")))
        self.addOutput(QgsProcessingOutputNumber(self.AZIMUTE, _("Azimute do fluxo (graus)")))
        self.addOutput(QgsProcessingOutputString(self.SENTIDO, _("Sentido do fluxo")))

    @staticmethod
    def campos():
        f = QgsFields()
        for nome, tipo in (("gradiente", DECIMAL), ("azimute", DECIMAL), ("sentido", TEXTO), ("pocos", TEXTO), ("carga_max", DECIMAL), ("carga_min", DECIMAL)):
            f.append(campo(nome, tipo))
        return f

    @staticmethod
    def _giro_por_centimetro(pontos, azimute):
        """Quanto o azimute gira (graus) com 1 cm de erro na carga de um dos poços: diz se o resultado aguenta o erro da leitura."""
        maior = 0.0
        for i in range(3):
            for erro in (-0.01, 0.01):
                outro = hidraulica.gradiente_tres_pocos([(x, y, h + (erro if k == i else 0)) for k, (x, y, h) in enumerate(pontos)])["azimute"]
                maior = max(maior, 180.0 if outro is None else abs((outro - azimute + 180) % 360 - 180))
        return maior

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        fonte = exigir_fonte(self, parameters, self.ENTRADA, context)
        campo_carga = self.parameterAsString(parameters, self.CAMPO_CARGA, context)
        if campo_carga not in fonte.fields().names():
            raise QgsProcessingException(_("O campo da carga ({campo}) não existe na camada.", campo=repr(campo_carga)))
        campo_nome = campo_escolhido(self, parameters, self.CAMPO_NOME, context, fonte.fields())
        campo_data = campo_escolhido(self, parameters, self.CAMPO_DATA, context, fonte.fields())

        total = fonte.featureCount()
        if total >= 0 and total != 3:
            raise QgsProcessingException(_(
                "Preciso de exatamente 3 poços e vieram {n}. Selecione 3 poços da mesma campanha na camada e marque "
                "'Somente feições selecionadas'. Para usar todos os poços de uma vez, use \"Mapa potenciométrico\".", n=total))
        lidos, crs = ler_pontos(self, fonte, context, feedback, campo_nome)
        if len(lidos) != 3:
            raise QgsProcessingException(_("Só {n} dos 3 poços têm posição no mapa.", n=len(lidos)))

        pontos, nomes, datas, leituras = [], [], set(), []
        fator = fator_da_carga(campo_carga, fonte.sourceCrs(), feedback)
        ler_data = leitor_de_datas(lidos, campo_data, feedback)
        for f, x, y, nome in lidos:
            carga = numero_ou_nada(f[campo_carga])
            if carga is None:
                raise QgsProcessingException(_(
                    "O poço {nome} está sem carga hidráulica (campo {campo}). Falta cota da boca ou profundidade do NA: "
                    "sem nivelamento não dá para calcular o gradiente.", nome=nome, campo=campo_carga))
            pontos.append((x, y, carga * fator))
            nomes.append(nome)
            dia = ler_data(f[campo_data]) if campo_data else None
            leituras.append((nome, f[campo_data] if campo_data else None, dia))
            if dia:
                datas.add(dia)
        if len(datas) > 1:
            feedback.pushWarning(_(
                "Campanhas misturadas: os três poços têm datas diferentes ({datas}). O gradiente só faz sentido com poços medidos na mesma campanha.",
                datas=", ".join(dia_escrito(d) for d in sorted(datas))))
        if len(set(nomes)) < 3:
            feedback.pushWarning(_("Há poços repetidos entre os três escolhidos: confira a seleção."))

        conferir_datas(leituras, feedback)
        repetir_avisos([(f, nome) for f, _x, _y, nome in lidos], feedback)
        try:
            r = hidraulica.gradiente_tres_pocos(pontos)
        except ValueError:
            raise QgsProcessingException(_("Os três poços estão alinhados ou quase alinhados (ou dois coincidem): o plano fica instável. Use poços que formem um triângulo bem aberto."))

        cargas = [p[2] for p in pontos]
        sink, destino = self.parameterAsSink(parameters, self.SAIDA, context, self.campos(), QgsWkbTypes.Type.LineString, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.SAIDA))

        azimute = r["azimute"]
        if azimute is None:
            feedback.pushWarning(_("As três cargas são iguais: o gradiente é zero e não há sentido de fluxo. Nenhuma seta foi criada."))
            sentido = _("sem fluxo (cargas iguais)")
        else:
            comprimento = self.parameterAsDouble(parameters, self.COMPRIMENTO, context) or None
            vertices = fluxo.seta_do_fluxo([(p[0], p[1]) for p in pontos], azimute, comprimento)
            f = QgsFeature(self.campos())
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in vertices]))
            sentido = f"{_(r['cardeal'])} ({azimute:.0f}°)"
            f.setAttributes([r["gradiente"], azimute, sentido, ", ".join(nomes), max(cargas), min(cargas)])
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        resumo = _("Poços: {pocos}. Gradiente = {g} m/m ({p} %).", pocos=", ".join(nomes), g=fmt(r["gradiente"], 6), p=fmt(r["gradiente"] * 100, 3))
        feedback.pushInfo(resumo + " " + (_("Fluxo para {sentido}, da carga maior para a menor.", sentido=sentido) if azimute is not None else _("Sem sentido de fluxo.")))
        if azimute is not None:
            giro = self._giro_por_centimetro(pontos, azimute)
            if giro > GIRO_MAXIMO:
                feedback.pushWarning(_("Resultado sensível: 1 cm a mais ou a menos em um só poço muda o sentido do fluxo em até {g}°. Os poços formam um triângulo achatado, ou as cargas são quase iguais. Prefira o mapa com mais poços.", g=fmt(giro, 0)))
        self.despedida(feedback, _("Para o relatório de poços e campanhas de monitoramento:"))
        estilos.aplicar_ao_abrir(context, destino, estilos.setas)
        return {self.SAIDA: destino, self.GRADIENTE: r["gradiente"], self.AZIMUTE: azimute, self.SENTIDO: sentido}
