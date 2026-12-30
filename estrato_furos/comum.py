# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""O que os algoritmos dividem: ajuda, links, leitura dos pontos em metros e datas."""
import os
import re
from datetime import date

from qgis.core import (
    NULL,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsUnitTypes,
)

from .nucleo import csv_pocos, utm
from .nucleo.i18n import _, idioma

PASTA = os.path.dirname(os.path.abspath(__file__))
SITE = "https://estratoperfis.com.br"


def link(caminho, meio, parte):
    """Endereço do site com a marca do plugin. Só diz de que parte do plugin veio: nada do arquivo nem da pessoa."""
    return f"{SITE}{caminho}?utm_source=plugin-qgis&utm_medium={meio}&utm_campaign={parte}"


class Algoritmo(QgsProcessingAlgorithm):
    """Base: grupo, ajuda no idioma do QGIS e a linha discreta do fim."""

    NOME = ""
    GUIA = "/guias/como-fazer-mapa-potenciometrico"

    def createInstance(self):  # noqa: N802
        return type(self)()

    def name(self):
        return self.NOME

    def group(self):
        return _("Furos e poços")

    def groupId(self):  # noqa: N802
        return "furos_pocos"

    def shortHelpString(self):  # noqa: N802
        with open(os.path.join(PASTA, "ajuda", idioma(), f"{self.NOME}.html"), encoding="utf-8") as arquivo:
            texto = arquivo.read()
        for caminho in ("/guias/como-fazer-mapa-potenciometrico", "/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo", "/"):
            texto = texto.replace(f'href="{caminho}"', f'href="{link(caminho, "ajuda", self.NOME)}"')
        return texto

    def helpUrl(self):  # noqa: N802
        return link(self.GUIA, "ajuda", self.NOME)

    def despedida(self, feedback, texto):
        endereco = link("/", "resultado", self.NOME)
        if hasattr(feedback, "pushFormattedMessage"):
            feedback.pushFormattedMessage(f'{texto} <a href="{endereco}">estratoperfis.com.br</a>', f"{texto} {endereco}")
        else:
            feedback.pushInfo(f"{texto} {endereco}")


def vazio(valor):
    return valor is None or valor == NULL or str(valor).strip() in ("", "NULL")


def numero_ou_nada(valor):
    """float, ou None para vazio, texto, NaN e o código -9999. Aceita número guardado como texto, com vírgula."""
    if vazio(valor) or isinstance(valor, bool):
        return None
    try:
        v = csv_pocos.numero(valor) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        return None
    return None if v is None or v != v or v in (float("inf"), float("-inf")) or csv_pocos.sem_dado(v) else v


def dia_ou_nada(valor):
    """date a partir de QDate, QDateTime ou texto; None quando está vazio ou não é data."""
    if vazio(valor):
        return None
    if hasattr(valor, "date") and callable(valor.date):
        valor = valor.date()
    if hasattr(valor, "toString") and hasattr(valor, "year"):
        return date(valor.year(), valor.month(), valor.day()) if valor.isValid() else None
    try:
        return csv_pocos.data(str(valor))
    except ValueError:
        return None




def fator_da_carga(campo_carga, crs_da_camada, feedback):
    """1, ou 0,3048 quando o nome do campo diz que a carga está em pés. Com o mapa em pés e o campo sem unidade, só avisa."""
    fator = csv_pocos.fator_da_unidade(csv_pocos._normalizar(campo_carga))
    if fator != 1:
        feedback.pushWarning(_("Pelo nome, o campo {campo} não está em metros (1 unidade = {fator} m). Converti a carga para metros.", campo=campo_carga, fator=f"{fator:g}"))
        return fator
    if crs_da_camada.isValid() and 0.3 < QgsUnitTypes.fromUnitToUnitFactor(crs_da_camada.mapUnits(), QgsUnitTypes.DistanceUnit.DistanceMeters) < 0.31:
        feedback.pushWarning(_("O mapa da camada está em pés. Li a carga do campo {campo} em metros: se ela também está em pés, o gradiente sai 3,28 vezes maior. Converta a carga ou ponha \"ft\" no fim do nome do campo.", campo=campo_carga))
    return 1.0


def cota_zero_medida(feicao):
    """A camada veio do carregamento deste plugin e ele aceitou a cota 0,00 como valor medido (não deixou a nota no campo "aviso")."""
    nomes = feicao.fields().names()
    if not {"aviso", "cota_ref", "excluido"} <= set(nomes):
        return False
    return vazio(feicao["aviso"]) or not re.search(r"(cota|elevation) 0[.,]00", str(feicao["aviso"]))


def repetir_avisos(entraram, feedback):
    """O que o carregamento marcou no campo "aviso" volta a aparecer aqui, só para as linhas (poço e data) que entraram na conta."""
    marcados = []
    for f, nome in entraram:
        if "aviso" in f.fields().names() and not vazio(f["aviso"]):
            marcados.append(f"{nome} ({f['aviso']})")
    if marcados:
        feedback.pushWarning(_("Poços que entraram na conta com aviso do carregamento: {lista}.", lista="; ".join(marcados[:15]) + ("..." if len(marcados) > 15 else "")))


