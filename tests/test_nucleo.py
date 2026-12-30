import sys
from datetime import date
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from estrato_furos.nucleo import csv_pocos, fluxo, hidraulica, utm  # noqa: E402

CSV_BOM = (RAIZ / "estrato_furos" / "exemplos" / "pocos-ficticios.csv").read_text(encoding="utf-8")


def test_csv_exemplo_ponto_e_virgula_e_virgula_decimal():
    r = csv_pocos.carregar(CSV_BOM)
    assert [p.nome for p in r.pocos] == ["PM-01", "PM-02", "PM-03", "PM-04"]
    assert (r.fuso, r.hemisferio, r.epsg) == (22, "S", 31982)
    assert r.pocos[0].e == pytest.approx(741816.18)
    assert [round(p.carga, 2) for p in r.pocos] == [97.5, 97.0, 97.0, 97.0]
    assert r.pocos[0].data == date(2026, 11, 12)
    assert r.avisos == []


def test_csv_virgula_com_ponto_decimal():
    texto = "nome,E,N,fuso,hemisferio,cota_boca,prof_na,data\nPM-01,741816.18,6944710.16,22,S,100.5,2.5,2026-11-12\n"
    p = csv_pocos.carregar(texto).pocos[0]
    assert (p.e, p.n, p.cota_boca, p.prof_na, p.carga) == (741816.18, 6944710.16, 100.5, 2.5, 98.0)
    assert p.data == date(2026, 11, 12)


def test_csv_colunas_opcionais_e_apelidos():
    texto = "Poço;Leste;Norte;Zona\nA;741816,18;6944710,16;22S\n"
    r = csv_pocos.carregar(texto)
    assert r.pocos[0].hemisferio == "S" and r.pocos[0].carga is None
    assert r.avisos == []  # o hemisfério veio junto com o fuso, não é suposição


def test_csv_sem_hemisferio_assume_sul_e_avisa():
    r = csv_pocos.carregar("nome;E;N;fuso\nA;741816,18;6944710,16;22\n")
    assert r.pocos[0].hemisferio == "S"
    assert any("hemisfério" in a for a in r.avisos)


def test_csv_cp1252_e_bom():
    dados = "nome;E;N;fuso;hemisfério\nPoço;741816,18;6944710,16;22;S\n".encode("cp1252")
    assert csv_pocos.carregar(csv_pocos.decodificar(dados)).pocos[0].nome == "Poço"
    dados = b"\xef\xbb\xbf" + "nome;E;N;fuso;hemisf\nB;741816,18;6944710,16;22;S\n".encode("utf-8")
    assert csv_pocos.carregar(csv_pocos.decodificar(dados)).pocos[0].nome == "B"


def test_numero():
    f = csv_pocos.numero
    assert f("1.234,56") == 1234.56 and f("1,234.5") == 1234.5 and f("97,5") == 97.5
    assert f("741816.18") == 741816.18 and f(" ") is None and f("-2,5") == -2.5
    with pytest.raises(ValueError):
        f("abc")


def test_linha_invalida_e_pulada_com_aviso():
    texto = "nome;E;N;fuso;hemisferio\nA;741816,18;6944710,16;22;S\nB;abc;6944710,16;22;S\nC;50;6944710,16;22;S\n"
    r = csv_pocos.carregar(texto)
    assert [p.nome for p in r.pocos] == ["A"]
    assert sum("Linha" in a and "ignorada" in a for a in r.avisos) == 2


def test_erros_de_estrutura():
    with pytest.raises(csv_pocos.ErroCsv):
        csv_pocos.carregar("")
    with pytest.raises(csv_pocos.ErroCsv, match="obrigat"):
        csv_pocos.carregar("nome;E;N\nA;1;2\n")
    with pytest.raises(csv_pocos.ErroCsv, match="Nenhuma linha válida"):
        csv_pocos.carregar("nome;E;N;fuso\nA;abc;1;22\n")


def test_avisos_cota_ausente():
    texto = "nome;E;N;fuso;hemisferio;cota_boca;prof_na\nA;741816,18;6944710,16;22;S;;2,5\nB;741916,18;6944710,16;22;S;100;\n"
    r = csv_pocos.carregar(texto)
    assert all(p.carga is None for p in r.pocos)
    assert any("A" in a and "sem nivelamento" in a for a in r.avisos)
    assert any("B" in a and "profundidade do NA" in a for a in r.avisos)


