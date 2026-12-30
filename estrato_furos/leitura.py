# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Abre CSV, Excel e LibreOffice como linhas de texto. As planilhas passam pelo GDAL, que já vem no QGIS."""
import os
import re

from osgeo import gdal

from .nucleo import csv_pocos
from .nucleo.i18n import _

PLANILHAS = {".xlsx": "XLSX", ".xlsm": "XLSX", ".ods": "ODS", ".xls": "XLS"}


def eh_planilha(caminho):
    return os.path.splitext(caminho)[1].lower() in PLANILHAS


def _celula(f, k):
    """Em texto. A planilha guarda número com ponto: "100.5" veio de um número, "100,5" foi digitado como texto."""
    texto = f.GetFieldAsString(k) if f.IsFieldSetAndNotNull(k) else ""
    return csv_pocos.Medida(texto) if re.fullmatch(r"-?\d+(\.\d+)?", texto) else texto


def _abas(caminho):
    """[(nome da aba, linhas)] com todas as células em texto."""
    erro_ao_abrir = csv_pocos.ErroCsv(_("Não consegui abrir a planilha. Feche-a no Excel, confira se não tem senha ou salve como CSV."))
    opcoes = ["HEADERS=DISABLE", "FIELD_TYPES=STRING"]
    driver = PLANILHAS[os.path.splitext(caminho)[1].lower()]
    gdal.PushErrorHandler("CPLQuietErrorHandler")
    try:
        try:
            base = gdal.OpenEx(caminho, gdal.OF_VECTOR, allowed_drivers=[driver], open_options=opcoes if driver != "XLS" else [])
        except RuntimeError:
            base = None
        if base is None:
            raise erro_ao_abrir
        saida = []
        for i in range(base.GetLayerCount()):
            aba = base.GetLayer(i)
            defn = aba.GetLayerDefn()
            n = defn.GetFieldCount()
            nomes = [defn.GetFieldDefn(k).GetName() for k in range(n)]
            # O GDAL às vezes toma a primeira linha como cabeçalho mesmo sem pedir: aí ela volta para o topo.
            linhas = [] if all(re.fullmatch(r"Field\d+", x) for x in nomes) else [nomes]
            linhas += [[_celula(f, k) for k in range(n)] for f in aba]
            saida.append((aba.GetName(), linhas))
        return saida
    finally:
        gdal.PopErrorHandler()


def abrir(caminho, separador=None, aba=None, fuso_padrao=None, cota_zero_vale=False):
    """(resultado pronto, nome da aba usada ou None)."""
    if not eh_planilha(caminho):
        with open(caminho, "rb") as arquivo:
            texto = csv_pocos.decodificar(arquivo.read())
        return csv_pocos.carregar(texto, separador, fuso_padrao, cota_zero_vale), None
    abas = _abas(caminho)
    if aba:
        escolhidas = [a for a in abas if a[0].strip().lower() == aba.strip().lower()]
        if not escolhidas:
            raise csv_pocos.ErroCsv(_("A planilha não tem a aba {aba}. Abas: {abas}.", aba=repr(aba), abas=", ".join(a[0] for a in abas)))
        abas = escolhidas
    erros = []
    for nome, linhas in abas:
        try:
            lido = csv_pocos.ler_linhas(linhas, fuso_padrao, cota_zero_vale)
        except csv_pocos.ErroCsv as erro:
            erros.append((sum(len(ln) for ln in linhas[:30]), nome, erro))
            continue
        return csv_pocos.preparar(lido), nome
    # Nenhuma aba serviu: explica a mais cheia, que é a que a pessoa queria.
    _tamanho, nome, erro = max(erros, key=lambda x: x[0]) if erros else (0, "", _("O arquivo está vazio."))
    raise csv_pocos.ErroCsv(_("Aba {aba}: {erro}", aba=repr(nome), erro=erro) if len(erros) > 1 else str(erro))