def leitor_de_datas(lidos, campo, feedback):
    """Função que lê o campo da data. Em texto, a camada inteira diz se o mês vem na frente, como no carregamento."""
    textos = [str(f[campo]) for f, *_resto in lidos if campo and isinstance(f[campo], str)]
    res = csv_pocos.Resultado()
    mes_antes, sem_ordem = csv_pocos.ordem_da_data(res, textos)
    for aviso in res.avisos:
        feedback.pushWarning(aviso)

    def ler(valor):
        if not isinstance(valor, str) or vazio(valor):
            return dia_ou_nada(valor)
        if sem_ordem and csv_pocos.dia_e_mes_em_duvida(valor):
            return None
        try:
            return csv_pocos.data(valor, mes_antes)
        except ValueError:
            return None
    return ler


def conferir_datas(datas, feedback):
    """datas: [(nome, valor do campo, date ou None)] dos poços que entraram. Diz quais datas não foram lidas e quais faltam."""
    ruins = [f"{nome} ({valor})" for nome, valor, dia in datas if dia is None and not vazio(valor)]
    if ruins:
        feedback.pushWarning(_("Não consegui ler a data de {n} poço(s): {lista}. Use AAAA-MM-DD ou DD/MM/AAAA. Sem ela não sei se são da mesma campanha.", n=len(ruins), lista=", ".join(ruins[:10])))
    faltam = [nome for nome, valor, _dia in datas if vazio(valor)]
    if faltam and len(faltam) < len(datas):
        feedback.pushWarning(_("Poço(s) sem data ao lado de poços com data: {lista}. Confira se são da mesma campanha.", lista=", ".join(faltam[:15])))


def campo_escolhido(algoritmo, parametros, nome, contexto, campos):
    """O campo pedido; vazio quando ele não existe na camada (os padrões só valem para as camadas do próprio plugin)."""
    achado = algoritmo.parameterAsString(parametros, nome, contexto)
    return achado if achado and achado in campos.names() else ""


def _serve_para_medir(crs):
    """Projetado, em metros, e que não seja o Mercator da web (que estica as distâncias: 13 % em Florianópolis)."""
    if not crs.isValid() or crs.isGeographic() or crs.mapUnits() != QgsUnitTypes.DistanceUnit.DistanceMeters:
        return False
    return "merc" not in [p.split("=")[-1] for p in crs.toProj().split() if p.startswith("+proj")]


def crs_para_medir(crs, extensao, contexto, feedback):
    """O próprio CRS, se ele serve para medir distância; senão, o UTM do centro da camada (SIRGAS 2000 no Brasil, WGS 84 fora)."""
    if _serve_para_medir(crs):
        return crs
    if not crs.isValid():
        raise QgsProcessingException(_("A camada não tem sistema de coordenadas. Defina-o em Propriedades da camada, Fonte, e rode de novo."))
    geografico = QgsCoordinateReferenceSystem("EPSG:4326")
    try:
        centro = QgsCoordinateTransform(crs, geografico, contexto.transformContext()).transform(extensao.center())
    except QgsCsException as erro:
        raise QgsProcessingException(_("Não consegui converter as coordenadas da camada: {erro}", erro=erro))
    fuso, sul = utm.fuso_utm(centro.x()), centro.y() < 0
    try:
        epsg = utm.epsg_sirgas2000_utm(fuso, "S" if sul else "N")
    except ValueError:
        epsg = (32700 if sul else 32600) + fuso
    novo = QgsCoordinateReferenceSystem.fromEpsgId(epsg)
    feedback.pushInfo(_("A camada está em {de}, que não está em metros do terreno. Fiz as contas e a saída em {para}.", de=crs.description() or crs.authid(), para=novo.description()))
    return novo


def ler_pontos(algoritmo, fonte, contexto, feedback, campo_nome=""):
    """[(feição, x, y, nome)] em metros, e o CRS deles."""
    destino = crs_para_medir(fonte.sourceCrs(), fonte.sourceExtent(), contexto, feedback)
    conversor = QgsCoordinateTransform(fonte.sourceCrs(), destino, contexto.transformContext())
    saida = []
    for i, f in enumerate(fonte.getFeatures(), 1):
        nome = str(f[campo_nome]) if campo_nome and not vazio(f[campo_nome]) else _("ponto {i}", i=i)
        geom = f.geometry()
        partes = [p for p in geom.vertices()] if geom is not None and not geom.isEmpty() else []
        if not partes:
            feedback.pushWarning(_("{nome}: sem geometria. Ficou de fora.", nome=nome))
            continue
        if len(partes) > 1:
            feedback.pushWarning(_("{nome}: a feição tem {n} pontos. Usei só o primeiro.", nome=nome, n=len(partes)))
        p = conversor.transform(partes[0].x(), partes[0].y())
        saida.append((f, p.x(), p.y(), nome))
    return saida, destino


def eh_seco(f):
    """O carregamento guarda "seco" (ou "não encontrado") no campo tipo_na."""
    return "tipo_na" in f.fields().names() and not vazio(f["tipo_na"]) and csv_pocos.SECO.fullmatch(csv_pocos._normalizar(f["tipo_na"])) is not None


def gravar_dxf(caminho, dxf):
    try:
        with open(caminho, "wb") as arquivo:
            arquivo.write(dxf.bytes())
    except OSError as erro:
        raise QgsProcessingException(_("Não consegui gravar o DXF: {erro}. Se ele está aberto no CAD, feche e rode de novo.", erro=erro))


def exigir_fonte(algoritmo, parametros, nome, contexto):
    fonte = algoritmo.parameterAsSource(parametros, nome, contexto)
    if fonte is None:
        raise QgsProcessingException(algoritmo.invalidSourceError(parametros, nome))
    return fonte
