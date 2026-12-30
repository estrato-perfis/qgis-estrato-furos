# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFile,
    QgsProcessingParameterString,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate

from . import estilos, leitura
from .campos import DATA, DECIMAL, INTEIRO, TEXTO, campo
from .comum import Algoritmo
from .nucleo import csv_pocos, utm
from .nucleo.i18n import _, fmt

SEPARADORES = [None, ";", ",", "\t"]
FUSOS = [None] + [f"{f}S" for f in range(18, 26)] + [f"{f}N" for f in range(18, 23)]
MAX_EXTRAS = 100


def _data(d):
    return QDate(d.year, d.month, d.day) if d else None


class CarregarCsvAlgorithm(Algoritmo):
    NOME = "carregar_csv"
    ENTRADA = "ENTRADA"
    SEPARADOR = "SEPARADOR"
    FUSO = "FUSO"
    COTA_ZERO = "COTA_ZERO"
    ABA = "ABA"
    SAIDA = "SAIDA"

    def displayName(self):  # noqa: N802
        return _("Carregar furos e poços de CSV ou Excel (UTM SIRGAS 2000)")

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFile(
            self.ENTRADA, _("Arquivo de furos e poços (CSV, Excel ou LibreOffice)"),
            fileFilter=_("Tabelas") + " (*.csv *.txt *.tsv *.xlsx *.xlsm *.xls *.ods);;" + _("Todos os arquivos") + " (*.*)"))
        self.addParameter(QgsProcessingParameterEnum(
            self.FUSO, _("Fuso UTM, se o arquivo não disser"), options=[_("O arquivo diz")] + FUSOS[1:], defaultValue=0))
        self.addParameter(QgsProcessingParameterBoolean(self.COTA_ZERO, _("Cota 0,00 é valor medido (desmarcado: trato como cota não preenchida)"), defaultValue=False))
        separador = QgsProcessingParameterEnum(
            self.SEPARADOR, _("Separador de colunas do CSV"),
            options=[_("Detectar sozinho"), _("Ponto e vírgula ( ; )"), _("Vírgula ( , )"), _("Tabulação")], defaultValue=0)
        aba = QgsProcessingParameterString(self.ABA, _("Aba da planilha (vazio: a primeira que tiver as colunas)"), optional=True)
        for p in (separador, aba):
            p.setFlags(p.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
            self.addParameter(p)
        self.addParameter(QgsProcessingParameterFeatureSink(self.SAIDA, _("Furos e poços"), type=QgsProcessing.SourceType.TypeVectorPoint))

    @staticmethod
    def campos():
        """Os dez primeiros são os da versão 0.1.0, na mesma ordem; os novos vêm depois."""
        f = QgsFields()
        for nome, tipo in (("nome", TEXTO), ("e", DECIMAL), ("n", DECIMAL), ("fuso", INTEIRO), ("hemisferio", TEXTO), ("cota_boca", DECIMAL),
                           ("prof_na", DECIMAL), ("data", DATA), ("carga_hidraulica", DECIMAL), ("fuso_orig", TEXTO),
                           ("cota_ref", DECIMAL), ("prof_total", DECIMAL), ("data_furo", DATA), ("tipo_na", TEXTO), ("excluido", INTEIRO), ("aviso", TEXTO)):
            f.append(campo(nome, tipo))
        return f

    @staticmethod
    def _juntar_extras(campos, extras):
        usados = {n.lower() for n in campos.names()} | {"fid", "ogc_fid", "geom", "geometry"}
        for nome, eh_numero in extras[:MAX_EXTRAS]:
            base = " ".join(nome.replace('"', "").split())[:50] or "coluna"
            final, k = base, 2
            while final.lower() in usados:
                final, k = f"{base}_{k}", k + 1
            usados.add(final.lower())
            campos.append(campo(final, DECIMAL if eh_numero else TEXTO))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        caminho = self.parameterAsFile(parameters, self.ENTRADA, context)
        separador = SEPARADORES[self.parameterAsEnum(parameters, self.SEPARADOR, context)]
        fuso = FUSOS[self.parameterAsEnum(parameters, self.FUSO, context)]
        cota_zero = self.parameterAsBool(parameters, self.COTA_ZERO, context)
        aba = self.parameterAsString(parameters, self.ABA, context)
        try:
            resultado, aba_usada = leitura.abrir(caminho, separador, aba, fuso, cota_zero)
        except (OSError, csv_pocos.ErroCsv) as erro:
            raise QgsProcessingException(str(erro))
        if aba_usada:
            feedback.pushInfo(_("Aba lida: {aba}.", aba=aba_usada))
        feedback.pushInfo(_("Colunas que entendi: {lista}.", lista="; ".join(f'{o_que} = "{titulo}"' for o_que, titulo in resultado.colunas)))
        if resultado.ignoradas:
            feedback.pushInfo(_("Colunas que foram junto, mas fora da conta: {lista}.", lista=", ".join(f'"{t}"' for t in resultado.ignoradas[:40])))
        for aviso in resultado.avisos:
            feedback.pushWarning(aviso)

        crs = QgsCoordinateReferenceSystem.fromEpsgId(resultado.epsg)
        if not crs.isValid():
            raise QgsProcessingException(_("O QGIS não conhece o EPSG:{epsg}.", epsg=resultado.epsg))
        campos = self.campos()
        self._juntar_extras(campos, resultado.extras)
        sink, destino = self.parameterAsSink(parameters, self.SAIDA, context, campos, QgsWkbTypes.Type.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.SAIDA))

        for p in resultado.pocos:
            if feedback.isCanceled():
                break
            f = QgsFeature(campos)
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(p.e, p.n)))
            f.setAttributes([
                p.nome, p.e, p.n, p.fuso, p.hemisferio, p.cota_boca, p.prof_na, _data(p.data), p.carga, p.fuso_original,
                p.cota_ref, p.prof_total, _data(p.data_furo), p.tipo_na, int(p.excluido), "; ".join(dict.fromkeys(p.notas)) or None,
                *[None if v == "" else v for v in p.extras[:MAX_EXTRAS]],
            ])
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        secos = [p.nome for p in resultado.pocos if p.seco]
        if secos:
            feedback.pushInfo(_("Secos nessa medição, sem carga hidráulica: {nomes}.", nomes=", ".join(secos[:20]) + ("..." if len(secos) > 20 else "")))
        com_carga = sum(1 for p in resultado.pocos if p.carga is not None)
        feedback.pushInfo(_("{n} ponto(s) em SIRGAS 2000 / UTM {zona} (EPSG:{epsg}); {c} com carga hidráulica.",
                            n=len(resultado.pocos), zona=f"{resultado.fuso}{resultado.hemisferio}", epsg=resultado.epsg, c=com_carga))
        primeiro = resultado.pocos[0]
        lat, lon = utm.utm_para_latlon(primeiro.e, primeiro.n, primeiro.fuso, primeiro.hemisferio)
        feedback.pushInfo(_("Confira o lugar: {nome} ficou na latitude {lat} e longitude {lon}.", nome=primeiro.nome, lat=fmt(lat, 5), lon=fmt(lon, 5)))
        self.despedida(feedback, _("Para fazer o boletim ou o perfil destes furos:"))
        estilos.aplicar_ao_abrir(context, destino, estilos.pontos)
        return {self.SAIDA: destino}
