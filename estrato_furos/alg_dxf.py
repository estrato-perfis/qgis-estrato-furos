# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
import math

from qgis.core import (
    QgsCoordinateTransform,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterMultipleLayers,
    QgsProcessingParameterNumber,
)

from .campos import rotulos
from .comum import Algoritmo, campo_escolhido, cota_zero_medida, eh_seco, exigir_fonte, gravar_dxf, ler_pontos, numero_ou_nada, vazio
from .nucleo.desenho import altura_de_texto
from .nucleo.dxf import CORES, Dxf, arrumar_rotulos, nome_de_camada
from .nucleo.i18n import _, fmt, idioma

# Campos que saem sozinhos quando a pessoa não escolhe nenhum: (campo, texto antes do valor, unidade, cor).
PADRAO = (("cota_boca", "Cota", "laranja"), ("prof_na", "NA", "azul_claro"), ("carga_hidraulica", "Carga", "azul"), ("prof_total", "Prof.", "verde_escuro"))
CORES_EXTRAS = ("magenta", "verde_escuro", "laranja", "azul_claro", "branco")


def altura_automatica(xs, ys, n):
    return altura_de_texto(math.hypot(max(xs) - min(xs), max(ys) - min(ys)) if n > 1 else 0)


class ExportarDxfAlgorithm(Algoritmo):
    NOME = "exportar_dxf"
    GUIA = "/"
    ENTRADA = "ENTRADA"
    CAMPO_NOME = "CAMPO_NOME"
    CAMPOS = "CAMPOS"
    LINHAS = "LINHAS"
    ALTURA = "ALTURA"
    COTA_Z = "COTA_Z"
    CAMPO_COTA = "CAMPO_COTA"
    SAIDA = "SAIDA"

    def displayName(self):  # noqa: N802
        return _("Exportar furos e isolinhas para DXF (CAD)")

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFeatureSource(self.ENTRADA, _("Camada de furos ou poços (pontos)"), [QgsProcessing.SourceType.TypeVectorPoint]))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_NOME, _("Campo do nome do furo"), parentLayerParameterName=self.ENTRADA, type=QgsProcessingParameterField.DataType.Any, defaultValue="nome", optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPOS, _("Outros textos ao lado do furo (vazio: cota, NA, carga e profundidade)"), parentLayerParameterName=self.ENTRADA,
            type=QgsProcessingParameterField.DataType.Any, allowMultiple=True, optional=True))
        self.addParameter(QgsProcessingParameterMultipleLayers(
            self.LINHAS, _("Camadas de linha para levar junto (isolinhas, setas, seção)"), QgsProcessing.SourceType.TypeVectorLine, optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.ALTURA, _("Altura do texto em metros do terreno (0 = automática; 2 m em escala 1:1000 dá 2 mm)"), type=QgsProcessingParameterNumber.Type.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterBoolean(self.COTA_Z, _("Pôr a cota da boca no Z do ponto"), defaultValue=False))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_COTA, _("Campo da cota, para o Z"), parentLayerParameterName=self.ENTRADA, type=QgsProcessingParameterField.DataType.Numeric, defaultValue="cota_boca", optional=True))
        self.addParameter(QgsProcessingParameterFileDestination(self.SAIDA, _("Arquivo DXF"), fileFilter="DXF (*.dxf)"))

    @staticmethod
    def _escrito(valor):
        """Número com a vírgula do idioma e sem casas inventadas (até 3); data em dia/mês/ano."""
        if hasattr(valor, "toString"):
            return valor.toString("yyyy-MM-dd" if idioma() == "en" else "dd/MM/yyyy")
        if isinstance(valor, float):
            texto = fmt(valor, 3)
            return texto[:-1] if texto.endswith("0") else texto
        return str(valor)

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        fonte = exigir_fonte(self, parameters, self.ENTRADA, context)
        nomes = fonte.fields().names()
        campo_nome = campo_escolhido(self, parameters, self.CAMPO_NOME, context, fonte.fields())
        pedidos = [c for c in (self.parameterAsStrings if hasattr(self, "parameterAsStrings") else self.parameterAsFields)(parameters, self.CAMPOS, context) if c in nomes and c != campo_nome]
        if pedidos:
            conhecidos = {c: (rotulo, cor) for c, rotulo, cor in PADRAO}
            textos = [(c, *conhecidos.get(c, (rotulos().get(c, c), CORES_EXTRAS[i % len(CORES_EXTRAS)]))) for i, c in enumerate(pedidos)]
        else:
            textos = [t for t in PADRAO if t[0] in nomes]
        campo_cota = campo_escolhido(self, parameters, self.CAMPO_COTA, context, fonte.fields()) if self.parameterAsBool(parameters, self.COTA_Z, context) else ""
        lidos, crs = ler_pontos(self, fonte, context, feedback, campo_nome)
        if not lidos:
            raise QgsProcessingException(_("A camada não tem nenhum ponto."))
        altura = self.parameterAsDouble(parameters, self.ALTURA, context) or altura_automatica([p[1] for p in lidos], [p[2] for p in lidos], len(lidos))

        d = Dxf()
        camada_furo, camada_nome = d.camada(_("FUROS"), CORES["vermelho"]), d.camada(_("FUROS_NOME"), CORES["branco"])
        # Cota 0,00 no meio de outras cotas é campo não preenchido, como no carregamento e na seção.
        cota_no_texto = "cota_boca" if any(t[0] == "cota_boca" for t in textos) else ""
        zeros = {c for c in (campo_cota, cota_no_texto) if c and any(numero_ou_nada(p[0][c]) for p in lidos)}
        medidos = {id(p[0]) for p in lidos if zeros and cota_zero_medida(p[0])}
        sem_cota, rotulados = [], []
        for f, x, y, nome in lidos:
            linhas = []
            for campo, rotulo, cor in textos:
                if campo == "prof_na" and vazio(f[campo]) and eh_seco(f):
                    linhas.append((campo, cor, f"{_(rotulo)}: {_('seco')}"))
                elif not vazio(f[campo]) and not (campo in zeros and id(f) not in medidos and numero_ou_nada(f[campo]) == 0):
                    linhas.append((campo, cor, f"{_(rotulo)}: {self._escrito(f[campo])}"))
            rotulados.append(linhas)
        lugares = arrumar_rotulos([(x, y, max([len(nome)] + [0.8 * len(t) for _c, _cor, t in linhas]), 1 + len(linhas)) for (_f, x, y, nome), linhas in zip(lidos, rotulados)], altura)
        # Onde já há texto de furo, para o nome da seção não cair em cima.
        ocupado = [(tx, ty - len(ls) * altura * 1.35, tx + altura * 0.9 * max([len(r[3])] + [0.8 * len(t) for _c, _cor, t in ls]), ty + altura) for r, ls, (tx, ty, _l) in zip(lidos, rotulados, lugares)]
        for (f, x, y, nome), linhas, (tx, ty, longe) in zip(lidos, rotulados, lugares):
            z = numero_ou_nada(f[campo_cota]) if campo_cota else 0.0
            falta = z is None or (z == 0 and campo_cota in zeros and id(f) not in medidos)
            if falta or (cota_no_texto and not campo_cota and (vazio(f[cota_no_texto]) or (cota_no_texto in zeros and id(f) not in medidos and numero_ou_nada(f[cota_no_texto]) == 0))):
                sem_cota.append(nome)
            destino = d.camada(_("FUROS_SEM_COTA"), CORES["magenta"]) if falta else camada_furo
            d.ponto(destino, x, y, 0.0 if falta else z)
            d.circulo(destino, x, y, altura * 0.5, 0.0 if falta else z)
            d.texto(camada_nome, tx, ty, altura, nome)
            if longe:
                d.polilinha(camada_nome, [(x, y), (tx if tx > x else tx + altura * 0.7 * len(nome), ty + altura * (0.5 if ty < y else -0.2))])
            for i, (campo, cor, texto) in enumerate(linhas, 1):
                d.texto(d.camada(nome_de_camada(_("FUROS") + "_" + (campo if idioma() == "pt" else rotulos().get(campo, campo))), CORES[cor]), tx, ty - i * altura * 1.35, altura * 0.8, texto)
        if sem_cota and campo_cota:
            feedback.pushWarning(_("Sem cota, ou com cota 0,00: {nomes}. Ficaram com Z = 0 na camada FUROS_SEM_COTA: desligue-a antes de gerar superfície no CAD.", nomes=", ".join(sem_cota[:20])))
        elif sem_cota and len(sem_cota) < len(lidos):
            feedback.pushWarning(_("Sem cota, ou com cota 0,00: {nomes}. O texto da cota não foi escrito.", nomes=", ".join(sem_cota[:20])))

        n_linhas = 0
        for i, camada in enumerate(self.parameterAsLayerList(parameters, self.LINHAS, context) or []):
            n_linhas += self._levar_linhas(d, camada, crs, context, altura, ocupado, CORES["azul"] if i == 0 else CORES[CORES_EXTRAS[(i - 1) % len(CORES_EXTRAS)]])

        caminho = self.parameterAsFileOutput(parameters, self.SAIDA, context)
        gravar_dxf(caminho, d)
        feedback.pushInfo(_("DXF com {n} furo(s) e {k} linha(s), em {crs}. Unidade: metro. Altura do texto: {h} m. Camadas: {camadas}.",
                            n=len(lidos), k=n_linhas, crs=crs.description(), h=fmt(altura), camadas=", ".join(d.camadas)))
        self.despedida(feedback, _("Para o DXF do perfil de cada furo:"))
        return {self.SAIDA: caminho}

    @staticmethod
    def _levar_linhas(d, camada, crs, context, altura, ocupado, cor):
        """Uma camada do DXF por camada do QGIS. Com o campo "nivel" (as isolinhas do plugin), leva a cota no Z e escreve o valor."""
        base = nome_de_camada(camada.name())
        final, k = base, 2
        while final in d.camadas:  # duas camadas do QGIS com o mesmo nome continuam separadas
            final, k = f"{base[:28]}_{k}", k + 1
        destino = d.camada(final, cor)
        nomes = camada.fields().names()
        campo_do_nome = next((n for p in ("nome", "name", "nombre", "secao", "seção", "section", "seccion", "seção_", "sec", "perfil", "profile") for n in nomes if n.lower() == p), "")
        nivel_existe = "nivel" in camada.fields().names()
        if not campo_do_nome and not nivel_existe:  # sem um campo conhecido, o primeiro de texto; na falta, o id
            campo_do_nome = next((c.name() for c in camada.fields() if not c.isNumeric() and "date" not in c.typeName().lower()), next((n for n in nomes if n.lower() == "id"), ""))
        textos = d.camada(f"{destino[:25]}_{_('TEXTO')}", cor) if nivel_existe else None
        conversor = QgsCoordinateTransform(camada.crs(), crs, context.transformContext())
        n = 0
        for f in camada.getFeatures():
            nivel = numero_ou_nada(f["nivel"]) if nivel_existe else None
            for parte in f.geometry().constParts() if f.hasGeometry() else []:
                vertices = []
                for v in parte.vertices():
                    p = conversor.transform(v.x(), v.y())
                    vertices.append((p.x(), p.y()))
                if len(vertices) < 2:
                    continue
                n += 1
                d.polilinha(destino, vertices, nivel or 0.0)
                if campo_do_nome and not vazio(f[campo_do_nome]):
                    # Numa das pontas, dos quatro lados dela, onde não cubra o texto de um furo nem o nome de outra seção.
                    escrito = str(f[campo_do_nome])
                    largura = altura * 0.9 * len(escrito)
                    caixas = [(x + dx, y + dy, x + dx + largura, y + dy + altura) for x, y in (vertices[0], vertices[-1])
                              for dx in (altura * 0.5, -largura - altura * 0.5) for dy in (altura * 0.5, -altura * 1.5, altura * 3, -altura * 4)]
                    caixa = next((k for k in caixas if not any(k[0] < o[2] and o[0] < k[2] and k[1] < o[3] and o[1] < k[3] for o in ocupado)), caixas[0])
                    ocupado.append(caixa)
                    d.texto(d.camada(f"{destino[:26]}_{_('NOME')}", cor), caixa[0], caixa[1], altura, escrito)
                if nivel is not None:
                    i = max(range(len(vertices) - 1), key=lambda k: math.dist(vertices[k], vertices[k + 1]))
                    (x1, y1), (x2, y2) = vertices[i], vertices[i + 1]
                    angulo = math.degrees(math.atan2(y2 - y1, x2 - x1))
                    angulo = angulo - 180 if angulo > 90 else angulo + 180 if angulo <= -90 else angulo
                    d.texto(textos, (x1 + x2) / 2, (y1 + y2) / 2, altura * 0.8, ExportarDxfAlgorithm._escrito(nivel), angulo, meio=True)
        return n
