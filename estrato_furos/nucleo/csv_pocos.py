# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Leitura e preparo da tabela de furos e poços. Python puro, sem QGIS: testado com pytest.

Só o nome e a posição são obrigatórios. A posição é E, N e fuso (UTM SIRGAS 2000) ou latitude e longitude.
Maiúsculas, acentos, unidades no fim do nome ("Cota (m)") e variações comuns dos nomes de coluna são ignorados.

Regra da casa: o que é duvidoso vira aviso, e carga hidráulica duvidosa não é calculada.
"""

from __future__ import annotations

import csv
import io
import math
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from . import hidraulica, utm
from .i18n import _, dia_escrito, fmt, idioma

# Nomes aceitos, já normalizados (sem acento, minúsculas, "_" no lugar do resto) e sem a unidade "_m" do fim.
# A ordem dentro de cada lista é a preferência quando o arquivo tem mais de uma.
ALIASES = {
    "nome": ("nome", "poco", "furo", "id", "ponto", "identificacao", "sondagem", "codigo", "cod", "nome_do_poco", "nome_do_furo",
             "codigo_do_poco", "codigo_do_furo", "name", "well", "borehole", "hole", "hole_id", "well_id", "bh_id", "point_id",
             "nombre", "pozo", "sondeo", "pm", "pz", "piezometro", "piezometer", "punto", "location", "location_id", "site_id", "perforacion", "station", "estacao"),
    "e": ("leste", "easting", "coord_e", "utm_e", "e_utm", "este", "coordenada_e", "coord_x", "coordenada_x", "utm_x",
          "x_utm", "coord_leste", "utm_leste", "coordenada_leste", "e", "x", "east"),
    "n": ("norte", "northing", "coord_n", "utm_n", "n_utm", "coordenada_n", "coord_y", "coordenada_y", "utm_y",
          "y_utm", "coord_norte", "utm_norte", "coordenada_norte", "n", "y", "north"),
    "fuso": ("fuso", "zona", "zone", "utm_zone", "fuso_utm", "zona_utm", "huso", "huso_utm"),
    "hemisferio": ("hemisferio", "hemisf", "hem", "hemisferio_sn", "hemisphere"),
    "epsg": ("epsg", "srid", "crs"),
    "latitude": ("latitude", "lat", "latitud"),
    "longitude": ("longitude", "lon", "long", "lng", "longitud"),
    "cota_ref": ("cota_ref", "cota_da_referencia", "cota_referencia", "cota_topo_tubo", "cota_do_topo_do_tubo", "cota_topo_do_tubo",
                 "cota_do_tubo", "cota_tubo", "cota_del_tope_del_tubo", "cota_tope_del_tubo", "toc", "top_of_casing", "toc_elevation"),
    "cota_boca": ("cota_boca", "cota", "cota_da_boca", "z", "elevacao", "cota_topo", "cota_terreno", "cota_do_terreno",
                  "cota_boca_do_furo", "cota_boca_do_poco", "altitude", "elevation", "ground_level", "elev", "gl", "rl", "ground_elevation", "elevacion"),
    "prof_na": ("prof_na", "na", "n_a", "nivel_dagua", "nivel_d_agua", "profundidade_na", "prof_nivel_dagua", "nivel_agua", "prof_n_a",
                "nivel_da_agua", "nivel_de_agua", "profundidade_do_na", "profundidade_da_agua", "profundidade_do_nivel_dagua",
                "prof_agua", "nivel_estatico", "pw", "depth_to_water", "dtw", "water_depth", "profundidad_del_agua", "nivel_del_agua",
                "prof_do_na", "prof_do_n_a", "prof_da_agua", "na_medido", "na_estatico", "nivel_medido", "ne", "n_e", "prof_ne", "prof_do_ne",
                "profundidade_do_ne", "water_level", "groundwater_level", "gwl", "gw_level", "static_water_level", "swl", "depth_to_groundwater", "profundidad_na", "water_table_depth", "groundwater_depth",
                "nf", "n_f", "prof_nf", "prof_do_nf", "profundidade_do_nf", "nivel_piezometrico"),
    "carga_corrigida": ("carga_corrigida", "carga_hidraulica_corrigida", "cota_do_na_corrigida", "cota_na_corrigida", "corrected_head", "carga_corregida"),
    "carga": ("carga", "carga_hidraulica", "cota_na", "cota_do_na", "cota_n_a", "cota_do_n_a", "cota_do_nivel_dagua", "head",
              "hydraulic_head", "water_elevation", "cota_del_agua"),
    "prof_total": ("prof_total", "profundidade_total", "profundidade_final", "prof_final", "profundidade", "prof", "total_depth",
                   "depth", "profundidad", "profundidad_total", "profundidade_do_poco", "profundidade_do_furo", "profundidade_da_sondagem",
                   "prof_do_poco", "prof_do_furo", "prof_poco", "prof_furo", "profundidade_poco", "profundidade_furo", "prof_total_do_poco",
                   "prof_total_do_furo", "profundidade_total_do_poco", "profundidade_total_do_furo", "profundidade_perfurada", "well_depth",
                   "hole_depth", "borehole_depth", "depth_of_well", "profundidad_del_pozo", "profundidad_del_sondeo", "prof_pozo", "metros_perfurados", "comprimento"),
    "data": ("data_medicao", "data_da_medicao", "data_leitura", "data_da_leitura", "data_do_na", "data_na", "measurement_date", "date_measured",
             "fecha_de_medicion", "fecha_medicion", "data", "data_e_hora", "data_hora", "date", "fecha", "campanha"),
    "tipo_na": ("tipo_de_n_a", "tipo_de_na", "tipo_na"),
    "excluido": ("excluido", "excluido_da_interpolacao"),
    "motivo_exclusao": ("motivo_da_exclusao", "motivo_exclusao"),
}
# Colunas que o plugin não usa na conta, mas que mudam o resultado: quando têm valor, viram aviso.
CORRIGIDO = re.compile(r"corrigid|corregid|corrected")
CONCENTRACAO = re.compile(r"(^|_)[mun]?g_(l|kg|m3|ml)(_|$)|(^|_)pp[mb](_|$)|fluor|dissolvid|dissolved|disuelt")  # análise química, não espessura
FASE_LIVRE = re.compile(r"(^|_)(flna|fl|d?napl|flnapl)(_|$)|^n_?o_m$|fase_livre|fase_imiscivel|lnapl|(^|_)oleo(_|$)|free_product|free_phase|product_thickness|espessura_do_produto|produto_livre|producto_libre|fase_libre")
DATUM = ("datum", "sistema_de_referencia", "sistema_geodesico", "sistema_de_coordenadas", "referencial", "referencia_geodesica", "src", "sgr")
OUTRO_DATUM = re.compile(r"sad_?_?(19)?69|corrego|aratu|astro|chua|psad|(^|_)nad")
# Nomes que servem tanto para a profundidade da água quanto para a cota dela.
NA_AMBIGUO = re.compile(r"^(?!.*prof)(?!.*depth)(?!dtw)")
OBRIGATORIAS = ("nome", "e", "n", "fuso")
# Meridianos centrais do SIRGAS 2000 / UTM (18 a 25): há planilha que traz "MC 51" no lugar do fuso 22.
MERIDIANOS = {75: 18, 69: 19, 63: 20, 57: 21, 51: 22, 45: 23, 39: 24, 33: 25}
MAX_AVISOS_POR_TIPO = 8
# Diferença aceita entre E/N e latitude/longitude na mesma linha (6 casas dão cerca de 0,1 m).
TOLERANCIA_LATLON_M = 5.0
MAIOR_COTA_BR = 3000.0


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
    cota_ref: Optional[float] = None  # topo do tubo ou outra referência da leitura do NA
    prof_total: Optional[float] = None
    data_furo: Optional[date] = None
    tipo_na: Optional[str] = None
    excluido: bool = False
    carga_lida: Optional[float] = None
    fase_livre: bool = False
    na_corrigido: bool = False  # o NA já desconta a fase livre
    seco: bool = False
    cota_duvidosa: bool = False  # "1,105" pode ser 1,105 ou 1105
    extras: Tuple = ()
    notas: List[str] = field(default_factory=list)

    @property
    def zona(self):
        return f"{self.fuso}{self.hemisferio}"


@dataclass
class Resultado:
    pocos: List[Poco] = field(default_factory=list)
    fuso: Optional[int] = None  # zona de saída
    hemisferio: Optional[str] = None
    epsg: Optional[int] = None
    formato: str = "livre"  # "livre" ou "estrato_pontos"
    usa_referencia: bool = False  # algum poço tem a cota do topo do tubo
    extras: List[Tuple[str, bool]] = field(default_factory=list)  # (nome da coluna, é número)
    cota_zero_vale: bool = False
    referencia_na: str = ""  # de onde o nome da coluna diz que o NA foi medido: "terreno", "tubo" ou ""
    cota_do_terreno: bool = False  # o nome da coluna da cota diz que ela é a do terreno
    unidade_em_duvida: bool = False  # uma coluna em pés e a outra sem unidade
    na_corrigido: bool = False  # a coluna do NA já desconta o produto
    na_em_duvida: bool = False  # duas colunas de NA com o mesmo nome
    colunas: List[Tuple[str, str]] = field(default_factory=list)  # (o que é, nome no arquivo)
    ignoradas: List[str] = field(default_factory=list)  # foram junto na camada, fora da conta
    _avisos: Dict[str, List[str]] = field(default_factory=dict)

    def avisar(self, tipo, texto):
        self._avisos.setdefault(tipo, []).append(texto)

    @property
    def avisos(self):
        """Avisos em ordem de tipo. Num arquivo grande, cada tipo mostra os primeiros e conta o resto."""
        saida = []
        # O que falta em cada poço vem por último, para não esconder o que pode estar errado.
        for tipo, lista in sorted(self._avisos.items(), key=lambda it: it[0] in ("sem_na", "hemisferio")):
            if tipo == "calado":
                continue
            saida += lista[:MAX_AVISOS_POR_TIPO]
            if len(lista) > MAX_AVISOS_POR_TIPO:
                saida.append(_("... e mais {n} aviso(s) do mesmo tipo.", n=len(lista) - MAX_AVISOS_POR_TIPO))
        return saida


class Medida(str):
    """Célula que já era número na planilha: o ponto dela é sempre decimal."""


class ErroCsv(ValueError):
    """Tabela que não dá para ler (coluna obrigatória ausente, arquivo vazio...)."""


def sem_dado(valor, positivo=False):
    """-999, -9999, -9999,99...: o código que muitos programas gravam no lugar do vazio. positivo: 999 e 9999 também."""
    return valor is not None and int(abs(valor)) in (999, 9999, 99999, 999999) and (valor < 0 or positivo)


def _normalizar(texto):
    texto = re.sub(r"\(\s*(?:in\.?|inch|\"|''|″|”)\s*\)", " inches ", str(texto), flags=re.I)  # "Depth (in)", "Elevation (')"
    texto = re.sub(r"\(\s*['′’´]\s*\)", " ft ", texto)
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"(?<=[a-z])(?=[A-Z][a-z]|ID\b|NA\b)", "_", texto)  # DepthToWater, HoleID, ProfNA
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


# A unidade pode vir no meio: "TOC elevation (ft amsl)", "Cota (pies s.n.m.)".
UNIDADES = ((0.3048, re.compile(r"(?:^|_)(?:us_?|survey_)*(?:ft|feet|foot|pes|pies)(?:_?us)?(?=_|$)")),
            (0.0254, re.compile(r"_(?:inches|inch|polegadas?|pulgadas?|pulg|pol)(?=_|$)")), (0.01, re.compile(r"_(?:cm|centimetros|centimeters|centimetres)(?=_|$)")), (0.001, re.compile(r"_(?:mm|milimetros|millimeters|millimetres)(?=_|$)")))
# Trechos que dizem de onde se mede, sem mudar o que a coluna é.
DATUM_VERTICAL = re.compile(r"_(?:m?_?s_n_m|m?snm|m?_?a_n_m|m?anm|m?a?msl|m?asl|navd_?\d*|ngvd_?\d*|above_(?:mean_)?sea_level|sobre_(?:el_)?nivel_del_mar|acima_do_nivel_do_mar)(?=_|$)")
DO_TERRENO = re.compile(r"(?:^|_)(?:m?bg[sl]|m?bnt|ground(?!_?water)|land|terreno|superficie|solo|suelo)(?=_|$)")
DO_TUBO = re.compile(r"(?:^|_)(?:m?btoc|btc|toc|casing|tubo|tuberia|revestimento|brocal|m?_?b_?b_?p)(?=_|$)")
REFERENCIA = re.compile(r"_(?:m?bg[sl]|m?btoc|btc|m?bnt|m?_?b_b_p|m?bbp|(?:below|from|abaixo|a_partir|desde|em_relacao|rel|relativo|bajo|debajo)_(?:.*_)?(?:ground|land|surface|level|toc|casing|terreno|superficie|solo|suelo|tubo|tuberia|brocal))(?=_|$)")
SECO = re.compile(r"(poco_|furo_|pozo_)?(seco|dry|sem_agua|sem_na|sin_agua|nao_encontrado|nao_atingido|nao_detectado|no_encontrado|not_encountered|not_found|ausente)")


def fator_da_unidade(nome):
    """Quanto vale em metros a unidade escrita no nome já normalizado da coluna (1 quando não há)."""
    return next((fator for fator, padrao in UNIDADES if padrao.search(nome)), 1.0)


def _sem_unidade(nome):
    for _fator, padrao in UNIDADES:
        nome = padrao.sub("", nome)
    nome = REFERENCIA.sub("", DATUM_VERTICAL.sub("", nome))
    nome = re.sub(r"_(sirgas(_?2000)?|wgs_?(19)?84|sad_?(19)?69)(?=_|$)", "", nome)  # "E (SIRGAS 2000)"; o SAD 69 vira aviso adiante
    return re.sub(r"(_(m|mts|metros?|metres?|meters?|em|en))+$", "", nome).strip("_")


OUTRA_UNIDADE = re.compile(r"graus|degrees|grados|deg|utm|unidades?|units?|dd_mm_a+|dd_mm_y+|mm_dd_y+|yyyy_mm_dd|aaaa_mm_dd")
METROS = re.compile(r"_(m|mts|metros?|metres?|meters?|m?snm|m_[sa]_n_m|m?anm|m?a?msl|m?asl|mbg[sl]|mbtoc|mbnt|mbbp)(?=_|$)")


def _eh_unidade(celula):
    """A célula só tem uma unidade: "m", "ft amsl", "(pies s.n.m.)", "dd/mm/aaaa"."""
    nome = _normalizar("x (" + celula.strip(" ()[]") + ")")
    return nome != "x" and (bool(OUTRA_UNIDADE.fullmatch(nome[2:])) or _sem_unidade(nome) == "x")



# Quando o nome da coluna não está na lista, o jeito dele ainda diz o que é. A ordem importa: a cota da água vem antes da cota do terreno.
_NIVEL = r"(na|n_a|ne|n_e|nf|n_f|nivel_dagua|nivel_d_agua|nivel_da_agua|nivel_agua|nivel_de_agua|nivel_del_agua|nivel_freatico|nivel_estatico|(static_|ground)?water_level|gw_level|gwl|piezometric_level|nivel_piezometrico)"
_AGUA = r"(na|n_a|ne|nf|nivel_estatico|nivel_freatico|gw|agua|dagua|water|groundwater|freatic\w*|piezometric\w*)"
JEITOS = (
    ("carga_corrigida", re.compile(rf"(carga|head|(cota|elev\w*)_(.*_)?{_AGUA})_(.*_)?(corrigida|corregida|corrected)|corrected_(.*_)?(head|elevation)")),
    ("carga", re.compile(rf"(cota|elev\w*|altitud\w*|altura)_(.*_)?{_AGUA}(_.*)?|(ground)?water(_table|_level)?_elev\w*|potentiometric_\w+|piezometric_(head|elev\w*|surface)")),
    ("cota_ref", re.compile(r"(cota|elev\w*|altitud\w*)_(.*_)?(tubo|tuberia|casing|toc|revestimento|pvc|brocal)|(measuring_point|mp|reference|ref|top_of_pvc|pvc)_elev\w*|(toc|casing|top_of_casing)_.*elev\w*")),
    ("prof_na", re.compile(rf"(corrected_|leitura_(do_|de_|da_)?)?{_NIVEL}(_.*)?"
                           rf"|(measured_|corrected_)?(prof|profundidade|profundidad|depth)_(.*_)?{_AGUA}(_.*)?|((ground)?water|gw)_(table_|level_)?depth(_.*)?")),
    ("prof_total", re.compile(r"(prof|profundidade|profundidad|depth|comprimento)_(.*_)?(furo|poco|sondagem|perfurad\w+|perforad\w+|construid\w|executad\w|sondad\w|atingida|alcancada|alcanzada|final|total|limite|maxima|hole|well|borehole|drilled|pozo|sondeo)"
                              r"|(well|hole|borehole|final|drilled)_depth|metragem(_.*)?")),
    ("cota_boca", re.compile(r"(cota|elevacao|elevation|elevacion|altitude|altitud)(_(?!.*(fundo|base|bottom|fondo|topo_rochoso|rocha|filtro|screen)).*)?"
                             r"|(well|borehole|hole|site|surface|ground|collar|terrain|land|gl)_.*(elev\w*|level|cota)")),
    ("nome", re.compile(r"(n|no|num|numero|nome|nombre|id|cod\w*|identifica\w*)_(d[aoe]_|del_)?(furo|poco|sondagem|ponto|pozo|sondeo|well|borehole)|(furo|sondagem|poco|ponto|pozo|sondeo|well|borehole)_(n|no|num|numero|id|nome|name|number|code)"
                        r"|(furo|sondagem|sondagen|poco|ponto|pozo|sondeo|punto|well|borehole)s?(_(de_)?(monitoramento|monitoreo|amostragem|muestreo|observacao|observacion|sondagem|medicao|pm|pz|sp|spt|rotativa|mista))*|(monitoring|observation|sampling)_(well|point|location)(_(id|name|no))?")),
    ("e", re.compile(r"(coord\w*|utm)_(utm_)?(e|x|este|leste|east\w*)(_.*)?|(leste|este|easting|e|x)_(utm|x|e)(_.*)?")),
    ("n", re.compile(r"(coord\w*|utm)_(utm_)?(n|y|norte|north\w*)(_.*)?|(norte|northing|n|y)_(utm|y|n)(_.*)?")),
    ("latitude", re.compile(r"lat(itude|itud)?(_.*)?")),
    ("longitude", re.compile(r"lon(g|gitude|gitud)?(_.*)?")),
)


# Só adivinho quando todas as palavras do nome são conhecidas. "Cota final", "cota de projeto", "cota do impenetrável" e
# "depth of water sample" têm uma palavra a mais que muda o sentido: ficam fora, e o registro mostra.
_LIGACAO = r"d|al|da|do|de|del|dos|das|la|el|los|of|the|to|in|at|em|en|no|a|o|e|m"
_DA_AGUA = r"corrigid\w|corregid\w|corrected|depth|na|gw|gwl|n|ne|nf|nivel|agua|dagua|water|groundwater|freatic\w*|piezometric\w*|lencol|table|level|estatico|static|estabilizad\w|medid\w|measured|lido|leitura|campo"
_DO_FURO = r"furo|poco|sondagem|ponto|pozo|sondeo|well|borehole|hole"
PALAVRAS = {chave: re.compile(rf"(?:(?:{_LIGACAO}|{lista})(?:_|$))+") for chave, lista in {
    "carga": rf"{_DA_AGUA}|{_DO_FURO}|cota|elev\w*|altitud\w*|altura|potentiometric|surface|final|inicial|subterranea",
    "cota_ref": rf"{_DO_FURO}|cota|elev\w*|altitud\w*|topo|tope|top|boca|tubo|casing|toc|tuberia|brocal|measuring|point|mp|ref|reference|of|revestimento|referencia|pvc|interno|inner",
    "prof_na": rf"{_DA_AGUA}|{_DO_FURO}|prof|profundidade|profundidad|depth|final|inicial|apos|after|despues|first|initial|hours?|hrs?|\d+_?(?:h|min|d|sem|week|mes|month)\w*|semanas?|weeks?|mes|meses|months?|h|horas|min|minutos?|minutes?|dias?|days?|subterranea|topo|tope|boca|tubo|toc|casing|terreno|pvc|relacao|ao",
    "prof_total": rf"{_DO_FURO}|prof|profundidade|profundidad|depth|comprimento|metragem|perfurad\w+|perforad\w+|executad\w|construid\w|sondad\w|atingida|alcancada|alcanzada|final|total|limite|maxima|drilled|fundo",
    "cota_boca": rf"{_DO_FURO}|cota|elevacao|elevation|elev|elevacion|altitude|altitud|boca|topo|top|terreno|superficie|solo|suelo|natural|tn|nt|surface|ground|collar|terrain|land|level|gl|local|inicial|brocal|ortometrica|orthometric|topografica|altimetrica|relativa|absoluta|ibge|inicio",
}.items()}
# Vale para todas: a coluna fala de outra coisa (data da medição, amostra, precisão...).
OUTRA_COISA = re.compile(r"(^|_)(data|date|fecha|hora|time|sample|amostra\w*|muestra\w*|accuracy|precis\w*|erro|error|metodo|method|fonte|source|origem)(_|$)")


# "Data da coleta", "Data e hora da medição": a da medição. "Data de instalação" e "data do laudo" ficam fora.
E_DATA = re.compile(r"(^|_)(data|date|fecha)(_|$)")
DATA_DA_MEDICAO = re.compile(rf"(?:(?:{_LIGACAO}|{_DA_AGUA}|data|date|fecha|hora|time|and|y|medicao|medicion|measurement|leitura|lectura|reading|coleta|recoleccion|amostragem|muestreo|sampling|sampled|sample|gauging|gauged|"
                             r"campanha|campana|monitoramento|monitoreo|monitoring|event|round|visita|visit)(?:_|$))+")


def _jeito(curto):
    """A chave que o nome da coluna sugere, ou None."""
    if E_DATA.search(curto) and DATA_DA_MEDICAO.fullmatch(curto):
        return "data"
    outra = OUTRA_COISA.search(curto)
    return next((chave for chave, padrao in JEITOS if padrao.fullmatch(curto) and (chave == "nome" or not outra) and (chave not in PALAVRAS or PALAVRAS[chave].fullmatch(curto))), None)


def _nivel_que_e_cota(indice, cabecalho):
    """"Nível d'água (m s.n.m.)" é a cota da água, isto é, a carga; não é profundidade."""
    i = indice.get("prof_na")
    if i is None or not DATUM_VERTICAL.search(cabecalho[i]) or re.search(r"(^|_)(prof|depth)", cabecalho[i]):
        return
    del indice["prof_na"]
    indice.setdefault("carga", i)
    outra = next((j for j, c in enumerate(cabecalho) if j not in indice.values() and j != i and not DATUM_VERTICAL.search(c) and _jeito(_sem_unidade(c)) == "prof_na"), None)
    if outra is not None:
        indice["prof_na"] = outra


def _jeito_ou_nome(titulo, chave):
    curto = _sem_unidade(_normalizar(titulo))
    return curto in ALIASES[chave] or _jeito(curto) == chave


def _ordem_de_data(curto):
    """A data da medição vem antes da coleta ou da campanha, e "data" sozinha fica por último."""
    if re.search(r"medic|measur|gaug|leitura|lectura|reading|(^|_)(na|nivel|level)(_|$)", curto):
        return 0
    return 2 if re.fullmatch(r"(data|date|fecha|hora|time|e|and|y|_)+", curto) else 1


def _preferencia(curto):
    """Entre várias leituras de NA, a final ou estabilizada vem antes da de 24 h, a de mais horas antes da de menos, e a inicial fica por último."""
    if CORRIGIDO.search(curto):
        return -1
    tempo = re.search(r"(\d+)_?(min|h|d|sem|week|mes|month)", curto)
    if tempo:
        horas = int(tempo.group(1)) * {"min": 1 / 60, "h": 1, "d": 24, "sem": 168, "week": 168, "mes": 720, "month": 720}[tempo.group(2)]
        return 4 - min(horas, 9000) / 10000  # 7 dias, depois 48 h, depois 24 h
    return next((i for i, trecho in enumerate(("final", "estab", "estat")) if trecho in curto), 5 if re.search("inici|first|initial", curto) else 4)


def decodificar(dados: bytes) -> str:
    """UTF-8 ou UTF-16 (com ou sem BOM no UTF-8); se não for, Windows-1252 (o Excel brasileiro)."""
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return dados.decode("utf-16", errors="replace")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def detectar_separador(texto: str) -> str:
    """O separador que mais se repete nas primeiras linhas (o cabeçalho pode não ser a primeira)."""
    linhas = [ln for ln in texto.splitlines()[:40] if ln.strip()][:20]
    contagem = {sep: max((ln.count(sep) for ln in linhas), default=0) for sep in (";", "\t", ",")}
    if contagem[";"]:
        return ";"
    if contagem["\t"]:
        return "\t"
    return ","


def numero(texto) -> Optional[float]:
    """Número no jeito brasileiro ou internacional. Vazio vira None; texto inválido levanta ValueError.

    "1.234,56" -> 1234.56; "1,5" -> 1.5; "741816.18" -> 741816.18; "1,234.5" -> 1234.5; "6.944.710" -> 6944710.
    Um ponto sozinho é decimal (741816.18); uma vírgula sozinha é decimal (97,5). A unidade "m" no fim é aceita.
    """
    if texto is None:
        return None
    t = re.sub(r"\s", "", str(texto)).replace("−", "-").lstrip("'")
    if t == "" or t.lower() in ("na", "n/a", "nan", "-", "--", "—", "–", "null", "nd", "n/d", "n.d."):
        return None
    if t[-1:] in "mM":
        t = t[:-1]
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif re.fullmatch(r"[+-]?\d{1,3}(\.\d{3}){2,}", t) or re.fullmatch(r"[+-]?\d{1,3}(,\d{3}){2,}", t):
        t = t.replace(".", "").replace(",", "")
    else:
        t = t.replace(",", ".")
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d{1,2})?", t.lower()):
        raise ValueError(_("número inválido: {valor}", valor=repr(texto)))
    return float(t)


def data(texto, mes_antes=False) -> Optional[date]:
    """Só o dia: a hora, quando vem junto, é deixada de lado. mes_antes: 03/13/2026 é 13 de março."""
    t = (texto or "").strip()
    if not t:
        return None
    por_extenso = _data_por_extenso(t)
    if por_extenso:
        return por_extenso
    dia = re.split(r"[T\s]", t)[0]
    if re.fullmatch(r"[34]\d{4}|5[0-4]\d{3}", t):  # a data como o Excel guarda por dentro: dias desde 30/12/1899
        return date(1899, 12, 30) + timedelta(days=int(t))
    if mes_antes and re.match(r"\d{1,2}/\d{1,2}/", dia):
        for formato in ("%m/%d/%Y", "%m/%d/%y"):
            try:
                return datetime.strptime(dia, formato).date()
            except ValueError:
                continue
    for formato in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(dia, formato).date()
        except ValueError:
            continue
    raise ValueError(_("data inválida: {valor} (use AAAA-MM-DD ou DD/MM/AAAA)", valor=repr(texto)))


MESES = {"jan": 1, "ene": 1, "fev": 2, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "mai": 5, "may": 5, "jun": 6, "jul": 7, "ago": 8, "aug": 8,
         "set": 9, "sep": 9, "out": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12, "dic": 12}


def _data_por_extenso(texto):
    """14-jun-26, 14 de junho de 2026, Jun 14, 2026. Outra coisa devolve None."""
    t = _normalizar(texto).replace("_de_", "_")
    achado = re.match(r"(?P<d>\d{1,2})_?(?P<m>[a-z]{3,10})_?(?P<a>\d{4}|\d{2})(_|$)", t) or re.match(r"(?P<m>[a-z]{3,10})_(?P<d>\d{1,2})_(?P<a>\d{4})(_|$)", t)
    mes = MESES.get(achado.group("m")[:3]) if achado else None
    if not mes:
        return None
    ano = int(achado.group("a"))
    try:
        return date(ano + 2000 if ano < 100 else ano, mes, int(achado.group("d")))
    except ValueError:
        return None


def angulo(texto, eixo) -> Optional[Tuple[float, bool]]:
    """Latitude ou longitude em graus decimais ou em graus, minutos e segundos. Devolve (valor, tinha letra).

    -27,5969  |  27°35'48,5"S  |  27 35 48.5 S  |  48°33'O. eixo: "lat" ou "lon".
    """
    t = str(texto or "").strip().upper().replace("−", "-").replace(",", ".")
    if not t:
        return None
    invalido = ValueError(_("latitude ou longitude inválida: {valor}", valor=repr(texto)))
    letras = re.findall(r"[A-Z]+", t)
    validas = {"lat": {"N": 1, "NORTE": 1, "S": -1, "SUL": -1, "SUR": -1},
               "lon": {"E": 1, "L": 1, "LESTE": 1, "ESTE": 1, "W": -1, "O": -1, "OESTE": -1}}[eixo]
    if len(letras) > 1 or (letras and letras[0] not in validas):
        raise invalido
    negativo = "-" in t
    partes = re.findall(r"\d+(?:\.\d+)?", t)
    if not 1 <= len(partes) <= 3 or t.count("-") > 1 or any("." in p for p in partes[:-1]):
        raise invalido
    g, m, s = [float(p) for p in partes] + [0.0] * (3 - len(partes))
    if m >= 60 or s >= 60:
        raise invalido
    valor = g + m / 60 + s / 3600
    if valor > (90 if eixo == "lat" else 180):
        raise invalido
    if letras:
        return valor * validas[letras[0]], True
    return (-valor if negativo else valor), False


def ler_fuso(texto) -> Tuple[Optional[int], str, bool]:
    """(fuso, hemisfério ou "", veio como meridiano central). Aceita 22, 22S, 22 Sul, 22J (letra da faixa do GPS), Fuso 22 e MC -51."""
    t = _normalizar(texto).upper()
    if not t:
        return None, "", False
    if t in ("S", "SUL", "SUR", "SOUTH", "N", "NORTE", "NORTH"):  # a coluna "zona" só com o hemisfério
        return None, "N" if t[0] == "N" else "S", False
    casado = re.fullmatch(r"(?:FUSO|ZONA|ZONE|HUSO|UTM|Z|MC)*_*(\d{1,2})_*([A-Z]*)", t.replace("_ZONE", "").replace("_FUSO", ""))
    if not casado:
        raise ValueError(_("fuso inválido: {valor}", valor=repr(texto)))
    fuso, letra = int(casado.group(1)), casado.group(2)
    if fuso in MERIDIANOS and letra in ("", "W", "O"):
        return MERIDIANOS[fuso], "", True
    if not 1 <= fuso <= 60:
        raise ValueError(_("fuso {fuso} fora de 1 a 60", fuso=fuso))
    if letra in ("", "Z"):
        return fuso, "", False
    if letra in ("S", "SUL", "SUR", "SOUTH"):
        return fuso, "S", False
    if letra in ("N", "NORTE", "NORTH"):
        return fuso, "N", False
    if len(letra) == 1 and letra in "CDEFGHJKLMPQRTUVWX":  # faixa de latitude do GPS: de C a M é sul; de N a X, norte
        return fuso, "S" if letra <= "M" else "N", False
    raise ValueError(_("fuso inválido: {valor}", valor=repr(texto)))


def fuso_do_epsg(epsg):
    for h, base, ultimo in (("S", 31978, 31985), ("N", 31972, 31976)):
        if base <= epsg <= ultimo:
            return 18 + epsg - base, h
    raise ValueError(_("EPSG {epsg} não é SIRGAS 2000 / UTM (31972 a 31976 e 31978 a 31985)", epsg=epsg))


def _com_unidade(titulo, unidade):
    return f"{titulo.strip()} ({unidade.strip()})" if unidade.strip() else titulo


def _achar_cabecalho(linhas):
    """Procura, nas 30 primeiras linhas, a que tem as colunas. Devolve (posição, índice das colunas, títulos)."""
    melhor = None
    # Primeiro cada linha sozinha; depois, duas linhas juntas ("Coordenadas" em cima de "E" e "N").
    candidatas = list(enumerate(linhas[:30]))
    for i in range(1, min(30, len(linhas))):
        n = max(len(linhas[i]), len(linhas[i - 1]))
        cima, baixo = linhas[i - 1] + [""] * (n - len(linhas[i - 1])), linhas[i] + [""] * (n - len(linhas[i]))
        candidatas.append((i, [_com_unidade(c, b) if c.strip() and (not b.strip() or _eh_unidade(b)) else b for c, b in zip(cima, baixo)]))
    for pos, linha in candidatas:
        nomes = [_normalizar(c) for c in linha]
        curtos = [_sem_unidade(c) for c in nomes]
        indice, usados = {}, set()
        for chave, aceitos in ALIASES.items():
            for aceito in aceitos:
                achado = next((i for i in range(len(nomes)) if i not in usados and aceito in (nomes[i], curtos[i])), None)
                if achado is not None:
                    indice[chave] = achado
                    usados.add(achado)
                    break
        palpites = {}
        for i, curto in enumerate(curtos):
            if i not in usados and curto:
                palpites.setdefault(_jeito(curto), []).append(i)
        for chave in ("data", *(c for c, _padrao in JEITOS)):
            if chave not in indice and chave in palpites:
                indice[chave] = min(palpites[chave], key=lambda i: _preferencia(curtos[i]))
        if "prof_na" in indice and "prof_na" in palpites:  # "NA" ao lado de "NA após 24 h"
            indice["prof_na"] = min([indice["prof_na"], *palpites["prof_na"]], key=lambda i: _preferencia(curtos[i]))
        for chave in ("e", "n"):
            if chave in palpites and curtos[indice[chave]] == chave:  # "N" era o número do item; "Coord. Norte UTM" é a coordenada
                indice[chave] = palpites[chave][0]
        if "nome" in indice and ({"e", "n"} <= set(indice) or {"latitude", "longitude"} <= set(indice)):
            return pos, indice, linha
        if melhor is None or len(indice) > len(melhor[1]):
            melhor = (pos, indice, linha)
    return melhor


def ler_pocos(texto: str, separador: Optional[str] = None, fuso_padrao: Optional[str] = None, cota_zero_vale: bool = False) -> Resultado:
    """Lê o texto do CSV. Linhas sem nome ou sem posição são puladas com um aviso; erros de estrutura levantam ErroCsv."""
    texto = texto.lstrip("\ufeff").replace("\x00", "")
    if not texto.strip():
        raise ErroCsv(_("O arquivo está vazio."))
    leitor = csv.reader(io.StringIO(texto), delimiter=separador or detectar_separador(texto), quotechar='"')
    try:
        linhas = list(leitor)
    except csv.Error as erro:
        raise ErroCsv(_("Não consegui ler o arquivo como CSV: {erro}. Abra no Excel e salve de novo como CSV.", erro=erro)) from None
    return ler_linhas(linhas, fuso_padrao, cota_zero_vale)


def ler_linhas(linhas, fuso_padrao: Optional[str] = None, cota_zero_vale: bool = False) -> Resultado:
    """Lê a tabela já separada em linhas e células de texto. fuso_padrao: "22S", usado quando a linha não diz o fuso."""
    linhas = [[("" if c is None else c if isinstance(c, str) else str(c)) for c in ln] for ln in linhas]
    if not any(c.strip() for ln in linhas for c in ln):
        raise ErroCsv(_("O arquivo está vazio."))
    primeira = next(i for i, ln in enumerate(linhas) if any(c.strip() for c in ln))
    pos, indice, titulos = _achar_cabecalho(linhas)
    linhas[pos] = titulos
    estranhas = []
    if "nome" in indice and pos + 1 < len(linhas):  # linha só com as unidades embaixo do cabeçalho
        de_baixo = linhas[pos + 1]
        # "Units; m; m; ; ft; ft": nenhuma linha de dados tem unidade no lugar de E e N, ou só unidades depois do nome.
        lugar = [de_baixo[indice[k]] for k in ("e", "n", "latitude", "longitude") if k in indice and indice[k] < len(de_baixo)]
        outras = [c for i, c in enumerate(de_baixo) if i != indice["nome"] and re.sub(r"[\s\-–—]", "", c)]
        if outras and (all(_eh_unidade(c) for c in outras) or (lugar and all(_eh_unidade(c) for c in lugar))):
            linhas[pos] = titulos = [_com_unidade(c, de_baixo[i]) if i < len(de_baixo) and c.strip() and i != indice["nome"] and _eh_unidade(de_baixo[i]) else c for i, c in enumerate(titulos)]
            estranhas = [titulos[indice[k]].strip() + f" ({de_baixo[indice[k]].strip()})" for k in ("cota_boca", "cota_ref", "prof_na", "carga", "carga_corrigida", "prof_total")
                         if k in indice and indice[k] < len(de_baixo) and re.sub(r"[\s\-–—]", "", de_baixo[indice[k]]) and not _eh_unidade(de_baixo[indice[k]])]
            linhas[pos + 1] = [""] * len(de_baixo)
    tem_en, tem_latlon = {"e", "n"} <= set(indice), {"latitude", "longitude"} <= set(indice)
    faltando = [c for c in ("nome", "e", "n") if c not in indice] if not tem_latlon else [c for c in ("nome",) if c not in indice]
    if not tem_latlon and "fuso" not in indice and "epsg" not in indice and not fuso_padrao:
        faltando.append("fuso")
    if faltando:
        if not indice:
            pos = primeira
        lidas = ", ".join(c.strip() or _("(vazia)") for c in linhas[pos][:30])
        dica = ""
        if faltando == ["fuso"]:
            dica = " " + _("Se todos os pontos são do mesmo fuso, escolha-o no campo \"Fuso UTM, se o arquivo não disser\".")
        elif "nome" in indice or tem_en:
            dica = " " + _("No lugar de E, N e fuso, também servem latitude e longitude.")
        if faltando != ["fuso"] and indice:
            dica += " " + _("Se a coluna existe com outro nome, troque o nome dela na planilha: furo, E, N e fuso.")
        nomes = {"e": "E", "n": "N", "nome": _("nome"), "fuso": _("fuso")}
        raise ErroCsv(_("Faltam colunas obrigatórias no arquivo: {faltando}. Colunas lidas: {lidas}.",
                        faltando=", ".join(nomes.get(c, c) for c in faltando), lidas=lidas) + dica)

    cabecalho = [_normalizar(c) for c in linhas[pos]]
    res = Resultado(cota_zero_vale=cota_zero_vale)
    if {"codigo", "tipo_de_n_a", "situacao"} <= set(cabecalho):
        res.formato = "estrato_pontos"
    padrao = ler_fuso(fuso_padrao)[:2] if fuso_padrao else (None, "")
    corpo = [(i, ln) for i, ln in enumerate(linhas[pos + 1:], start=pos + 2) if any(c.strip() for c in ln)]

    if estranhas:
        res.unidade_em_duvida = True
        res.avisar("pes", _("Não conheço a unidade destas colunas: {colunas}. Carga hidráulica não calculada. Passe os valores para metros.", colunas=", ".join(estranhas)))
    _nivel_que_e_cota(indice, cabecalho)
    _conferir_colunas(res, linhas, pos, indice)

    def celula(linha, chave):
        i = indice.get(chave)
        return linha[i].strip() if i is not None and i < len(linha) else ""

    # "1.230" num arquivo que usa vírgula decimal é mil duzentos e trinta; num arquivo com ponto decimal, é 1,230.
    numericas = ("e", "n", "cota_boca", "cota_ref", "prof_na", "carga", "prof_total")
    marcas = _marca_decimal([celula(ln, c) for _i, ln in corpo for c in numericas if c in indice and not isinstance(ln[indice[c]] if indice[c] < len(ln) else "", Medida)])
    milhares = {c: _milhar_da_coluna([celula(ln, c) for _i, ln in corpo if not isinstance(ln[indice[c]] if indice[c] < len(ln) else "", Medida)], marcas)
                for c in ("cota_boca", "cota_ref", "carga", "carga_corrigida") if c in indice}
    fatores = {c: fator_da_unidade(cabecalho[indice[c]]) for c in (*numericas, "carga_corrigida") if c in indice}
    em_pes, em_cm = [c for c in fatores if fatores[c] == 0.3048], [c for c in fatores if fatores[c] < 0.3]
    if {"e", "n"} & set(em_pes):
        raise ErroCsv(_("As coordenadas E e N estão em pés. O UTM é em metros: converta antes."))
    # Outra leitura do NA, com a mesma unidade e a mesma referência, serve quando a escolhida está vazia naquele poço.
    reservas = [] if "prof_na" not in indice or res.na_em_duvida else sorted(
        (i for i, c in enumerate(cabecalho) if i not in indice.values() and _jeito_ou_nome(linhas[pos][i], "prof_na") and fator_da_unidade(c) == fatores["prof_na"] and not DATUM_VERTICAL.search(c)
         and all(bool(x.search(c)) == bool(x.search(cabecalho[indice["prof_na"]])) for x in (DO_TERRENO, DO_TUBO))), key=lambda i: _preferencia(_sem_unidade(cabecalho[i])))
    if em_pes:
        res.avisar("pes", _("Converti de pés para metros: {colunas}.", colunas=", ".join(linhas[pos][indice[c]].strip() for c in em_pes)))
    sem_unidade = [c for c in ("cota_ref", "cota_boca", "prof_na", "carga", "carga_corrigida", "prof_total") if c in indice and fatores[c] == 1 and not METROS.search("_" + cabecalho[indice[c]])]
    if em_pes and "prof_total" in sem_unidade:
        sem_unidade.remove("prof_total")
        titulo_prof = linhas[pos][indice.pop("prof_total")].strip()
        res.colunas = [c for c in res.colunas if c[1] != titulo_prof]
        res.ignoradas.append(titulo_prof)
        res.avisar("pes", _("{colunas}: não diz a unidade, e outra coluna está em pés. Ficou fora da conta. Escreva a unidade no nome, como (m) ou (ft).", colunas=titulo_prof))
    if em_pes and sem_unidade:
        res.unidade_em_duvida = True
        res.avisar("pes", _("{colunas}: não diz a unidade, e outra coluna está em pés. Carga hidráulica não calculada. Escreva a unidade no nome, como (m) ou (ft).", colunas=", ".join(linhas[pos][indice[c]].strip() for c in sem_unidade)))
    if em_cm:
        res.avisar("pes", _("Converti para metros o que estava em centímetros, milímetros ou polegadas: {colunas}.", colunas=", ".join(linhas[pos][indice[c]].strip() for c in em_cm)))
    titulo_na = cabecalho[indice["prof_na"]] if "prof_na" in indice else ""
    res.referencia_na = "tubo" if DO_TUBO.search(titulo_na) else "terreno" if DO_TERRENO.search(titulo_na) else ""
    res.na_corrigido = bool(CORRIGIDO.search(titulo_na))
    res.cota_do_terreno = "cota_boca" in indice and bool(DO_TERRENO.search(cabecalho[indice["cota_boca"]]))
    mes_antes, sem_ordem = ordem_da_data(res, [celula(ln, "data") for _i, ln in corpo],
                                          [ln[i].strip() for i, c in enumerate(cabecalho) if re.search(r"(^|_)(data|date|fecha)(_|$)", c) and i != indice.get("data") for _i, ln in corpo if i < len(ln)])
    usados = set(indice.values())
    livres = [i for i, c in enumerate(linhas[pos]) if i not in usados and c.strip()]
    avisos_hemisferio, anterior, linha_de_cima, mescladas = 0, None, 0, []

    for numero_linha, linha in corpo:
        notas = []
        if anterior and numero_linha == linha_de_cima + 1 and _continua_o_de_cima(linha, anterior, celula):
            linha = [linha[i] if i < len(linha) else "" for i in range(max(len(linha), len(anterior)))]
            for chave in ("nome", "e", "n", "latitude", "longitude", "fuso", "hemisferio", "epsg", "cota_boca", "cota_ref", "prof_total"):
                i = indice.get(chave)
                if i is not None and i < len(anterior) and not linha[i].strip():
                    linha[i] = anterior[i]
            mescladas.append(numero_linha)
            notas.append(_("célula mesclada: conferir o poço"))
        try:
            nome = celula(linha, "nome")
            if not nome:
                raise ValueError(_("nome vazio (se a célula está mesclada na planilha, repita o nome em cada linha)"))
            if len(nome) > 1 and nome[0] == "'":
                nome = nome[1:]  # apóstrofo que protege de fórmula no Excel
            local = _posicao(res, linha, celula, nome, tem_en, tem_latlon, padrao, notas)
        except ValueError as erro:
            res.avisar("linha", _("Linha {linha}: {erro}. Linha ignorada.", linha=numero_linha, erro=erro))
            anterior = None
            continue
        anterior, linha_de_cima = linha, numero_linha
        e, n, fuso, hem, assumido = local
        avisos_hemisferio += assumido

        def medida(chave, rotulo):
            bruto = celula(linha, chave)
            if chave == "prof_na" and SECO.fullmatch(_normalizar(bruto)):
                poco.seco = True
                poco.tipo_na = bruto
                return None
            try:
                valor = numero(bruto)
            except ValueError:
                res.avisar("medida", _("{nome} (linha {linha}): {coluna} = {valor} não é um número. O ponto entrou sem esse valor.",
                                       nome=nome, linha=numero_linha, coluna=rotulo, valor=repr(bruto)))
                notas.append(_("{coluna} não numérica", coluna=rotulo))
                return None
            if sem_dado(valor, chave in ("prof_na", "prof_total") or abs(valor or 0) > 9000):
                res.avisar("sem_dado", _("{nome} (linha {linha}): {coluna} = {valor} parece ser o código de \"sem dado\". Tratei como vazio.", nome=nome, linha=numero_linha, coluna=rotulo, valor=bruto))
                notas.append(_("{coluna}: código de sem dado", coluna=rotulo))
                return None
            tres_casas = re.fullmatch(r"\s*-?[1-9]\d{0,2}([.,])\d{3}\s*m?\s*", bruto)
            if tres_casas and chave in milhares and not isinstance(linha[indice[chave]], Medida):
                leitura = milhares[chave].get(tres_casas.group(1))
                if leitura == "milhar":
                    valor = round(valor * 1000, 3)
                    res.avisar("milhar", _("{nome} (linha {linha}): {coluna} = {bruto} foi lida como {valor} m, porque nas outras células o decimal é outro sinal. Confira.",
                                           nome=nome, linha=numero_linha, coluna=rotulo, bruto=bruto, valor=fmt(valor, 3)))
                    notas.append(_("conferir {coluna}", coluna=rotulo))
                elif leitura == "dúvida":
                    poco.cota_duvidosa = True
                    res.avisar("milhar", _("{nome} (linha {linha}): {coluna} = {bruto} pode ser {a} m ou {b} m. Entrou como {a} m, sem carga hidráulica. Escreva sem o separador de milhar ou com duas casas.",
                                           nome=nome, linha=numero_linha, coluna=rotulo, bruto=bruto, a=fmt(valor, 3), b=fmt(valor * 1000, 0)))
                    notas.append(_("conferir {coluna}", coluna=rotulo))
            return valor * fatores.get(chave, 1.0) if valor is not None else None

        poco = Poco(numero_linha, nome, e, n, fuso, hem, notas=notas)
        poco.na_corrigido = res.na_corrigido
        reserva = next((i for i in reservas if i < len(linha) and not _sem_leitura(linha[i])), None) if reservas and _sem_leitura(celula(linha, "prof_na")) else None
        if reserva is not None:
            i = indice["prof_na"]
            linha = [*linha, *[""] * (i + 1 - len(linha))]
            linha[i] = linha[reserva]
            poco.na_corrigido = bool(CORRIGIDO.search(cabecalho[reserva]))
            res.avisar("na_reserva", _("{nome}: \"{vazia}\" está vazia. Usei \"{usada}\".", nome=nome, vazia=linhas[pos][i].strip(), usada=linhas[pos][reserva].strip()))
            notas.append(_("NA da coluna {coluna}", coluna=linhas[pos][reserva].strip()))
        poco.cota_boca = medida("cota_boca", _("cota"))
        poco.cota_ref = medida("cota_ref", _("cota da referência"))
        poco.prof_na = medida("prof_na", _("profundidade do NA"))
        poco.prof_total = medida("prof_total", _("profundidade"))
        poco.carga_lida = medida("carga_corrigida", _("carga"))
        if poco.carga_lida is None:
            poco.carga_lida = medida("carga", _("carga"))
        poco.tipo_na = celula(linha, "tipo_na") or poco.tipo_na
        excluido, motivo = _normalizar(celula(linha, "excluido")), celula(linha, "motivo_exclusao")
        poco.excluido = excluido in ("sim", "s", "1", "true", "yes", "si") or ("excluido" not in indice and bool(motivo))
        if poco.excluido:
            poco.notas.append(_("excluído da interpolação") + (f": {motivo}" if motivo else ""))
        try:
            if sem_ordem and dia_e_mes_em_duvida(celula(linha, "data")):
                raise ValueError(_("data com dia e mês em dúvida: {valor}", valor=repr(celula(linha, "data"))))
            dia = data(celula(linha, "data"), mes_antes)
        except ValueError as erro:
            dia = None
            res.avisar("data", _("{nome} (linha {linha}): {erro}. O ponto entrou sem data.", nome=nome, linha=numero_linha, erro=erro))
            notas.append(_("data não lida"))
        if res.formato == "estrato_pontos":
            poco.data_furo = dia
        else:
            poco.data = dia
        poco.extras = tuple(linha[i].strip() if i < len(linha) else "" for i in livres)
        poco.fase_livre = any(_tem_fase_livre(linha[i]) for i in livres if i < len(linha) and FASE_LIVRE.search(cabecalho[i]) and not CONCENTRACAO.search(cabecalho[i]))
        outro = next((linha[i].strip() for i in livres if i < len(linha) and cabecalho[i] in DATUM and OUTRO_DATUM.search(_normalizar(linha[i]))), "")
        if outro:
            res.avisar("datum", _("{nome}: o arquivo diz que a coordenada está em {datum}. Este plugin lê tudo como SIRGAS 2000, e o ponto fica dezenas de metros fora do lugar. Converta a coordenada antes.", nome=nome, datum=outro))
            poco.notas.append(_("coordenada em {datum}, não em SIRGAS 2000", datum=outro))
        res.pocos.append(poco)

    if mescladas:
        res.avisar("mescladas", _("{n} linha(s) sem nome e sem coordenada, com data e NA, foram lidas como outra medição do poço de cima (célula mesclada): linhas {linhas}. Confira.",
                                  n=len(mescladas), linhas=", ".join(map(str, mescladas[:12])) + ("..." if len(mescladas) > 12 else "")))
    fora = res._avisos.pop("fora", [])
    if fora:
        res.avisar("fora", _("{nomes}: a latitude e a longitude caem fora do Brasil. Se o ponto não é de outro país, confira o sinal e a ordem das colunas.", nomes=", ".join(fora[:10]) + ("..." if len(fora) > 10 else "")))
    if avisos_hemisferio:
        res.avisar("hemisferio", _("Há linhas sem hemisfério: assumi S (sul), o caso do Brasil quase inteiro. Preencha a coluna hemisfério (S ou N) para evitar dúvida."))
    if not res.pocos:
        raise ErroCsv(_("Nenhuma linha válida no arquivo.") + "\n" + "\n".join(res.avisos))
    _tipar_extras(res, [linhas[pos][i].strip() for i in livres])
    return res


def _sem_leitura(texto):
    """Célula vazia, "-", "n/a" ou -9999."""
    try:
        valor = numero(texto)
    except ValueError:
        return False
    return valor is None or sem_dado(valor, True)


def _continua_o_de_cima(linha, anterior, celula):
    """Célula mesclada no Excel: a linha só tem a data e a leitura, e o nome e a posição ficaram na linha de cima."""
    if any(celula(linha, c) for c in ("nome", "e", "n", "latitude", "longitude")) or not (celula(linha, "prof_na") or celula(linha, "carga")):
        return False
    # Outra cota, ou a mesma data de cima: é outro poço, com o nome esquecido.
    if any(celula(linha, c) and celula(linha, c) != celula(anterior, c) for c in ("cota_boca", "cota_ref", "prof_total")) or celula(linha, "data") == celula(anterior, "data"):
        return False
    try:
        return data(celula(linha, "data")) is not None
    except ValueError:
        return bool(re.fullmatch(r"\d{1,2}/\d{1,2}/(\d{2}|\d{4})", celula(linha, "data")))


def _marca_decimal(textos):
    """{"," e/ou "."}: as marcas que são decimais com certeza neste arquivo. "1,105" sozinho não prova nada: pode ser milhar."""
    marcas = set()
    for t in textos:
        t = re.sub(r"[\smM]", "", t)
        ambos = re.fullmatch(r"[+-]?\d{1,3}(?:([.,])\d{3})+([.,])\d+", t)
        if ambos and ambos.group(1) != ambos.group(2):
            marcas.add(ambos.group(2))
            continue
        um = re.fullmatch(r"[+-]?(\d*)([.,])(\d+)", t)
        if um and (len(um.group(3)) != 3 or len(um.group(1)) > 3 or um.group(1) in ("", "0")):
            marcas.add(um.group(2))
    return marcas


def _perto_de_mil(casos, textos):
    """Os vizinhos sem sinal nenhum (998, 1000) dizem que "1.001" é mil e um."""
    inteiros = [abs(int(t)) for t in (x.strip() for x in textos) if re.fullmatch(r"-?\d{3,4}", t)]
    return bool(inteiros) and all(0.5 < abs(c) * 1000 / statistics.median(inteiros) < 2 for c in casos)


def _milhar_da_coluna(textos, marcas):
    """{sinal: "milhar", "dúvida" ou "decimal"} para os "1.105" e "1,105" desta coluna. A coluna inteira segue a mesma leitura."""
    da_coluna, saida = _marca_decimal(textos), {}
    for sinal, outro in ((".", ","), (",", ".")):
        casos = [t for t in textos if re.fullmatch(rf"\s*-?[1-9]\d{{0,2}}[{sinal}]\d{{3}}\s*m?\s*", t)]
        if not casos:
            continue
        if outro in da_coluna:
            saida[sinal] = "dúvida" if sinal in da_coluna else "milhar"
        elif sinal in da_coluna or any(abs(numero(t)) * 1000 > MAIOR_COTA_BR for t in casos):
            saida[sinal] = "decimal"  # vezes mil, uma cota desta coluna passaria do pico mais alto do Brasil
        elif _perto_de_mil([numero(t) for t in casos], textos):
            saida[sinal] = "milhar"  # 998; 1.001; 1.002: só faz sentido como mil e um
        elif sinal in marcas and outro not in marcas:
            saida[sinal] = "decimal"
        elif outro in marcas and sinal == "," and idioma() == "en":
            saida[sinal] = "milhar"
        else:
            saida[sinal] = "dúvida"
    return saida


def dia_e_mes_em_duvida(texto):
    """03/10/2026 pode ser 3 de outubro ou 10 de março; 13/10/2026 e 10/10/2026 não deixam dúvida."""
    achado = re.match(r"\s*(\d{1,2})/(\d{1,2})/\d{2,4}", texto)
    return bool(achado) and int(achado.group(1)) <= 12 and int(achado.group(2)) <= 12 and int(achado.group(1)) != int(achado.group(2))


def ordem_da_data(res, textos, outras=()):
    """(o mês vem antes, não dá para saber). O padrão é o dia antes; o arquivo inteiro diz se é o contrário."""
    def provas(lista):
        """(datas que só podem ter o dia antes, datas que só podem ter o mês antes)"""
        pares = [(t, int(m.group(1)), int(m.group(2))) for t, m in ((t, re.match(r"\s*(\d{1,2})/(\d{1,2})/\d{2,4}", t)) for t in lista) if m]
        return [t for t, a, _b in pares if a > 12], [t for t, a, b in pares if b > 12 and a <= 12]
    dia_antes, mes_antes = provas(textos)
    em_duvida = sum(dia_e_mes_em_duvida(t) for t in textos)
    if len(mes_antes) == 1 and not dia_antes and em_duvida >= 3:
        res.avisar("ordem_data", _("Só uma data tem o mês na frente ({texto}): pode ser erro de digitação. As {n} datas que podem ser lidas dos dois jeitos ficaram sem data. Corrija essa linha, ou escreva as datas como AAAA-MM-DD.", texto=mes_antes[0], n=em_duvida))
        return True, True
    if not dia_antes and not mes_antes and em_duvida:  # a coluna da medição não prova nada: vale o jeito das outras datas do arquivo
        dia_antes, mes_antes = provas(outras)
        if dia_antes and mes_antes:
            dia_antes = mes_antes = []
    if mes_antes and dia_antes:
        res.avisar("ordem_data", _("O arquivo mistura datas com o dia na frente e com o mês na frente. As que podem ser lidas dos dois jeitos ficaram sem data. Escreva as datas como AAAA-MM-DD."))
        return True, True
    if mes_antes:
        res.avisar("ordem_data", _("As datas deste arquivo têm o mês na frente (MM/DD/AAAA), como {texto}. Li todas assim.", texto=mes_antes[0]))
        return True, False
    duvida = next((t for t in textos if dia_e_mes_em_duvida(t)), "")
    if duvida and not dia_antes and idioma() == "en":
        res.avisar("ordem_data", _("Li as datas com o dia na frente: {texto} virou {iso} (AAAA-MM-DD). Se o mês vem na frente, escreva as datas como AAAA-MM-DD.", texto=duvida.split()[0], iso=data(duvida).isoformat()))
    return False, False


def _conferir_colunas(res, linhas, pos, indice):
    """Guarda o que foi entendido do cabeçalho e avisa quando ele deixa dúvida."""
    titulos = [c.strip() for c in linhas[pos]]
    rotulos = {"nome": _("nome"), "e": "E", "n": "N", "fuso": _("fuso"), "hemisferio": _("hemisfério"), "epsg": "EPSG", "latitude": _("latitude"),
               "longitude": _("longitude"), "cota_ref": _("cota do topo do tubo"), "cota_boca": _("cota da boca"), "prof_na": _("profundidade do NA"),
               "carga_corrigida": _("carga corrigida"), "carga": _("carga"), "prof_total": _("profundidade do furo"), "data": _("data"),
               "tipo_na": _("tipo de NA"), "excluido": _("excluído"), "motivo_exclusao": _("motivo da exclusão")}
    # "Location ID" é o local; "Monitoring Well", o poço.
    if "nome" in indice and re.search(r"(^|_)(location|site|area|local|lugar)(_|$)", _normalizar(titulos[indice["nome"]])):
        poco = next((i for i, c in enumerate(titulos) if i not in indice.values() and _jeito(_normalizar(c)) == "nome" and not re.search(r"location|site|area|local", _normalizar(c))), None)
        indice["nome"] = indice["nome"] if poco is None else poco
    # "E (SAD 69)" ao lado de "E (SIRGAS 2000)": vale o par em SIRGAS.
    pares = {k: [i for i, c in enumerate(titulos) if i == indice[k] or (i not in indice.values() and _jeito_ou_nome(c, k))] for k in ("e", "n") if k in indice}
    em_sirgas = {k: [i for i in v if not OUTRO_DATUM.search(_normalizar(titulos[i]))] for k, v in pares.items()}
    deixadas = set()
    if len(pares) == 2 and all(em_sirgas.values()):
        for k in pares:
            deixadas |= {i for i in pares[k] if i not in em_sirgas[k]}
            indice[k] = indice[k] if indice[k] in em_sirgas[k] else em_sirgas[k][0]
    if "data" in indice and res.formato != "estrato_pontos":
        # "Data" ao lado de "Data da coleta": a que diz ser da medição vale.
        candidatas = [i for i, c in enumerate(titulos) if i == indice["data"] or (i not in indice.values() and _jeito(_sem_unidade(_normalizar(c))) == "data")]
        indice["data"] = min(candidatas, key=lambda i: (_ordem_de_data(_normalizar(titulos[i])), i != indice["data"]))
    res.colunas = [(rotulos[c], titulos[i]) for c, i in sorted(indice.items(), key=lambda it: it[1])]
    livres = [i for i in range(len(titulos)) if titulos[i] and i not in indice.values()]
    res.ignoradas = [titulos[i] for i in livres]
    curtos = [_sem_unidade(_normalizar(c)) for c in titulos]
    for chave in ("prof_na", "cota_ref", "cota_boca", "prof_total", "e", "n", "data"):
        repetidas = [i for i in livres if re.sub(r"_\d{1,2}$", "", curtos[i]) in ALIASES[chave] or _jeito(curtos[i]) == chave]
        if chave in indice and repetidas and chave in ("e", "n"):
            repetidas = [i for i in repetidas if curtos[i] != chave]
        if chave in indice and repetidas:
            usada = indice[chave]
            gemeas = [i for i in repetidas if _normalizar(titulos[i]) == _normalizar(titulos[usada])]
            iguais = [titulos[i] + (" " + _("(coluna {n})", n=i + 1) if i in gemeas else "") for i in repetidas]
            res.avisar("coluna_dupla", _("O arquivo tem mais de uma coluna de {o_que}. Usei \"{usada}\"; {outras} ficou de fora da conta.",
                                         o_que=rotulos[chave], usada=titulos[usada] + (" " + _("(coluna {n})", n=usada + 1) if gemeas else ""), outras=", ".join(f'"{x}"' for x in iguais)))
            if chave == "prof_na" and gemeas:
                res.na_em_duvida = True
                res.avisar("coluna_dupla", _("Há colunas de NA com o mesmo nome, e não dá para saber qual vale: carga hidráulica não calculada. Deixe só uma, ou uma linha para cada medição."))
    por_data = [titulos[i] for i in livres if re.match(r"(prof_|profundidade_)?(do_)?(na|ne|nivel|agua|dtw|depth_to_water)_.*\d", curtos[i]) and ("prof_na" not in indice or re.sub(r"_\d{1,2}$", "", curtos[i]) not in ALIASES["prof_na"]) and not _jeito(curtos[i])]
    if por_data:
        res.avisar("coluna_por_data", _("Parece haver uma coluna de NA para cada campanha ({colunas}). O plugin lê uma medição por linha: repita o poço em cada data, com uma coluna \"data\" e uma coluna \"NA\".", colunas=", ".join(por_data[:6])))
    if "cota_boca" in indice or "cota_ref" in indice:
        if not {"prof_na", "carga", "carga_corrigida"} & set(indice):
            res.avisar("sem_coluna_na", _("Não achei a coluna da profundidade do NA: a carga hidráulica não foi calculada. Se ela existe, chame-a de \"NA\"."))
    elif "prof_na" in indice and not {"carga", "carga_corrigida"} & set(indice):
        res.avisar("sem_coluna_cota", _("Não achei a coluna da cota: sem ela não há carga hidráulica. Se ela existe, chame-a de \"cota\"."))
    com_agua = {"prof_na", "carga", "carga_corrigida"} & set(indice)
    piezo = _normalizar(titulos[indice["prof_na"]]) if "prof_na" in indice else ""
    if "piezometric" in piezo and not re.search(r"prof|depth", piezo) and not DO_TERRENO.search(piezo) and not DO_TUBO.search(piezo) and {"cota_boca", "cota_ref"} & set(indice):
        res.avisar("piezometrico", _("\"{coluna}\" pode ser profundidade ou cota. Li como profundidade do NA. Se é a cota da água, chame a coluna de \"carga hidráulica\".", coluna=titulos[indice["prof_na"]]))
    sobra = next((titulos[i] for i in livres if re.search(r"stick_?up|^ressalto|(casing|riser|tube|pipe|toc)_height|(altura|alt|h)_(do_|da_|del_|de_la_)?(tubo|boca|brocal|tuberia|revestimento|casing)", curtos[i])
                  and any(re.search(r"[1-9]", ln[i]) for ln in linhas[pos + 1:] if i < len(ln))), None)
    if sobra and "prof_na" in indice and "cota_boca" in indice and "cota_ref" not in indice and not DO_TERRENO.search(_normalizar(titulos[indice["prof_na"]])):
        res.avisar("altura_do_tubo", _("Há a altura do tubo (\"{coluna}\"), que não entra na conta. Se o NA foi medido do topo do tubo, some essa altura à cota do terreno e ponha o resultado em uma coluna \"cota do topo do tubo\".", coluna=sobra))
    datas = [titulos[i] for i in livres if E_DATA.search(curtos[i])]
    if com_agua and datas and "data" not in indice:
        res.avisar("sem_coluna_data", _("Não sei qual é a data da medição do NA. Ficou fora da conta: {colunas}. Sem ela, não aviso se houver campanhas misturadas. Se for uma dessas, chame-a de \"data da medição\".", colunas=", ".join(f'"{x}"' for x in datas[:6])))
    fundos = [titulos[i] for i in livres if re.match(r"(prof|profundidade|profundidad|depth|fundo|bottom)(_|$)", curtos[i]) and not re.search(r"filtro|bomba|coleta|amostra|sample|pump|screen|oleo|selo|cimento|agua|water|nivel|level|lencol|freatic|product|(^|_)(na|gw|nf)(_|$)", curtos[i])]
    if fundos and "prof_total" not in indice:
        res.avisar("sem_coluna_prof", _("Não sei se esta é a profundidade do furo: {colunas}. Ficou fora da conta. Se for, chame-a de \"profundidade do furo\".", colunas=", ".join(f'"{x}"' for x in fundos[:6])))
    cotas = [titulos[i] for i in livres if re.match(r"(cota|elev\w*|altitud\w*)(_|$)", curtos[i]) and not OUTRA_COISA.search(curtos[i])]
    if cotas and not {"cota_boca", "cota_ref", *com_agua} & set(indice):
        res.avisar("sem_coluna_cota", _("Não sei se esta é a cota da boca do furo: {colunas}. Ficou fora da conta. Se for, chame-a de \"cota\".", colunas=", ".join(f'"{x}"' for x in cotas[:6])))
    titulo = next((c.strip() for ln in linhas[:pos + 1] for i, c in enumerate(ln) if OUTRO_DATUM.search(_normalizar(c)) and not (ln is linhas[pos] and i in deixadas)), "")
    if titulo:
        res.avisar("datum", _("O arquivo fala em outro sistema de referência (\"{texto}\"). Este plugin lê tudo como SIRGAS 2000: se as coordenadas são de outro, os pontos ficam dezenas de metros fora do lugar. Converta antes.", texto=titulo[:80]))


def _tem_fase_livre(texto):
    """Espessura ou profundidade do produto maior que zero, ou "sim"."""
    try:
        valor = numero(texto)
    except ValueError:
        return _normalizar(texto) in ("sim", "s", "si", "yes", "presente", "detectada", "present", "x")
    return bool(valor and valor > 0)


def _posicao(res, linha, celula, nome, tem_en, tem_latlon, padrao, notas):
    """(e, n, fuso, hemisfério, hemisfério foi suposto). Levanta ValueError quando não dá para posicionar o ponto."""
    lat = lon = None
    if tem_latlon and celula(linha, "latitude") and celula(linha, "longitude"):
        try:
            (lat, lat_com_letra), (lon, com_letra) = angulo(celula(linha, "latitude"), "lat"), angulo(celula(linha, "longitude"), "lon")
        except ValueError:
            if not (tem_en and celula(linha, "e") and celula(linha, "n")):
                raise
        else:
            if not lat_com_letra and not com_letra and -74.5 <= lat <= -34 and -34 < lon <= 5.5:
                lat, lon = lon, lat
                res.avisar("trocados", _("{nome}: latitude e longitude estavam trocadas. Destroquei (latitude {lat}, longitude {lon}).", nome=nome, lat=fmt(lat, 6), lon=fmt(lon, 6)))
                notas.append(_("latitude e longitude destrocadas"))
            if lon > 0 and not com_letra:
                if lat > 5.5 and not lat_com_letra:
                    lat = -lat  # as duas vieram sem sinal: no Brasil, acima de 5,5 graus só pode ser sul
                    res.avisar("longitude", _("{nome}: a latitude veio sem o sinal de menos e sem N ou S. Li como sul (S).", nome=nome))
                    notas.append(_("latitude lida como sul"))
                lon = -lon  # os fusos do SIRGAS 2000 / UTM ficam todos a oeste
                res.avisar("longitude", _("{nome}: a longitude veio sem o sinal de menos. Li como oeste (W).", nome=nome))
    e = numero(celula(linha, "e")) if tem_en else None
    n = numero(celula(linha, "n")) if tem_en else None

    if e is None or n is None:
        if lat is None:
            raise ValueError(_("E ou N vazio") if tem_en else _("latitude ou longitude vazia"))
        fuso, hem = padrao if padrao[0] else (utm.fuso_utm(lon), "S" if lat < 0 else "N")
        r = utm.latlon_para_utm(lat, lon, fuso, hem or ("S" if lat < 0 else "N"))
        if lat > 5.5 or lat < -34 or not -74.5 <= lon <= -28:
            res.avisar("fora", nome)
            notas.append(_("fora do Brasil: conferir"))
        return r["e"], r["n"], r["fuso"], r["hemisferio"], 0

    if e > 1000000 and 100000 <= n <= 900000:
        e, n = n, e
        res.avisar("trocados", _("{nome}: E e N estavam trocados. Destroquei (E = {e}, N = {n}).", nome=nome, e=fmt(e), n=fmt(n)))
        notas.append(_("E e N destrocados"))
    # "741.816" sem decimal é milhar: E nunca é menor que 100.000 m.
    if 100 <= e < 1000 and re.fullmatch(r"\d{3}[.,]\d{3}", celula(linha, "e")):
        e *= 1000
    epsg, fuso, hem_do_fuso, meridiano = celula(linha, "epsg"), None, "", False
    if celula(linha, "fuso"):
        fuso, hem_do_fuso, meridiano = ler_fuso(celula(linha, "fuso"))
    elif epsg:
        achado = re.search(r"\d{4,6}", epsg)
        if not achado:
            raise ValueError(_("EPSG inválido: {valor}", valor=repr(epsg)))
        fuso, hem_do_fuso = fuso_do_epsg(int(achado.group()))
    elif padrao[0]:
        fuso, hem_do_fuso = padrao
    elif lat is not None:
        fuso, hem_do_fuso = utm.fuso_utm(lon), "S" if lat < 0 else "N"
    if fuso is None and padrao[0]:  # a coluna só dizia "Sul"
        fuso, hem_do_fuso = padrao[0], hem_do_fuso or padrao[1]
    if fuso is None:
        raise ValueError(_("fuso vazio"))
    if meridiano:
        res.avisar("meridiano", _("{nome}: o fuso veio como meridiano central ({valor}). Li como fuso {fuso}.",
                                  nome=nome, valor=celula(linha, "fuso"), fuso=fuso))
    hem_txt = celula(linha, "hemisferio").upper()[:1]
    if hem_txt and hem_txt not in ("N", "S"):
        raise ValueError(_("hemisfério inválido: {valor} (use N ou S)", valor=repr(celula(linha, "hemisferio"))))
    hem, assumido = hem_txt or hem_do_fuso, 0
    if not hem:
        hem, assumido = "S", 1
    if not 100000 <= e <= 900000:
        raise ValueError(_("E = {e} fora do intervalo UTM (100000 a 900000 m)", e=fmt(e)))
    if not 0 <= n <= 10000000:
        raise ValueError(_("N = {n} fora do intervalo UTM (0 a 10000000 m)", n=fmt(n)))
    if hem == "N" and n > 1000000:
        res.avisar("hem_trocado", _("{nome}: N = {n} é muito alto para o hemisfério norte. Confira se o hemisfério não é S.", nome=nome, n=fmt(n)))
    if hem == "S" and n < 6000000:
        res.avisar("hem_trocado", _("{nome}: N = {n} é baixo para o hemisfério sul no Brasil (a partir de cerca de 6.200.000 m, ao sul do paralelo 33 S). Confira o N e o hemisfério.", nome=nome, n=fmt(n)))
    if lat is not None:
        r = utm.latlon_para_utm(lat, lon, fuso, hem)
        distancia = math.hypot(r["e"] - e, r["n"] - n)
        if distancia > TOLERANCIA_LATLON_M:
            res.avisar("discorda", _("{nome}: E e N ficam a {d} m da latitude e longitude da mesma linha. Usei E e N. Confira o fuso e o sistema de referência (SAD 69 e Córrego Alegre dão dezenas de metros de diferença).",
                                     nome=nome, d=fmt(distancia, 0)))
            notas.append(_("E e N não batem com a latitude e a longitude"))
    return e, n, fuso, hem, assumido


def _tipar_extras(res, nomes):
    """As outras colunas do arquivo vão junto: número quando todas as células são número, texto no resto."""
    for i, nome in enumerate(nomes):
        valores = [p.extras[i] for p in res.pocos]
        try:
            convertidos = [numero(v) for v in valores]
            eh_numero = any(c is not None for c in convertidos)
            # "007" e "1.2.3" são códigos, não números.
            eh_numero = eh_numero and not any(re.match(r"0\d", v) for v in valores)
        except ValueError:
            eh_numero = False
        res.extras.append((nome, eh_numero))
        if eh_numero:
            for p, valor in zip(res.pocos, convertidos):
                p.extras = p.extras[:i] + (valor,) + p.extras[i + 1:]


def _cota_da_conta(res, p):
    """A cota de onde o NA foi medido: a do terreno se o nome da coluna diz isso; no resto, a do topo do tubo quando há."""
    if res.referencia_na == "terreno":
        return p.cota_boca
    return p.cota_ref if p.cota_ref is not None else p.cota_boca


def _calcular_carga(res, p):
    """Preenche p.carga, ou avisa por que não calculou."""
    cota = _cota_da_conta(res, p)
    if p.cota_boca == 0 and not res.cota_zero_vale:
        p.notas.append(_("cota 0,00: conferir"))  # a seção e o DXF olham esta nota
    if p.cota_duvidosa:
        return
    if res.unidade_em_duvida and (p.prof_na is not None or p.carga_lida is not None):
        p.notas.append(_("unidade em dúvida"))
        return
    if p.prof_na is not None and p.carga_lida is None:
        if res.na_em_duvida:
            p.notas.append(_("mais de uma coluna de NA"))
            return
        if res.referencia_na == "terreno" and p.cota_boca is None and p.cota_ref is not None:
            res.avisar("sem_referencia", _("{nome}: o NA foi medido a partir do terreno, e só há a cota do topo do tubo. Carga hidráulica não calculada: falta a cota do terreno.", nome=p.nome))
            p.notas.append(_("sem a cota do terreno"))
            return
        if res.referencia_na == "tubo" and not res.usa_referencia and p.cota_boca is not None:
            if res.cota_do_terreno:
                res.avisar("referencia", _("{nome}: o NA foi medido a partir do topo do tubo, e a cota é a do terreno. Carga hidráulica não calculada: falta a cota do topo do tubo.", nome=p.nome))
                p.notas.append(_("sem a cota do topo do tubo"))
                return
            if "referencia" not in res._avisos:
                res.avisar("referencia", _("O NA foi medido a partir do topo do tubo, e a coluna da cota não diz de onde ela é. Calculei como se fosse a do topo do tubo: confira."))
    if p.fase_livre and p.carga_lida is None and p.prof_na is not None and not p.na_corrigido:
        res.avisar("fase_livre", _("{nome}: há fase livre registrada, e o produto sobre a água muda a carga. Carga hidráulica não calculada: corrija-a pela espessura e pela densidade do produto e ponha o valor em uma coluna \"carga corrigida\".", nome=p.nome))
        p.notas.append(_("fase livre: falta a carga corrigida"))
        return
    if p.cota_ref is None and res.usa_referencia and res.referencia_na != "terreno" and p.prof_na is not None and p.cota_boca is not None and p.carga_lida is None:
        res.avisar("sem_referencia", _("{nome}: falta a cota do topo do tubo, que os outros poços têm. Carga hidráulica não calculada: com a cota do terreno, este poço ficaria em outra referência.", nome=p.nome))
        p.notas.append(_("sem a cota do topo do tubo"))
        return
    if p.prof_na is not None and p.prof_na < 0:
        res.avisar("na_negativo", _("{nome}: profundidade do NA negativa ({valor} m). Só vale em poço jorrante, com a água acima da boca. Carga hidráulica não calculada: se for só o sinal, corrija para positivo.", nome=p.nome, valor=fmt(p.prof_na)))
        p.notas.append(_("NA negativo"))
        return
    # A leitura pelo topo do tubo inclui o trecho de tubo acima do terreno; sem as duas cotas, dou 1,5 m de folga.
    acima = 0.0 if p.cota_ref is None or res.referencia_na == "terreno" else 1.5 if p.cota_boca is None else max(0.0, p.cota_ref - p.cota_boca)
    if p.prof_na is not None and p.prof_total and p.prof_na > p.prof_total + acima + 0.005:
        res.avisar("na_fundo", _("{nome}: o NA ({na} m) está mais fundo que o furo ({total} m). Um dos dois está errado: carga hidráulica não calculada.", nome=p.nome, na=fmt(p.prof_na), total=fmt(p.prof_total)))
        p.notas.append(_("NA abaixo do fundo do furo"))
        return
    if p.prof_na == 0 and cota:
        res.avisar("na_zero", _("{nome}: a profundidade do NA é 0,00. Só vale com a água na boca do poço. Se o campo não foi preenchido, apague o zero.", nome=p.nome))
        p.notas.append(_("NA 0,00: conferir"))
    if cota == 0 and not res.cota_zero_vale:
        if p.prof_na is not None or p.carga_lida is not None:
            res.avisar("cota_zero", _("{nome}: a cota é 0,00, que costuma ser campo não preenchido. Carga hidráulica não calculada. Se a cota é zero de verdade, marque \"Cota 0,00 é valor medido\" e rode de novo.", nome=p.nome))
        p.notas.append(_("cota 0,00: conferir"))
        return
    if p.carga_lida is not None and p.cota_boca and (p.carga_lida > p.cota_boca + 5 or (p.carga_lida == 0 and abs(p.cota_boca) > 5)):
        res.avisar("carga_estranha", _("{nome}: a carga do arquivo ({carga} m) não combina com a cota do terreno ({cota} m). Confira.", nome=p.nome, carga=fmt(p.carga_lida), cota=fmt(p.cota_boca)))
        p.notas.append(_("conferir {coluna}", coluna=_("carga")))
    if cota is not None and p.prof_na is not None:
        p.carga = hidraulica.carga_hidraulica(cota, p.prof_na)
        if p.carga_lida is not None and abs(p.carga_lida - p.carga) > 0.011:
            res.avisar("carga_difere", _("{nome}: a carga do arquivo ({lida} m) é diferente da cota menos o NA ({conta} m). Usei a do arquivo; pode haver correção, como a de fase livre.", nome=p.nome, lida=fmt(p.carga_lida, 3), conta=fmt(p.carga, 3)))
            p.carga = p.carga_lida
    elif p.carga_lida is not None:
        p.carga = p.carga_lida
    elif p.prof_na is not None:
        res.avisar("sem_cota" if "sem_coluna_cota" not in res._avisos else "calado", _("Poço {nome}: tem profundidade do NA mas não tem cota da boca (sem nivelamento). Carga hidráulica não calculada.", nome=p.nome))
        p.notas.append(_("sem cota"))
    elif p.seco:
        p.notas.append(_("seco"))
    elif cota is not None:
        res.avisar("sem_na" if "sem_coluna_na" not in res._avisos else "calado", _("Poço {nome}: tem cota da boca mas não tem profundidade do NA. Carga hidráulica não calculada.", nome=p.nome))
        p.notas.append(_("sem NA"))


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
    try:
        res.epsg = utm.epsg_sirgas2000_utm(fuso, hem)
    except ValueError:
        raise ErroCsv(_("Não há código EPSG de SIRGAS 2000 / UTM para o fuso {zona}. O plugin cria a camada nos fusos 18S a 25S e 18N a 22N. Para outra região, abra o arquivo em Camada > Adicionar camada > Texto delimitado e use o Mapa potenciométrico nela.", zona=zona)) from None
    if len(contagem) > 1:
        partes = ", ".join(_("{zona}: {n} ponto(s)", zona=z, n=c) for z, c in sorted(contagem.items(), key=lambda it: (-it[1], primeira[it[0]])))
        res.avisar("fusos", _("O arquivo mistura fusos ({partes}). Reprojetei tudo para o fuso da maioria, {zona}. Pontos longe do meridiano central do fuso perdem um pouco de precisão métrica.", partes=partes, zona=zona))
        for p in pocos:
            if p.zona != zona:
                lat, lon = utm.utm_para_latlon(p.e, p.n, p.fuso, p.hemisferio)
                novo = utm.latlon_para_utm(lat, lon, fuso, hem)
                p.fuso_original = p.zona
                p.notas.append(_("reprojetado do fuso {zona}", zona=p.zona))
                p.e, p.n, p.fuso, p.hemisferio = novo["e"], novo["n"], fuso, hem
    res.fuso, res.hemisferio = fuso, hem

    res.usa_referencia = any(p.cota_ref is not None for p in pocos)
    for p in pocos:
        _calcular_carga(res, p)

    _na_como_cota(res)
    _cota_como_na(res)
    _na_estranho(res)
    _repetidos(res)
    _mudou_de_lugar(res)
    _longe(res)
    _cota_estranha(res)

    if res.formato == "estrato_pontos":
        if any(p.prof_na is not None for p in pocos):
            res.avisar("estrato_na", _("Arquivo do Mapa dos Pontos do Estrato: a data é a do furo, não a da medição da água, e o N.A. pode ser inicial ou final. Não trate estes níveis como uma campanha: para mapa de fluxo, use medidas do mesmo dia em poços estabilizados."))
        return res
    _campanhas(res)
    return res


def _repetidos(res):
    """O mesmo nome na mesma data (ou os dois sem data) e nomes diferentes no mesmo lugar."""
    vistos, lugares = {}, {}
    for p in res.pocos:
        vistos.setdefault((p.nome.strip().lower(), p.data), []).append(p)
        lugares.setdefault((round(p.e, 2), round(p.n, 2)), []).append(p)
    for (_nome, dia), grupo in vistos.items():
        if len(grupo) > 1:
            linhas = ", ".join(str(g.linha) for g in grupo)
            quando = _("em {data}", data=dia_escrito(dia)) if dia else _("sem data")
            res.avisar("repetido", _("Poço repetido: {nome} aparece {n} vezes {quando} (linhas {linhas}).", nome=grupo[0].nome, n=len(grupo), quando=quando, linhas=linhas))
            for g in grupo:
                g.notas.append(_("nome repetido"))
    for nome in {n for n, dia in vistos if dia is None} & {n for n, dia in vistos if dia}:
        grupo = vistos[(nome, None)]
        res.avisar("repetido", _("Poço repetido: {nome} tem linha com data e linha sem data (linha {linha}).", nome=grupo[0].nome, linha=grupo[0].linha))
    for grupo in lugares.values():
        nomes = list(dict.fromkeys(g.nome.strip() for g in grupo))
        if len({x.lower() for x in nomes}) > 1:
            res.avisar("mesmo_lugar", _("Mesma coordenada em pontos diferentes: {nomes}. Confira se não é cópia de linha.", nomes=", ".join(nomes[:6])))


def _mudou_de_lugar(res):
    """O mesmo poço, em datas diferentes, tem que ter a mesma cota e o mesmo lugar."""
    por_nome = {}
    for p in res.pocos:
        por_nome.setdefault(p.nome.strip().lower(), []).append(p)
    for grupo in por_nome.values():
        if len(grupo) < 2:
            continue
        for campo_, rotulo in (("cota_ref", _("cota do topo do tubo")), ("cota_boca", _("cota da boca"))):
            valores = [getattr(p, campo_) for p in grupo if getattr(p, campo_) is not None]
            if valores and max(valores) - min(valores) > 0.005:
                res.avisar("cota_mudou", _("{nome}: a {o_que} muda de {a} para {b} m entre as linhas do arquivo. Confira qual vale: a carga muda junto.", nome=grupo[0].nome, o_que=rotulo, a=fmt(min(valores), 3), b=fmt(max(valores), 3)))
                for p in grupo:
                    p.notas.append(_("cota diferente entre as linhas"))
        afastamento = max(math.dist((grupo[0].e, grupo[0].n), (p.e, p.n)) for p in grupo)
        if afastamento > 1:
            res.avisar("lugar_mudou", _("{nome}: a posição muda {d} m entre as linhas do arquivo. Confira a coordenada.", nome=grupo[0].nome, d=fmt(afastamento, 1)))
            for p in grupo:
                p.notas.append(_("posição diferente entre as linhas"))


def _na_como_cota(res):
    """NA quase igual à cota em quase todos os poços: a coluna deve trazer a cota da água, e a conta sairia ao contrário."""
    titulo = next((t for r, t in res.colunas if r == _("profundidade do NA")), "")
    if not titulo or not NA_AMBIGUO.match(_normalizar(titulo)):
        return
    pares = [(p, _cota_da_conta(res, p)) for p in res.pocos if p.carga is not None and p.carga_lida is None and p.prof_na]
    parecidos = [p for p, cota in pares if cota and p.prof_na > 10 and 0 <= cota - p.prof_na < 0.15 * cota and not (p.prof_total and p.prof_na <= p.prof_total)]
    if len(pares) >= 2 and len(parecidos) >= 0.8 * len(pares):
        for p in parecidos:
            p.carga = None
            p.notas.append(_("NA parece ser cota, e não profundidade"))
        res.avisar("na_cota", _("A coluna \"{coluna}\" parece ter a cota da água, e não a profundidade: os valores são quase iguais à cota do terreno. Carga hidráulica não calculada. Se é a cota da água, chame a coluna de \"cota do NA\"; se é mesmo a profundidade, chame de \"profundidade do NA\".", coluna=titulo))


def _cota_como_na(res):
    """O contrário: a coluna se chama "cota do NA", mas os valores são de profundidade."""
    titulo = next((t for r, t in res.colunas if r == _("carga")), "")
    nome = _normalizar(titulo)
    if not re.match(r"(cota|elev|altitud|altura)", nome) or DATUM_VERTICAL.search(nome):
        return
    pares = [(p, _cota_da_conta(res, p)) for p in res.pocos if p.carga is not None and p.carga_lida is not None and p.prof_na is None]
    pares = [(p, cota) for p, cota in pares if cota]
    # Com a profundidade do furo, a água não pode estar abaixo do fundo; sem ela, desconfio da carga muito menor que a cota.
    baixos = [p for p, cota in pares if p.carga_lida >= 0 and (cota - p.carga_lida > p.prof_total + 1 if p.prof_total else cota > 15 and p.carga_lida < 0.3 * cota)]
    if baixos and len(baixos) >= 0.8 * len(pares):
        for p in baixos:
            p.carga = None
            p.notas.append(_("cota do NA parece ser profundidade"))
        res.avisar("na_cota", _("A coluna \"{coluna}\" parece ter a profundidade da água, e não a cota: os valores são muito menores que a cota do terreno. Carga hidráulica não calculada. Se é a profundidade, chame a coluna de \"profundidade do NA\"; se é mesmo a cota da água, chame de \"carga hidráulica\".", coluna=titulo))


def _na_estranho(res):
    """27,0 no lugar de 2,70."""
    com_na = [(p, p.prof_na if p.prof_na is not None else (_cota_da_conta(res, p) or 0) - p.carga) for p in res.pocos if p.carga is not None]
    com_na = [(p, prof) for p, prof in com_na if prof > 0]
    if len(com_na) < 3:
        return
    meio = statistics.median(prof for _p, prof in com_na)
    for p, prof in com_na:
        if prof > 5 * meio and prof - meio > 10:
            res.avisar("na_fora", _("{nome}: o NA ({valor} m) está muito mais fundo que o dos outros (perto de {meio} m). Confira a vírgula.", nome=p.nome, valor=fmt(prof), meio=fmt(meio, 1)))
            p.notas.append(_("NA muito diferente dos outros"))


def distantes(pontos):
    """[(posição na lista, distância em m)] dos pontos a mais de 5 km e 20 vezes mais longe do centro que o comum."""
    if len(pontos) < 4:
        return []
    centro = statistics.median(p[0] for p in pontos), statistics.median(p[1] for p in pontos)
    distancias = [math.dist(centro, p[:2]) for p in pontos]
    comum = statistics.median(distancias)
    return [(i, d) for i, d in enumerate(distancias) if d > 5000 and d > 20 * comum]


def _longe(res):
    """Quase sempre é erro de digitação na coordenada ou no fuso."""
    for i, d in distantes([(p.e, p.n) for p in res.pocos]):
        p = res.pocos[i]
        res.avisar("longe", _("{nome}: fica a {d} km dos outros pontos. Confira a coordenada e o fuso.", nome=p.nome, d=fmt(d / 1000, 1)))
        p.notas.append(_("longe dos outros pontos"))


def _cota_estranha(res):
    """Cota muito fora das outras (9,96 no lugar de 99,60)."""
    for campo_ in ("cota_ref", "cota_boca"):
        com_cota = [p for p in res.pocos if getattr(p, campo_)]
        if len(com_cota) < 4:
            continue
        meio = statistics.median(getattr(p, campo_) for p in com_cota)
        desvio = statistics.median(abs(getattr(p, campo_) - meio) for p in com_cota)
        for p in com_cota:
            valor = getattr(p, campo_)
            if abs(valor - meio) > max(20.0, 15 * desvio):
                res.avisar("cota_fora", _("{nome}: a cota ({valor} m) está muito longe das outras (perto de {meio} m). Confira a vírgula.", nome=p.nome, valor=fmt(valor), meio=fmt(meio, 0)))
                p.notas.append(_("cota muito diferente das outras"))


def _campanhas(res):
    """Datas diferentes entre os poços com NA."""
    base = [p for p in res.pocos if p.prof_na is not None or p.carga is not None]
    datas = sorted({p.data for p in base if p.data})
    if len(datas) > 1:
        lista = ", ".join(dia_escrito(d) for d in datas[:6]) + ("..." if len(datas) > 6 else "")
        res.avisar("campanhas", _("Campanhas misturadas: as medidas de NA têm {n} datas diferentes ({lista}). O gradiente e o mapa potenciométrico só fazem sentido com poços medidos na mesma campanha: filtre por data antes de calcular.", n=len(datas), lista=lista))
    sem_data = [p for p in base if not p.data]
    if datas and sem_data:
        res.avisar("sem_data", _("{n} poço(s) com NA sem data, ao lado de poços com data: não dá para saber se são da mesma campanha.", n=len(sem_data)))


def carregar(texto: str, separador: Optional[str] = None, fuso_padrao: Optional[str] = None, cota_zero_vale: bool = False) -> Resultado:
    """Atalho: lê e prepara."""
    return preparar(ler_pocos(texto, separador, fuso_padrao, cota_zero_vale))
