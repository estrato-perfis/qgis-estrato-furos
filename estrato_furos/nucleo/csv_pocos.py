# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Leitura e preparo do CSV de furos e poços. Python puro, sem QGIS: testado com pytest.

Colunas aceitas (maiúsculas, acentos e variações comuns são ignorados):
nome, E, N, fuso, hemisfério (S/N), cota_boca, prof_na, data.
Só nome, E, N e fuso são obrigatórias (o fuso pode vir junto com o hemisfério, como 22S).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional

from . import hidraulica, utm

ALIASES = {
    "nome": ("nome", "poco", "furo", "id", "ponto", "identificacao", "sondagem"),
    "e": ("e", "leste", "easting", "x", "coord_e", "utm_e"),
    "n": ("n", "norte", "northing", "y", "coord_n", "utm_n"),
    "fuso": ("fuso", "zona", "zone", "utm_zone"),
    "hemisferio": ("hemisferio", "hemisf", "hem", "hemisferio_sn"),
    "cota_boca": ("cota_boca", "cota", "cota_da_boca", "z", "elevacao", "cota_topo"),
    "prof_na": ("prof_na", "na", "nivel_dagua", "nivel_d_agua", "profundidade_na", "prof_nivel_dagua", "nivel_agua"),
    "data": ("data", "data_medicao", "data_da_medicao", "campanha", "data_leitura"),
}
OBRIGATORIAS = ("nome", "e", "n", "fuso")


@dataclass
class Poco:
    linha: int
    nome: str
    e: float
    n: float
    fuso: int
    hemisferio: str
    cota_boca: Optional[float] = None
    prof_na: Optional[float] = None
    data: Optional[date] = None
    carga: Optional[float] = None
    fuso_original: Optional[str] = None  # ex.: "23S", só quando o poço foi reprojetado

    @property
    def zona(self):
        return f"{self.fuso}{self.hemisferio}"


@dataclass
class Resultado:
    pocos: List[Poco] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)
    fuso: Optional[int] = None  # zona de saída
    hemisferio: Optional[str] = None
    epsg: Optional[int] = None


class ErroCsv(ValueError):
    """CSV que não dá para ler (coluna obrigatória ausente, arquivo vazio...)."""


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def decodificar(dados: bytes) -> str:
    """UTF-8 (com ou sem BOM); se não for, Windows-1252 (o Excel brasileiro)."""
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def detectar_separador(texto: str) -> str:
    primeira = next((ln for ln in texto.splitlines() if ln.strip()), "")
    contagem = {sep: primeira.count(sep) for sep in (";", ",", "\t")}
    melhor = max(contagem, key=lambda s: (contagem[s], s == ";"))
    return melhor if contagem[melhor] > 0 else ","


def numero(texto) -> Optional[float]:
    """Número no jeito brasileiro ou internacional. Vazio vira None; texto inválido levanta ValueError.

    "1.234,56" -> 1234.56; "1,5" -> 1.5; "741816.18" -> 741816.18; "1,234.5" -> 1234.5.
    Um ponto sozinho é decimal (741816.18); uma vírgula sozinha é decimal (97,5).
    """
    if texto is None:
        return None
    t = str(texto).strip().replace(" ", "").replace("−", "-")
    if t == "" or t.lower() in ("na", "n/a", "nan", "-", "null", "nd"):
        return None
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    else:
        t = t.replace(",", ".")
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", t):
        raise ValueError(f"número inválido: {texto!r}")
    return float(t)


def data(texto) -> Optional[date]:
    t = (texto or "").strip()
    if not t:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t.split(" ")[0] if formato == "%Y-%m-%d" else t, formato).date()
        except ValueError:
            continue
    raise ValueError(f"data inválida: {texto!r} (use AAAA-MM-DD ou DD/MM/AAAA)")


