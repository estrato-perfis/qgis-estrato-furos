import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estrato_furos.nucleo import dxf, secao  # noqa: E402


def test_projecao_conta_a_mao():
    linha = [(0, 0), (100, 0), (100, 100)]  # anda para leste e vira para norte
    a = secao.projetar((30, 12), linha)
    assert (a["distancia"], a["afastamento"], a["lado"], a["na_ponta"]) == (30, 12, "E", False)
    b = secao.projetar((104, 60), linha)
    assert (b["distancia"], b["afastamento"], b["lado"]) == (160, 4, "D")
    c = secao.projetar((-3, 4), linha)
    assert (c["distancia"], c["afastamento"], c["na_ponta"]) == (0, 5, True)
    d = secao.projetar((100, 100), linha)
    assert (d["distancia"], d["lado"], d["na_ponta"]) == (200, "", False)
    assert secao.comprimento(linha) == 200
    with pytest.raises(ValueError):
        secao.projetar((0, 0), [(1, 1), (1, 1)])


def pares(dados):
    linhas = dados.decode("cp1252").split("\r\n")
    assert linhas[-1] == "" and len(linhas) % 2 == 1
    return [(int(linhas[i]), linhas[i + 1]) for i in range(0, len(linhas) - 1, 2)]


def test_dxf_estrutura_e_textos():
    d = dxf.Dxf()
    c = d.camada("Isolinhas de carga (m)", 5)
    assert c == "ISOLINHAS_DE_CARGA_M"
    d.texto(c, 741816.18, 6944710.16, 2.5, "Poço nº 1 ≥ 3\nx")
    d.polilinha(c, [(0, 0), (10, 0), (10, 10), (0, 0)], z=97.5)
    d.ponto(c, 1, 2, 3)
    p = pares(d.bytes())
    assert p[0] == (0, "SECTION") and p[-1] == (0, "EOF")
    assert sum(v == "SECTION" for k, v in p if k == 0) == sum(v == "ENDSEC" for k, v in p if k == 0) == 4
    assert (1, "Poço nº 1 \\U+2265 3 x") in p
    assert (10, "741816.1800") in p and (20, "6944710.1600") in p
    assert [v for k, v in p if k == 0].count("VERTEX") == 3  # fechada: o último vértice não se repete
    assert (2, c) in p
