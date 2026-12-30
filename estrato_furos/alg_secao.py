# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import math
from html import escape

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterDefinition,
    QgsWkbTypes,
)

from . import estilos
from .campos import DECIMAL, TEXTO, campo
from .comum import Algoritmo, campo_escolhido, cota_zero_medida, eh_seco, exigir_fonte, gravar_dxf, ler_pontos, link, numero_ou_nada, vazio
from .nucleo import desenho, secao
from .nucleo.dxf import Dxf
from .nucleo.i18n import _, fmt, idioma

MAX_NO_DESENHO = 80


class FurosNaSecaoAlgorithm(Algoritmo):
    NOME = "furos_na_secao"
    GUIA = "/"
    ENTRADA = "ENTRADA"
    LINHA = "LINHA"
    CAMPO_SECAO = "CAMPO_SECAO"
    FAIXA = "FAIXA"
    CAMPO_NOME = "CAMPO_NOME"
    CAMPO_COTA = "CAMPO_COTA"
    CAMPO_PROF = "CAMPO_PROF"
    CAMPO_NA = "CAMPO_NA"
    CAMPO_CARGA = "CAMPO_CARGA"
    DXF = "DXF"
    EXAGERO = "EXAGERO"
    SAIDA = "SAIDA"
    PROJECOES = "PROJECOES"
    HTML = "HTML"

    def displayName(self):  # noqa: N802
        return _("Furos na linha da seção (distância, afastamento e desenho)")

    def initAlgorithm(self, config=None):  # noqa: N802
        def campo_opcional(nome, rotulo, padrao, camada=self.ENTRADA, tipo=QgsProcessingParameterField.DataType.Numeric):
            self.addParameter(QgsProcessingParameterField(nome, rotulo, parentLayerParameterName=camada, type=tipo, defaultValue=padrao, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource(self.ENTRADA, _("Camada de furos ou poços (pontos)"), [QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterFeatureSource(self.LINHA, _("Linha da seção (uma ou mais linhas)"), [QgsProcessing.SourceType.TypeVectorLine]))
        faixa = QgsProcessingParameterNumber(self.FAIXA, _("Afastamento máximo do furo até a linha, em metros"), type=QgsProcessingParameterNumber.Type.Double, defaultValue=50.0, minValue=0.01)
        self.addParameter(faixa)
        campo_opcional(self.CAMPO_NOME, _("Campo do nome do furo"), "nome", tipo=QgsProcessingParameterField.DataType.Any)
        campo_opcional(self.CAMPO_COTA, _("Campo da cota da boca (m)"), "cota_boca")
        campo_opcional(self.CAMPO_PROF, _("Campo da profundidade do furo (m)"), "prof_total")
        campo_opcional(self.CAMPO_NA, _("Campo da profundidade do NA (m)"), "prof_na")
        campo_opcional(self.CAMPO_CARGA, _("Campo da cota do NA ou da carga (m), que vale mais que a profundidade"), "carga_hidraulica")
        campo_opcional(self.CAMPO_SECAO, _("Campo do nome da seção, na camada da linha"), None, camada=self.LINHA, tipo=QgsProcessingParameterField.DataType.Any)
        exagero = QgsProcessingParameterNumber(self.EXAGERO, _("Exagero vertical do desenho (0 = automático)"), type=QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0, maxValue=100.0)
        exagero.setFlags(exagero.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
        self.addParameter(exagero)
        self.addParameter(QgsProcessingParameterFeatureSink(self.SAIDA, _("Furos da seção"), type=QgsProcessing.SourceType.TypeVectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(self.PROJECOES, _("Projeção dos furos na linha"), type=QgsProcessing.SourceType.TypeVectorLine, optional=True, createByDefault=True))
        self.addParameter(QgsProcessingParameterFileDestination(self.HTML, _("Desenho e tabela (página HTML)"), fileFilter="HTML (*.html)", optional=True, createByDefault=True))
        self.addParameter(QgsProcessingParameterFileDestination(self.DXF, _("Seção em DXF para CAD"), fileFilter="DXF (*.dxf)", optional=True, createByDefault=False))

    @staticmethod
    def campos():
        f = QgsFields()
        for nome, tipo in (("secao", TEXTO), ("furo", TEXTO), ("distancia", DECIMAL), ("afastamento", DECIMAL), ("lado", TEXTO), ("cota_boca", DECIMAL),
                           ("prof_total", DECIMAL), ("prof_na", DECIMAL), ("cota_na", DECIMAL), ("aviso", TEXTO)):
            f.append(campo(nome, tipo))
        return f

    def _linhas(self, parameters, context, crs, feedback):
        fonte = exigir_fonte(self, parameters, self.LINHA, context)
        campo_secao = campo_escolhido(self, parameters, self.CAMPO_SECAO, context, fonte.fields())
        conversor = QgsCoordinateTransform(fonte.sourceCrs(), crs, context.transformContext())
        saida = []
        for f in fonte.getFeatures():
            geom = f.geometry()
            if geom is None or geom.isEmpty():
                continue
            # Linha multiparte com um trecho só é o comum em shapefile; vários trechos soltos viram seções separadas.
            for parte in geom.constParts():
                vertices = []
                for v in parte.vertices():
                    p = conversor.transform(v.x(), v.y())
                    vertices.append((p.x(), p.y()))
                if len(vertices) < 2 or secao.comprimento(vertices) <= 0:
                    feedback.pushWarning(_("Uma linha sem comprimento foi ignorada."))
                    continue
                n = len(saida) + 1
                saida.append((str(f[campo_secao]) if campo_secao and not vazio(f[campo_secao]) else _("Seção {n}", n=n), vertices))
        if not saida:
            raise QgsProcessingException(_("A camada da seção não tem nenhuma linha. Desenhe a linha da seção e rode de novo."))
        if len(saida) > 50:
            raise QgsProcessingException(_("São {n} linhas. Selecione as linhas de seção e marque 'Somente feições selecionadas'.", n=len(saida)))
        return saida

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        fonte = exigir_fonte(self, parameters, self.ENTRADA, context)
        c = {k: campo_escolhido(self, parameters, k, context, fonte.fields()) for k in (self.CAMPO_NOME, self.CAMPO_COTA, self.CAMPO_PROF, self.CAMPO_NA, self.CAMPO_CARGA)}
        lidos, crs = ler_pontos(self, fonte, context, feedback, c[self.CAMPO_NOME])
        linhas = self._linhas(parameters, context, crs, feedback)
        faixa = self.parameterAsDouble(parameters, self.FAIXA, context)
        exagero = self.parameterAsDouble(parameters, self.EXAGERO, context)

        def valor(f, chave):
            return numero_ou_nada(f[c[chave]]) if c[chave] else None
        furos = [{"nome": nome, "x": x, "y": y, "topo": valor(f, self.CAMPO_COTA), "prof": valor(f, self.CAMPO_PROF), "na": valor(f, self.CAMPO_NA),
                  "cota_na": valor(f, self.CAMPO_CARGA), "seco": eh_seco(f), "zero_medido": cota_zero_medida(f),
                  # O carregamento recusou a carga: desenhar cota menos NA traria o erro de volta.
                  "recusada": bool(c[self.CAMPO_CARGA]) and vazio(f[c[self.CAMPO_CARGA]]) and "aviso" in f.fields().names() and not vazio(f["aviso"])} for f, x, y, nome in lidos]
        avisos = []
        no_dxf, x_dxf = Dxf(), 0.0
        cotas = [f["topo"] for f in furos if f["topo"] is not None]
        tudo_zero = bool(cotas) and not any(cotas) and not any(f["zero_medido"] for f in furos)
        if tudo_zero:
            avisos.append(_("Todas as cotas são 0,00: o desenho mostra profundidade, não cota. Os topos saem no mesmo nível."))

        campos = self.campos()
        sink, destino = self.parameterAsSink(parameters, self.SAIDA, context, campos, QgsWkbTypes.Type.Point, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.SAIDA))
        campos_proj = QgsFields()
        for nome, tipo in (("secao", TEXTO), ("furo", TEXTO), ("afastamento", DECIMAL)):
            campos_proj.append(campo(nome, tipo))
        proj, destino_proj = self.parameterAsSink(parameters, self.PROJECOES, context, campos_proj, QgsWkbTypes.Type.LineString, crs)

        blocos, total, desenhos = [], 0, []
        for nome_secao, vertices in linhas:
            if feedback.isCanceled():
                break
            tamanho = secao.comprimento(vertices)
            dentro, nas_pontas = [], []
            for f in furos:
                r = secao.projetar((f["x"], f["y"]), vertices)
                if r["afastamento"] > faixa:
                    continue
                if r["na_ponta"]:
                    nas_pontas.append(f["nome"])
                    continue
                dentro.append({**f, **r, "distancia": r["distancia"]})
            dentro.sort(key=lambda f: (f["distancia"], f["nome"]))
            total += len(dentro)
            if nas_pontas:
                avisos.append(_("{secao}: {nomes} ficam além do começo ou do fim da linha e não entraram. Estique a linha para incluí-los.", secao=nome_secao, nomes=", ".join(nas_pontas[:15])))
            tabela, no_desenho, sem_cota, fundos, recusados = [], [], [], [], []
            for f in dentro:
                nota = None
                if f["topo"] is None:
                    nota = _("sem cota")
                elif f["topo"] == 0 and not tudo_zero and not f["zero_medido"]:
                    nota = _("cota 0,00: conferir")
                if nota:
                    sem_cota.append(f["nome"])
                else:
                    no_desenho.append(f)
                if nota or tudo_zero:
                    f["cota_na"] = -f["na"] if tudo_zero and f["na"] is not None else None
                elif f["recusada"] and f["na"] is not None:
                    recusados.append(f["nome"])
                    nota = _("NA sem carga hidráulica: ver o aviso da camada")
                elif f["cota_na"] is None and f["na"] is not None:
                    f["cota_na"] = f["topo"] - f["na"]
                if f["prof"] and f["cota_na"] is not None and f["cota_na"] < f["topo"] - f["prof"] - 0.005:
                    nota = _("NA abaixo do fundo do furo")
                    fundos.append(f["nome"])
                cota_na = None if tudo_zero else f["cota_na"]
                lado = {"E": _("esquerda"), "D": _("direita"), "": _("na linha")}[f["lado"]]
                g = QgsFeature(campos)
                g.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(f["x"], f["y"])))
                g.setAttributes([nome_secao, f["nome"], round(f["distancia"], 3), round(f["afastamento"], 3), lado, f["topo"], f["prof"], f["na"], cota_na, nota])
                sink.addFeature(g, QgsFeatureSink.Flag.FastInsert)
                if proj is not None and f["afastamento"] > 0.005:
                    g = QgsFeature(campos_proj)
                    g.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(f["x"], f["y"]), QgsPointXY(*f["pe"])]))
                    g.setAttributes([nome_secao, f["nome"], round(f["afastamento"], 3)])
                    proj.addFeature(g, QgsFeatureSink.Flag.FastInsert)

                def escrito(v, casas=2):
                    return "—" if v is None else fmt(v, casas)
                tabela.append([f["nome"], fmt(f["distancia"]), fmt(f["afastamento"]), lado, escrito(f["topo"]) + (" *" if nota and f["topo"] is not None else ""), escrito(f["prof"]),
                               _("seco") if f["seco"] and f["na"] is None else escrito(f["na"]), escrito(cota_na)])
            if sem_cota:
                avisos.append(_("{secao}: {nomes} sem cota (ou com cota 0,00, que costuma ser campo não preenchido). Estão na tabela, mas não no desenho.", secao=nome_secao, nomes=", ".join(sem_cota[:15])))
            if recusados:
                avisos.append(_("{secao}: {nomes} têm NA, mas o carregamento não calculou a carga (veja o campo \"aviso\" da camada). O NA deles não foi desenhado.", secao=nome_secao, nomes=", ".join(recusados[:15])))
            if fundos:
                avisos.append(_("{secao}: em {nomes} o NA está mais fundo que o furo. Confira antes de usar o desenho.", secao=nome_secao, nomes=", ".join(fundos[:15])))
            if not dentro:
                avisos.append(_("{secao}: nenhum furo a até {faixa} m da linha.", secao=nome_secao, faixa=fmt(faixa, 0)))
            legenda = _("Comprimento da linha: {m} m. Furos a até {faixa} m.", m=fmt(tamanho), faixa=fmt(faixa, 0))
            if len(no_desenho) > MAX_NO_DESENHO:
                avisos.append(_("{secao}: são {n} furos, demais para o desenho. Diminua o afastamento máximo.", secao=nome_secao, n=len(no_desenho)))
            elif no_desenho:
                dobras, andado = [], 0.0
                for a, b in zip(vertices, vertices[1:-1]):
                    andado += math.dist(a, b)
                    dobras.append(andado)
                usado = desenho.secao_svg(tamanho, no_desenho, exagero, nome_secao, dobras)[1]
                desenhos.append((len(blocos), tamanho, no_desenho, usado, nome_secao, dobras))
            blocos.append([nome_secao, None, legenda, tabela])
            feedback.pushInfo(_("{secao}: {n} furo(s) em {m} m de linha.", secao=nome_secao, n=len(dentro), m=fmt(tamanho)))
        # O mesmo exagero em todas as seções, para poderem ser comparadas; lado a lado no DXF, cada uma começando em X redondo.
        comum = min((d[3] for d in desenhos), default=1)
        for i, tamanho, no_desenho, _usado, nome_secao, dobras in desenhos:
            blocos[i][1] = desenho.secao_svg(tamanho, no_desenho, comum, nome_secao, dobras)[0]
            altura = desenho.altura_de_texto(tamanho)
            desenho.secao_no_dxf(no_dxf, x_dxf, tamanho, no_desenho, comum, nome_secao, altura, dobras)
            x_dxf = math.ceil((x_dxf + tamanho + altura * 20) / 100) * 100.0
            blocos[i][2] += " " + _("Exagero vertical: {v} vezes. A linha tracejada só liga as bocas dos furos: não é o terreno medido. O triângulo azul é o nível d'água. Não há interpretação das camadas.", v=fmt(comum, 1))
        for a in avisos:
            feedback.pushWarning(a)

        saida = {self.SAIDA: destino}
        estilos.aplicar_ao_abrir(context, destino, estilos.pontos_da_secao)
        if proj is not None:
            saida[self.PROJECOES] = destino_proj
            estilos.aplicar_ao_abrir(context, destino_proj, estilos.projecoes)
        caminho = self.parameterAsFileOutput(parameters, self.HTML, context)
        if caminho:
            rodape = (escape(_("Feito com o plugin do QGIS Estrato: furos e poços. Apoio ao trabalho: não substitui o responsável técnico."))
                      + f' {escape(_("Seção com camadas, legenda e folha pronta:"))} <a href="{escape(link("/", "secao-html", self.NOME))}">estratoperfis.com.br</a>')
            with open(caminho, "w", encoding="utf-8") as arquivo:
                arquivo.write(desenho.pagina_html(_("Furos na linha da seção"), blocos, avisos, rodape, {"pt": "pt-BR"}.get(idioma(), idioma())))
            saida[self.HTML] = caminho
        caminho = self.parameterAsFileOutput(parameters, self.DXF, context)
        if caminho and no_dxf.camadas:
            gravar_dxf(caminho, no_dxf)
            saida[self.DXF] = caminho
            feedback.pushInfo(_("DXF da seção gravado: X é a distância na linha e Y é a cota vezes {v}, o exagero vertical. Para Y ser a cota de verdade, use exagero 1.", v=fmt(comum, 1)))
        self.despedida(feedback, _("Para a seção com camadas, legenda e folha pronta:"))
        return saida