def ler_pocos(texto: str, separador: Optional[str] = None) -> Resultado:
    """Lê o texto do CSV. Linhas inválidas são puladas com um aviso; erros de estrutura levantam ErroCsv."""
    import csv
    import io

    texto = texto.lstrip("﻿")
    if not texto.strip():
        raise ErroCsv("O CSV está vazio.")
    sep = separador or detectar_separador(texto)
    leitor = csv.reader(io.StringIO(texto), delimiter=sep, quotechar='"')
    linhas = list(leitor)
    # Pula linhas em branco do começo.
    while linhas and not any(c.strip() for c in linhas[0]):
        linhas.pop(0)
    cabecalho = [_normalizar(c) for c in linhas[0]]
    indice = {}
    for chave, nomes in ALIASES.items():
        for i, c in enumerate(cabecalho):
            if c in nomes:
                indice.setdefault(chave, i)
                break
    faltando = [c for c in OBRIGATORIAS if c not in indice]
    if faltando:
        raise ErroCsv(
            "Faltam colunas obrigatórias no CSV: " + ", ".join(faltando)
            + ". Colunas lidas: " + ", ".join(c.strip() or "(vazia)" for c in linhas[0]) + "."
        )
    res = Resultado()
    hemisferio_assumido = False

    def celula(linha, chave):
        i = indice.get(chave)
        return linha[i].strip() if i is not None and i < len(linha) else ""

    for numero_linha, linha in enumerate(linhas[1:], start=2):
        if not any(c.strip() for c in linha):
            continue
        try:
            nome = celula(linha, "nome")
            if not nome:
                raise ValueError("nome vazio")
            e, n = numero(celula(linha, "e")), numero(celula(linha, "n"))
            if e is None or n is None:
                raise ValueError("E ou N vazio")
            fuso_txt = celula(linha, "fuso").upper().replace("Z", "")
            casado = re.fullmatch(r"(\d{1,2})\s*([NS]?)", fuso_txt)
            if not casado:
                raise ValueError(f"fuso inválido: {celula(linha, 'fuso')!r}")
            fuso = int(casado.group(1))
            if not 1 <= fuso <= 60:
                raise ValueError(f"fuso {fuso} fora de 1 a 60")
            hem = celula(linha, "hemisferio").upper()[:1] or casado.group(2)
            if hem not in ("N", "S"):
                if hem:
                    raise ValueError(f"hemisfério inválido: {celula(linha, 'hemisferio')!r} (use N ou S)")
                hem, hemisferio_assumido = "S", True
            if not 100000 <= e <= 900000:
                raise ValueError(f"E = {e:g} fora do intervalo UTM (100000 a 900000 m)")
            if not 0 <= n <= 10000000:
                raise ValueError(f"N = {n:g} fora do intervalo UTM (0 a 10000000 m)")
            cota = numero(celula(linha, "cota_boca"))
            prof = numero(celula(linha, "prof_na"))
            if prof is not None and prof < 0:
                raise ValueError("profundidade do NA negativa")
            dia = data(celula(linha, "data"))
        except ValueError as erro:
            res.avisos.append(f"Linha {numero_linha}: {erro}. Linha ignorada.")
            continue
        poco = Poco(numero_linha, nome, e, n, fuso, hem, cota, prof, dia)
        if hem == "N" and n > 1000000:
            res.avisos.append(f"Poço {nome}: N = {n:g} é muito alto para o hemisfério norte. Confira se o hemisfério não é S.")
        if hem == "S" and n < 6000000:
            res.avisos.append(f"Poço {nome}: N = {n:g} é baixo para o hemisfério sul no Brasil (a partir de cerca de 6.200.000 m, ao sul do paralelo 33 S). Confira se o hemisfério não é N.")
        res.pocos.append(poco)
    if hemisferio_assumido:
        res.avisos.append("Há linhas sem hemisfério: assumi S (sul), o caso do Brasil quase inteiro. Preencha a coluna hemisfério (S ou N) para evitar dúvida.")
    if not res.pocos:
        raise ErroCsv("Nenhuma linha válida no CSV.\n" + "\n".join(res.avisos))
    return res