def test_avisos_campanhas_misturadas():
    texto = (
        "nome;E;N;fuso;hemisferio;cota_boca;prof_na;data\n"
        "A;741816,18;6944710,16;22;S;100;2;01/10/2026\n"
        "B;741916,18;6944710,16;22;S;100;2;12/11/2026\n"
        "C;741916,18;6944810,16;22;S;100;2;\n"
    )
    r = csv_pocos.carregar(texto)
    assert any("Campanhas misturadas" in a for a in r.avisos)
    assert any("sem data" in a for a in r.avisos)


def test_avisos_pocos_repetidos():
    texto = (
        "nome;E;N;fuso;hemisferio;data\n"
        "PM-01;741816,18;6944710,16;22;S;12/11/2026\n"
        "PM-01;741816,18;6944710,16;22;S;12/11/2026\n"
        "PM-02;741916,18;6944710,16;22;S;12/11/2026\n"
        "PM-02;741916,18;6944710,16;22;S;13/11/2026\n"  # outra data: é outra campanha, não repetição
    )
    r = csv_pocos.carregar(texto)
    repetidos = [a for a in r.avisos if "repetido" in a]
    assert len(repetidos) == 1 and "PM-01" in repetidos[0]


def test_fusos_misturados_reprojeta_para_maioria():
    # Mesmo ponto físico: dois poços no fuso 22, um escrito no fuso 23 (a mesma localização).
    lat, lon = -27.6, -48.55
    no23 = utm.latlon_para_utm(lat, lon, 23, "S")
    texto = (
        "nome;E;N;fuso;hemisferio\n"
        "A;741816,18;6944710,16;22;S\n"
        "B;741916,18;6944710,16;22;S\n"
        f"C;{no23['e']:.3f};{no23['n']:.3f};23;S\n".replace(".", ",")
    )
    r = csv_pocos.carregar(texto)
    assert (r.fuso, r.hemisferio, r.epsg) == (22, "S", 31982)
    c = r.pocos[2]
    assert c.fuso_original == "23S" and c.fuso == 22
    assert c.e == pytest.approx(741816.18, abs=0.01) and c.n == pytest.approx(6944710.16, abs=0.01)
    assert any("mistura fusos" in a for a in r.avisos)


def test_fuso_fora_do_epsg_do_sirgas():
    with pytest.raises(csv_pocos.ErroCsv, match="EPSG"):
        csv_pocos.carregar("nome;E;N;fuso;hemisferio\nA;500000;5000000;30;S\n")


def test_dica_de_hemisferio_trocado():
    r = csv_pocos.carregar("nome;E;N;fuso;hemisferio\nA;741816,18;6944710,16;22;N\n")
    assert any("muito alto" in a for a in r.avisos)


def test_seta_aponta_no_azimute():
    pts = [(0, 0), (100, 0), (0, 100)]
    v = fluxo.seta_do_fluxo(pts, 90.0, comprimento=50)
    cx, cy = 100 / 3, 100 / 3
    assert v[0] == pytest.approx((cx, cy)) and v[1] == pytest.approx((cx + 50, cy))
    assert v[3] == v[1] and len(v) == 5
    # Comprimento padrão: metade do maior lado (a hipotenusa, 141,4 m).
    padrao = fluxo.seta_do_fluxo(pts, 0.0)
    assert padrao[1][1] - padrao[0][1] == pytest.approx(141.42 / 2, abs=0.01)


def test_gradiente_do_exemplo():
    r = csv_pocos.carregar(CSV_BOM)
    tres = [(p.e, p.n, p.carga) for p in r.pocos[:3]]
    g = hidraulica.gradiente_tres_pocos(tres)
    assert g["gradiente"] == pytest.approx(0.0070710678, rel=1e-6)
    assert g["azimute"] == pytest.approx(45.0, abs=1e-6) and g["cardeal"] == "Nordeste"


def test_nucleo_igual_a_biblioteca():
    """As cópias vendorizadas de utm e hidraulica têm o mesmo código da biblioteca geotecnia-br (quando o monorepo está à mão)."""
    lib = RAIZ.parent / "geotecnia-br" / "python" / "geotecnia_br"
    if not lib.exists():
        pytest.skip("biblioteca geotecnia-br não está ao lado do plugin")
    for nome in ("utm", "hidraulica"):
        copia = (RAIZ / "estrato_furos" / "nucleo" / f"{nome}.py").read_text(encoding="utf-8")
        original = (lib / f"{nome}.py").read_text(encoding="utf-8")
        assert copia.endswith(original), f"{nome}.py está diferente da biblioteca: rode scripts/sincronizar_nucleo.py"
