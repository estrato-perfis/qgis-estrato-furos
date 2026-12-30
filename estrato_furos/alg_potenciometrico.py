# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import math
import re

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
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
    QgsWkbTypes,
)

from . import estilos
from .campos import DECIMAL, INTEIRO, TEXTO, campo
from .comum import Algoritmo, campo_escolhido, conferir_datas, exigir_fonte, fator_da_carga, leitor_de_datas, ler_pontos, numero_ou_nada, repetir_avisos, vazio
from .nucleo import csv_pocos, fluxo
from .nucleo import potenciometria as pot
from .nucleo.i18n import _, dia_escrito as _dia, fmt, idioma

# Dois poços a menos disto um do outro (m) contam como o mesmo lugar no mapa.
MESMO_LUGAR_M = 0.05
# Abaixo disto o plano médio não representa a área, e a seta geral enganaria no mapa.
R2_MINIMO = 0.7


class MapaPotenciometricoAlgorithm(Algoritmo):
    NOME = "mapa_potenciometrico"
    ENTRADA = "ENTRADA"
    CAMPO_CARGA = "CAMPO_CARGA"
    CAMPO_NOME = "CAMPO_NOME"
    CAMPO_DATA = "CAMPO_DATA"
    CAMPANHA = "CAMPANHA"
    EQUIDISTANCIA = "EQUIDISTANCIA"
    SUAVIZAR = "SUAVIZAR"
    LADO_MAXIMO = "LADO_MAXIMO"
    ISOLINHAS = "ISOLINHAS"
    SETAS = "SETAS"

    def displayName(self):  # noqa: N802
        return _("Mapa potenciométrico (isolinhas, setas de fluxo e gradiente)")

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFeatureSource(self.ENTRADA, _("Camada de poços (pontos)"), [QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_CARGA, _("Campo da carga hidráulica (m), não o da profundidade da água"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Numeric, defaultValue="carga_hidraulica"))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_NOME, _("Campo do nome do poço"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Any, defaultValue="nome", optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_DATA, _("Campo da data da medição"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Any, defaultValue="data", optional=True))
        self.addParameter(QgsProcessingParameterString(
            self.CAMPANHA, _("Campanha: uma data ou um período, como 13/03/2026 ou 13/03/2026 a 14/03/2026 (vazio: todas)"), optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.EQUIDISTANCIA, _("Equidistância das isolinhas em metros (0 = automática)"),
            type=QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterBoolean(self.SUAVIZAR, _("Arredondar as isolinhas (só o desenho)"), defaultValue=False))
        lado = QgsProcessingParameterNumber(
            self.LADO_MAXIMO, _("Não ligar poços a mais de tantos metros um do outro (0 = sem limite)"),
            type=QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0)
        lado.setFlags(lado.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
        self.addParameter(lado)
        self.addParameter(QgsProcessingParameterFeatureSink(self.ISOLINHAS, _("Isolinhas da carga hidráulica"), type=QgsProcessing.SourceType.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(self.SETAS, _("Setas do fluxo"), type=QgsProcessing.SourceType.TypeVectorLine, optional=True, createByDefault=True))
        self.addOutput(QgsProcessingOutputNumber("GRADIENTE", _("Gradiente hidráulico médio (m/m)")))
        self.addOutput(QgsProcessingOutputNumber("AZIMUTE", _("Azimute do fluxo (graus)")))
        self.addOutput(QgsProcessingOutputString("SENTIDO", _("Sentido do fluxo")))
        self.addOutput(QgsProcessingOutputNumber("R2", _("Ajuste do plano médio (R²)")))
        self.addOutput(QgsProcessingOutputNumber("POCOS", _("Poços usados")))

    @staticmethod
    def campos_isolinhas():
        f = QgsFields()
        f.append(campo("nivel", DECIMAL))
        f.append(campo("campanha", TEXTO))
        return f

    @staticmethod
    def campos_setas():
        f = QgsFields()
        for nome, tipo in (("tipo", TEXTO), ("gradiente", DECIMAL), ("azimute", DECIMAL), ("sentido", TEXTO), ("pocos", TEXTO), ("n_pocos", INTEIRO), ("r2", DECIMAL), ("campanha", TEXTO)):
            f.append(campo(nome, tipo))
        return f

    @staticmethod
    def periodo(texto):
        """'10/03/2026' ou '10/03/2026 a 12/03/2026' -> (início, fim)."""
        partes = [p for p in re.split(r"\s+(?:a|à|ate|até|to|-|–)\s+", texto.strip(), flags=re.IGNORECASE) if p]
        try:
            dias = [csv_pocos.data(p) for p in partes]
        except ValueError:
            dias = []
        if idioma() == "en" and any(csv_pocos.dia_e_mes_em_duvida(p) for p in partes):
            raise QgsProcessingException(_("A campanha {texto} pode ser lida com o dia ou com o mês na frente. Escreva AAAA-MM-DD.", texto=repr(texto)))
        if len(dias) not in (1, 2):
            raise QgsProcessingException(_("Não entendi a campanha {texto}. Escreva uma data (10/03/2026) ou um período (10/03/2026 a 12/03/2026).", texto=repr(texto)))
        return min(dias), max(dias)

    def _escolher(self, lidos, campo_carga, campo_data, campanha, fator, feedback):
        """[(x, y, carga, nome)] dos poços que entram na conta. Diz no registro quem ficou de fora e por quê."""
        periodo = self.periodo(campanha) if campanha.strip() else None
        if periodo and not campo_data:
            raise QgsProcessingException(_("Para escolher a campanha, indique o campo da data da medição."))
        self.entraram = []  # (feição, nome) das linhas que entram na conta
        usados, sem_carga, excluidos, por_dia, fora, datas = [], [], [], {}, 0, []
        ler_data, ilegiveis = leitor_de_datas(lidos, campo_data, feedback), 0
        for f, x, y, nome in lidos:
            dia = ler_data(f[campo_data]) if campo_data else None
            if periodo and not (dia and periodo[0] <= dia <= periodo[1]):
                fora += 1
                ilegiveis += dia is None and not vazio(f[campo_data])
                if dia:
                    por_dia[dia] = por_dia.get(dia, 0) + 1
                continue
            if "excluido" in f.fields().names() and not vazio(f["excluido"]) and str(f["excluido"]).strip().lower() in ("1", "1.0", "true", "sim", "s"):
                excluidos.append(nome)
                continue
            carga = numero_ou_nada(f[campo_carga])
            if carga is None:
                sem_carga.append(nome)
                continue
            if dia:
                por_dia[dia] = por_dia.get(dia, 0) + 1
            usados.append((x, y, carga * fator, nome, dia))
            self.entraram.append((f, nome))
            datas.append((nome, f[campo_data] if campo_data else None, dia))
        lista_dias = ", ".join(f"{_dia(d)} ({n})" for d, n in sorted(por_dia.items())[:12])
        if ilegiveis:
            feedback.pushWarning(_("{n} poço(s) ficaram fora da campanha porque a data não pôde ser lida. Escreva as datas como AAAA-MM-DD.", n=ilegiveis))
        if periodo:
            if not usados:
                raise QgsProcessingException(_("Nenhum poço com carga nessa campanha. Datas da camada (e quantos poços): {datas}.", datas=lista_dias or _("nenhuma")))
            feedback.pushInfo(_("Campanha {de} a {ate}: {n} poço(s) entram e {fora} ficam de fora.", de=_dia(periodo[0]), ate=_dia(periodo[1]), n=len(usados), fora=fora))
        elif len(por_dia) > 1:
            if len({u[3].strip().lower() for u in usados}) < len(usados):
                raise QgsProcessingException(_("A camada tem mais de uma campanha para o mesmo poço. Preencha \"Campanha\" com uma destas datas (e quantos poços): {datas}.", datas=lista_dias))
            feedback.pushWarning(_("Campanhas misturadas: os poços têm datas diferentes ({datas}). O mapa só faz sentido com poços medidos na mesma campanha.", datas=lista_dias))
        if campo_data and not periodo:
            conferir_datas(datas, feedback)
        if sem_carga:
            feedback.pushWarning(_("{n} poço(s) sem carga hidráulica ficaram de fora: {nomes}.", n=len(sem_carga), nomes=", ".join(sem_carga[:20]) + ("..." if len(sem_carga) > 20 else "")))
        if excluidos:
            feedback.pushWarning(_("{n} poço(s) marcados como excluídos ficaram de fora: {nomes}.", n=len(excluidos), nomes=", ".join(excluidos[:20])))
        return usados

    @staticmethod
    def _sem_coincidentes(usados, feedback):
        """Um valor por lugar. Mesmo lugar com cargas diferentes é poço multinível ou campanha misturada: não há mapa possível."""
        unicos = {}
        for u in usados:
            cx, cy = math.floor(u[0] / MESMO_LUGAR_M), math.floor(u[1] / MESMO_LUGAR_M)
            igual = next((v for i in (-1, 0, 1) for j in (-1, 0, 1) for v in [unicos.get((cx + i, cy + j))] if v and math.dist(v[:2], u[:2]) < MESMO_LUGAR_M), None)
            if igual is None:
                unicos[(cx, cy)] = u
            elif abs(igual[2] - u[2]) > 0.0005:
                raise QgsProcessingException(_(
                    "{a} ({ha} m) e {b} ({hb} m) estão no mesmo lugar com cargas diferentes. Isso acontece com poços multinível ou campanhas misturadas. "
                    "Selecione só os poços do mesmo aquífero e da mesma campanha e marque 'Somente feições selecionadas'.",
                    a=igual[3], ha=fmt(igual[2]), b=u[3], hb=fmt(u[2])))
            else:
                feedback.pushWarning(_("{a} e {b} estão no mesmo lugar, com a mesma carga. Contei uma vez só.", a=igual[3], b=u[3]))
        return list(unicos.values())

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        fonte = exigir_fonte(self, parameters, self.ENTRADA, context)
        campo_carga = self.parameterAsString(parameters, self.CAMPO_CARGA, context)
        if campo_carga not in fonte.fields().names():
            raise QgsProcessingException(_("O campo da carga ({campo}) não existe na camada.", campo=repr(campo_carga)))
        if re.match(r"(prof|na$|n_a|nivel|depth|dtw)", csv_pocos._normalizar(campo_carga)) and campo_carga != "nivel":
            feedback.pushWarning(_("O campo {campo} parece ser profundidade da água, e não carga hidráulica. O mapa de fluxo precisa da carga (cota menos profundidade).", campo=campo_carga))
        campo_nome = campo_escolhido(self, parameters, self.CAMPO_NOME, context, fonte.fields())
        campo_data = campo_escolhido(self, parameters, self.CAMPO_DATA, context, fonte.fields())
        lidos, crs = ler_pontos(self, fonte, context, feedback, campo_nome)
        usados = self._escolher(lidos, campo_carga, campo_data, self.parameterAsString(parameters, self.CAMPANHA, context) or "",
                                fator_da_carga(campo_carga, fonte.sourceCrs(), feedback), feedback)
        usados = self._sem_coincidentes(usados, feedback)
        if len(usados) < 3:
            raise QgsProcessingException(_("Preciso de pelo menos 3 poços com carga hidráulica e só há {n}.", n=len(usados)))
        if len(usados) > pot.MAX_PONTOS:
            raise QgsProcessingException(_("São {n} poços, e o limite é {m}. Selecione uma parte da camada.", n=len(usados), m=pot.MAX_PONTOS))

        pontos = [u[:3] for u in usados]
        nomes = [u[3] for u in usados]
        repetir_avisos(self.entraram, feedback)
        for i, d in csv_pocos.distantes(pontos):
            feedback.pushWarning(_("{nome} fica a {d} km dos outros poços e estica o mapa inteiro. Confira a coordenada ou tire-o da seleção.", nome=nomes[i], d=fmt(d / 1000, 1)))
        dias = sorted({u[4] for u in usados if u[4]})
        self.campanha = (_dia(dias[0]) + (f" - {_dia(dias[-1])}" if len(dias) > 1 else "")) if dias else None
        triangulos = pot.triangular([p[:2] for p in pontos], feedback.isCanceled)
        if feedback.isCanceled():
            return {}
        todos = len(triangulos)
        triangulos = pot.filtrar_triangulos(pontos, triangulos, self.parameterAsDouble(parameters, self.LADO_MAXIMO, context))
        if not triangulos:
            raise QgsProcessingException(_("Os poços estão todos na mesma linha: não há área para desenhar isolinhas. Inclua um poço fora da linha.") if not todos
                                         else _("Nenhum triângulo de poços cabe na distância máxima pedida. Aumente-a ou deixe 0."))

        cargas = [p[2] for p in pontos]
        minimo, maximo = min(cargas), max(cargas)
        passo = self.parameterAsDouble(parameters, self.EQUIDISTANCIA, context) or pot.equidistancia_automatica(minimo, maximo)
        try:
            valores = pot.niveis(minimo, maximo, passo)
        except ValueError as erro:
            raise QgsProcessingException(str(erro))
        linhas = pot.isolinhas(pontos, triangulos, valores)

        campos = self.campos_isolinhas()
        sink, destino = self.parameterAsSink(parameters, self.ISOLINHAS, context, campos, QgsWkbTypes.Type.LineString, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.ISOLINHAS))
        suavizar = self.parameterAsBool(parameters, self.SUAVIZAR, context)
        for nivel, linha in linhas:
            f = QgsFeature(campos)
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in (pot.suavizar(linha) if suavizar else linha)]))
            f.setAttributes([nivel, self.campanha])
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)
        saida = {self.ISOLINHAS: destino, "POCOS": len(pontos)}
        estilos.aplicar_ao_abrir(context, destino, estilos.isolinhas(max(pot.casas_do_passo(passo), 1)),
                                 _("Isolinhas da carga hidráulica") + (f" ({self.campanha})" if self.campanha else ""))
        if suavizar and linhas:
            feedback.pushInfo(_("Isolinhas arredondadas: entre um poço e outro, o traço pode se afastar alguns metros do valor calculado."))

        if not linhas:
            feedback.pushInfo(_("{n} poços, cargas de {a} a {b} m.", n=len(pontos), a=fmt(minimo), b=fmt(maximo)))
        else:
            feedback.pushInfo(_("{n} poços, cargas de {a} a {b} m. Isolinhas: {k} valor(es), a cada {p} m.", n=len(pontos), a=fmt(minimo), b=fmt(maximo), k=len({n for n, _l in linhas}), p=fmt(passo, max(pot.casas_do_passo(passo), 1))))
        if not linhas:
            feedback.pushWarning(_("Nenhuma isolinha: a diferença de carga entre os poços ({d} m) é menor que a equidistância. Use um valor menor.", d=fmt(maximo - minimo)) if maximo > minimo
                                 else _("Todas as cargas são iguais: não há isolinhas nem sentido de fluxo."))
        if len(pontos) < 5:
            feedback.pushWarning(_("Com {n} poços o desenho das isolinhas é só uma indicação. Quanto menos poços, mais a interpretação depende de quem assina.", n=len(pontos)))
        saida.update(self._fluxo(parameters, context, feedback, pontos, nomes, triangulos, crs))
        self.despedida(feedback, _("Para o relatório de poços e campanhas de monitoramento:"))
        return saida

    def _fluxo(self, parameters, context, feedback, pontos, nomes, triangulos, crs):
        geral, saida = None, {}
        try:
            geral = pot.plano_medio(pontos)
        except ValueError as erro:
            feedback.pushWarning(str(erro))
        if geral and geral["azimute"] is not None:
            sentido = f"{_(geral['cardeal'])} ({geral['azimute']:.0f}°)"
            saida = {"GRADIENTE": geral["gradiente"], "AZIMUTE": geral["azimute"], "SENTIDO": sentido, "R2": geral["r2"]}
            feedback.pushInfo(_("Gradiente médio (plano por todos os poços) = {g} m/m ({p} %). Fluxo geral para {sentido}.",
                                g=fmt(geral["gradiente"], 6), p=fmt(geral["gradiente"] * 100, 3), sentido=sentido))
            if len(pontos) > 3:
                pior = max(range(len(pontos)), key=lambda i: abs(geral["residuos"][i]))
                feedback.pushInfo(_("Ajuste do plano: R² = {r2}; erro médio quadrático (RMS) {rms} m; o poço mais longe do plano é {nome} ({d} m).",
                                    r2=fmt(geral["r2"], 3), rms=fmt(geral["rms"], 3), nome=nomes[pior], d=("+" if geral["residuos"][pior] > 0 else "") + fmt(geral["residuos"][pior], 3)))
                if len(pontos) <= 30:
                    feedback.pushInfo(_("Desvio de cada poço em relação ao plano (m): {lista}.", lista="; ".join(f"{n} {'+' if r > 0 else ''}{fmt(r, 3)}" for n, r in zip(nomes, geral["residuos"]))))
                if geral["r2"] < R2_MINIMO:
                    feedback.pushWarning(_("O plano médio explica pouco das cargas (R² = {r2}): o fluxo muda de direção na área. Use as setas de cada triângulo e não um gradiente só. A seta geral não foi desenhada.", r2=fmt(geral["r2"], 2)))
        elif geral:
            saida = {"GRADIENTE": 0.0, "AZIMUTE": None, "SENTIDO": _("sem fluxo (cargas iguais)"), "R2": None}

        campos = self.campos_setas()
        sink, destino = self.parameterAsSink(parameters, self.SETAS, context, campos, QgsWkbTypes.Type.LineString, crs)
        if sink is None:
            return saida
        saida[self.SETAS] = destino

        def gravar(centro, comprimento, atributos):
            """Seta com o meio no centro dado."""
            f = QgsFeature(campos)
            a = math.radians(atributos[2])
            inicio = (centro[0] - math.sin(a) * comprimento / 2, centro[1] - math.cos(a) * comprimento / 2)
            vertices = fluxo.seta_do_fluxo([inicio] * 3, atributos[2], comprimento)
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in vertices]))
            f.setAttributes(atributos)
            sink.addFeature(f, QgsFeatureSink.Flag.FastInsert)

        for s in pot.setas_locais(pontos, triangulos):
            gravar(s["centro"], s["lado"] * 0.35, ["local", s["gradiente"], s["azimute"], f"{_(s['cardeal'])} ({s['azimute']:.0f}°)", ", ".join(nomes[i] for i in s["triangulo"]), 3, None, self.campanha])
        if geral and geral["azimute"] is not None and geral["r2"] >= R2_MINIMO:
            xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]
            tamanho = 0.22 * math.hypot(max(xs) - min(xs), max(ys) - min(ys))
            gravar(geral["centro"], tamanho, ["geral", geral["gradiente"], geral["azimute"], saida["SENTIDO"], _("todos"), len(pontos), geral["r2"], self.campanha])
        estilos.aplicar_ao_abrir(context, destino, estilos.setas)
        return saida