def preparar(res: Resultado) -> Resultado:
    """Escolhe a zona de saída (a da maioria), reprojeta o resto, calcula a carga e junta os avisos de qualidade."""
    pocos = res.pocos
    contagem = Counter(p.zona for p in pocos)
    # Maioria; no empate, a zona que aparece primeiro no arquivo.
    primeira = {}
    for p in pocos:
        primeira.setdefault(p.zona, p.linha)
    zona = min(contagem, key=lambda z: (-contagem[z], primeira[z]))
    fuso, hem = int(zona[:-1]), zona[-1]
    if len(contagem) > 1:
        partes = ", ".join(f"{z}: {c} poço(s)" for z, c in sorted(contagem.items(), key=lambda it: (-it[1], primeira[it[0]])))
        res.avisos.append(f"O CSV mistura fusos ({partes}). Reprojetei tudo para o fuso da maioria, {zona}. Pontos longe do meridiano central do fuso perdem um pouco de precisão métrica.")
        for p in pocos:
            if p.zona != zona:
                lat, lon = utm.utm_para_latlon(p.e, p.n, p.fuso, p.hemisferio)
                novo = utm.latlon_para_utm(lat, lon, fuso, hem)
                p.fuso_original = p.zona
                p.e, p.n, p.fuso, p.hemisferio = novo["e"], novo["n"], fuso, hem
    try:
        res.epsg = utm.epsg_sirgas2000_utm(fuso, hem)
    except ValueError as erro:
        raise ErroCsv(f"{erro} O plugin cria a camada em SIRGAS 2000 / UTM, que no QGIS existe para os fusos 18S a 25S e 18N a 22N.") from None
    res.fuso, res.hemisferio = fuso, hem

    for p in pocos:
        if p.cota_boca is not None and p.prof_na is not None:
            p.carga = hidraulica.carga_hidraulica(p.cota_boca, p.prof_na)
        elif p.prof_na is not None and p.cota_boca is None:
            res.avisos.append(f"Poço {p.nome}: tem profundidade do NA mas não tem cota da boca (sem nivelamento). Carga hidráulica não calculada.")
        elif p.cota_boca is not None and p.prof_na is None:
            res.avisos.append(f"Poço {p.nome}: tem cota da boca mas não tem profundidade do NA. Carga hidráulica não calculada.")

    # Repetidos: o mesmo nome na mesma data (ou os dois sem data).
    vistos = {}
    for p in pocos:
        vistos.setdefault((p.nome.strip().lower(), p.data), []).append(p)
    for (nome, dia), grupo in vistos.items():
        if len(grupo) > 1:
            linhas = ", ".join(str(g.linha) for g in grupo)
            res.avisos.append(f"Poço repetido: {grupo[0].nome} aparece {len(grupo)} vezes{' em ' + dia.strftime('%d/%m/%Y') if dia else ' sem data'} (linhas {linhas}).")

    # Campanhas: datas diferentes entre os poços com carga calculada (ou, na falta delas, com NA).
    base = [p for p in pocos if p.prof_na is not None]
    datas = sorted({p.data for p in base if p.data})
    if len(datas) > 1:
        lista = ", ".join(d.strftime("%d/%m/%Y") for d in datas)
        res.avisos.append(f"Campanhas misturadas: as medidas de NA têm {len(datas)} datas diferentes ({lista}). O gradiente e o mapa potenciométrico só fazem sentido com poços medidos na mesma campanha: filtre por data antes de calcular.")
    sem_data = [p for p in base if not p.data]
    if datas and sem_data:
        res.avisos.append(f"{len(sem_data)} poço(s) com NA sem data, ao lado de poços com data: não dá para saber se são da mesma campanha.")
    return res


def carregar(texto: str, separador: Optional[str] = None) -> Resultado:
    """Atalho: lê e prepara."""
    return preparar(ler_pocos(texto, separador))
