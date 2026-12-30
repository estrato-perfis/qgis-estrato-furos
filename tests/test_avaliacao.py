"""Um teste para cada leitura perigosa que a avaliação às cegas encontrou. Dados fictícios."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estrato_furos.nucleo import csv_pocos as c, desenho, dxf, i18n  # noqa: E402

BASE = [("PM-01", 333010, 7395420, 100.5, 2.5), ("PM-02", 333110, 7395430, 100.2, 2.8), ("PM-03", 333210, 7395410, 99.8, 3.0),
        ("PM-04", 333020, 7395310, 100.0, 2.6), ("PM-05", 333120, 7395300, 99.6, 2.7), ("PM-06", 333220, 7395320, 99.0, 2.9)]


def br(v):
    return f"{v:.2f}".replace(".", ",")


def tabela(cabecalho, extra=lambda i, p: "", cota=lambda i, p: br(p[3]), na=lambda i, p: br(p[4]), data=lambda i, p: "14/09/2026", nome=lambda i, p: p[0]):
    return cabecalho + "\n" + "\n".join(f"{nome(i, p)};{p[1]};{p[2]};23S;{cota(i, p)};{na(i, p)};{data(i, p)};{extra(i, p)}" for i, p in enumerate(BASE)) + "\n"


def tem(r, *trechos):
    return any(all(t in a for t in trechos) for a in r.avisos)


def cargas(r):
    return [p.carga for p in r.pocos]


def test_topo_do_tubo_faltando_em_um_poco():
    r = c.carregar(tabela("poço;E;N;fuso;cota do terreno;NA;data;cota do topo do tubo", lambda i, p: "-" if i == 3 else br(p[3] + 0.8)))
    assert cargas(r)[3] is None and tem(r, "PM-04", "topo do tubo") and r.pocos[3].notas and cargas(r)[0] == pytest.approx(98.8)


@pytest.mark.parametrize("coluna, valor", [("Espessura de fase livre (m)", "1,20"), ("Prof. do óleo (m)", "2,10"), ("Fase livre", "sim"), ("LNAPL thickness", "0,3")])
def test_fase_livre_nao_passa_calada(coluna, valor):
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;" + coluna, lambda i, p: valor if i == 4 else "0,00" if valor[0].isdigit() else "não"))
    assert [k is None for k in cargas(r)] == [False] * 4 + [True, False] and tem(r, "PM-05", "fase livre")
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;carga corrigida;" + coluna, lambda i, p: "97,5;" + valor))
    assert cargas(r) == [97.5] * 6 and not tem(r, "fase livre registrada")


def test_datum_antigo():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;Datum", lambda i, p: "SAD69" if i < 3 else "SIRGAS 2000"))
    assert tem(r, "PM-01", "SAD69") and not tem(r, "PM-04", "SIRGAS 2000, e") and "SAD69" in r.pocos[0].notas[0]
    r = c.carregar("Datum: SAD 69 - Fuso 23S\n" + tabela("poço;E;N;fuso;cota;NA;data;"))
    assert tem(r, "outro sistema de referência")
    assert not tem(c.carregar("Datum: SIRGAS 2000\n" + tabela("poço;E;N;fuso;cota;NA;data;")), "sistema de referência")


def test_cota_da_agua_na_coluna_ambigua():
    na = lambda i, p: br(p[3] - p[4])  # noqa: E731
    r = c.carregar(tabela("poço;E;N;fuso;cota;Nível d'água (m);data;", na=na))
    assert cargas(r) == [None] * 6 and tem(r, "parece ter a cota da água")
    r = c.carregar(tabela("poço;E;N;fuso;cota;Cota do NA (m);data;", na=na))
    assert cargas(r)[0] == pytest.approx(98.0) and not tem(r, "parece ter")
    # Nível mesmo profundo, com o nome dizendo que é profundidade ou com o furo mais fundo: vale.
    assert cargas(c.carregar(tabela("poço;E;N;fuso;cota;Profundidade do NA (m);data;", na=na)))[0] == pytest.approx(2.5)
    assert cargas(c.carregar(tabela("poço;E;N;fuso;cota;NA (m);data;Profundidade", lambda i, p: "120", na=na)))[0] == pytest.approx(2.5)


def test_varias_colunas_de_na():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA (m);data;NA (m)", lambda i, p: "9,9"))
    assert tem(r, "mais de uma coluna", "(coluna 6)", "(coluna 8)") and cargas(r) == [None] * 6  # nada diz qual vale
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA 10/03/2026 (m);data;NA 10/06/2026 (m)", lambda i, p: "9,9"))
    assert tem(r, "uma coluna de NA para cada campanha") and cargas(r) == [None] * 6


@pytest.mark.parametrize("nome", ["Profundidade do poço (m)", "Prof. do poço (m)", "Profundidade do furo (m)", "Profundidade perfurada (m)", "Prof. atingida (m)", "Metragem", "Well depth (m)"])
def test_profundidade_com_outros_nomes(nome):
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;" + nome, lambda i, p: "2,00" if i == 0 else "8,00"))
    assert r.pocos[1].prof_total == 8 and cargas(r)[0] is None and tem(r, "PM-01", "mais fundo")


@pytest.mark.parametrize("nome, chave", [("Cota do furo", "cota_boca"), ("Cota de boca", "cota_boca"), ("Surface elevation", "cota_boca"), ("Altitud (m)", "cota_boca"),
                                         ("NA final", "prof_na"), ("NA inicial", "prof_na"), ("NA (24h)", "prof_na"), ("N.A. após 24h (m)", "prof_na"), ("NE (m)", "prof_na"),
                                         ("Nivel freático", "prof_na"), ("Static water level", "prof_na"), ("Depth to groundwater", "prof_na"), ("Groundwater elevation", "carga"),
                                         ("Cota do lençol freático", "carga"), ("Nº do furo", "nome"), ("Sondagem nº", "nome"), ("Coordenada Este (m)", "e"), ("Coordenadas N", "n"), ("Longitude (X)", "longitude")])
def test_jeitos_de_escrever_a_coluna(nome, chave):
    curto = c._sem_unidade(c._normalizar(nome))
    assert curto in c.ALIASES[chave] or c._jeito(curto) == chave


@pytest.mark.parametrize("nome", ["Benzeno (µg/L)", "Cota do fundo", "Observação", "Cliente", "NSPT", "Cota do topo rochoso", "Endereço", "Latão", "Cota final", "Cota do impenetrável", "Cota de arrasamento", "Cota de projeto",
                                  "Depth of water sample", "Water elevation date", "Elevation accuracy (m)", "Profundidade da bomba", "Prof. do filtro no poço", "Nível dinâmico", "Cota da base do filtro", "Cota corrigida"])
def test_colunas_que_nao_sao_da_conta(nome):
    assert c._jeito(c._sem_unidade(c._normalizar(nome))) is None


def test_na_final_vem_antes_do_inicial_e_o_registro_conta():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA inicial;data;NA final", lambda i, p: "1,00"))
    assert cargas(r)[0] == pytest.approx(99.5) and tem(r, "NA inicial", "NA final") and ("profundidade do NA", "NA final") in r.colunas


def test_cabecalho_em_duas_linhas():
    r = c.carregar("Furo;Coordenadas;;Fuso;Cota\n;E;N;;(m)\nSP-1;741816,18;6944710,16;22S;10,2\n")
    assert r.pocos[0].e == 741816.18 and r.pocos[0].cota_boca == 10.2


def test_poco_que_muda_de_cota_ou_de_lugar():
    cab, linhas = "poço;E;N;fuso;cota;NA;data", ["PM-01;333010;7395420;23S;100,50;2,5;10/03/2026", "PM-02;333110;7395420;23S;100,50;2,5;10/03/2026"]
    r = c.carregar("\n".join([cab, *linhas, "PM-01;333010;7395420;23S;101,50;2,5;10/06/2026", "PM-02;333160;7395420;23S;100,50;2,5;10/06/2026"]))
    assert tem(r, "PM-01", "muda de 100,500 para 101,500") and tem(r, "PM-02", "50,0 m") and not tem(r, "PM-02", "cota da boca")


def test_na_zero_cota_digitada_errada_e_celula_mesclada():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;", na=lambda i, p: "0,00" if i == 1 else br(p[4]), cota=lambda i, p: "9,96" if i == 4 else br(p[3]), nome=lambda i, p: "" if i == 5 else p[0]))
    assert tem(r, "PM-02", "0,00") and tem(r, "PM-05", "muito longe das outras") and tem(r, "mesclada")


def test_data_do_excel_por_dentro():
    assert c.data("46279") == date(2026, 9, 14)
    with pytest.raises(ValueError):
        c.data("12345678")


def test_numero_de_planilha_nao_e_milhar():
    linhas = [["poço", "E", "N", "fuso", "cota", "NA"]] + [[p[0], c.Medida(p[1]), c.Medida(p[2]), "23S", c.Medida("100.123"), "2,50"] for p in BASE]
    r = c.preparar(c.ler_linhas(linhas))
    assert r.pocos[0].cota_boca == 100.123 and r.avisos == []


# ---- inglês e espanhol ----
@pytest.fixture
def ingles():
    i18n.definir_idioma("en")
    yield
    i18n.definir_idioma("pt")


CAB_EN = "Well ID,Easting,Northing,Zone,TOC elevation,Depth to water,Date\n"


def em_ingles(*linhas):
    return CAB_EN + "\n".join(f"MW-{i},{500000 + 40 * i}.5,{7000000 + 30 * (i % 3)}.5,22S,{cota},{na},{dia}" for i, (cota, na, dia) in enumerate(linhas))


def test_data_americana(ingles):
    # Uma linha prova que o mês vem na frente: vale para todas.
    r = c.carregar(em_ingles((105.1, 3.1, "03/10/2026"), (105.2, 3.2, "03/13/2026")))
    assert [p.data for p in r.pocos] == [date(2026, 3, 10), date(2026, 3, 13)] and tem(r, "month first")
    # Nada prova: lê o dia na frente e mostra como leu.
    r = c.carregar(em_ingles((105.1, 3.1, "03/10/2026"), (105.2, 3.2, "03/10/2026")))
    assert r.pocos[0].data == date(2026, 10, 3) and tem(r, "2026-10-03")
    # Os dois jeitos no mesmo arquivo: a data em dúvida não entra.
    r = c.carregar(em_ingles((105.1, 3.1, "03/10/2026"), (105.2, 3.2, "03/13/2026"), (105.2, 3.2, "13/03/2026")))
    assert [p.data for p in r.pocos] == [None, date(2026, 3, 13), date(2026, 3, 13)]
    assert not tem(c.carregar(em_ingles((105.1, 3.1, "2026-03-10"))), "could mean")


def test_milhar_em_ingles(ingles):
    r = c.carregar(em_ingles(('"1,105.50"', 3.1, "2026-03-13"), ('"1,105"', 3.2, "2026-03-13")))
    assert [p.cota_ref for p in r.pocos] == [1105.5, 1105.0] and tem(r, "1,105", "1105.000")


def test_milhar_sem_prova_nao_vira_carga():
    r = c.carregar("pozo;este;norte;huso;cota;nivel de agua\nA;500000;7000000;21S;2.350;3\nB;500100;7000000;21S;2.340;4\n")
    assert cargas(r) == [None, None] and tem(r, "2.350", "2350")
    # Três casas decimais, com prova na coordenada: é decimal mesmo.
    r = c.carregar("furo;E;N;fuso;cota;NA\nA;333110,123;7394200,456;23S;742,105;3\n")
    assert r.pocos[0].cota_boca == 742.105 and r.avisos == []


def test_pes(ingles):
    r = c.carregar("Well,Easting,Northing,Zone,Elevation (ft),Depth to water (ft)\nA,500000.5,7000000.5,22S,100.0,10.0\n")
    assert cargas(r) == [pytest.approx(27.432)] and tem(r, "feet to metres")


def test_latitude_sem_sinal_e_trocada():
    r = c.carregar("furo;latitude;longitude\nA;23°33'12,5\";46°38'10,2\"\nB;-46,63;-23,55\n")
    assert r.epsg == 31983 and all(p.n == pytest.approx(7394000, abs=3000) for p in r.pocos)
    assert tem(r, "A", "sul") and tem(r, "B", "trocadas") and all(p.notas for p in r.pocos)


def test_fora_da_area_diz_o_que_fazer(ingles):
    with pytest.raises(c.ErroCsv, match="Delimited Text"):
        c.carregar("well,easting,northing,zone\nA,500000,3300000,14N\n")
    with pytest.raises(c.ErroCsv, match="zone"):
        c.carregar("well,easting,northing\nA,500000,7300000\n")


# ---- seção e DXF ----
def test_pontas_da_secao():
    assert desenho.pontas("A-B") == ("A", "B") and desenho.pontas("Seção A-A'") == ("A", "A'") and desenho.pontas("Seção 1") == ("", "") and desenho.pontas("BR-101") == ("", "")


def test_secao_em_dxf_na_cota_certa():
    furos = [{"nome": "SP-1", "distancia": 10.0, "topo": 100.0, "prof": 8.0, "cota_na": 97.5, "afastamento": 2.0, "seco": False},
             {"nome": "SP-2", "distancia": 60.0, "topo": 98.0, "prof": 9.0, "cota_na": None, "afastamento": 1.0, "seco": True}]
    svg, exagero = desenho.secao_svg(100.0, furos, 0, "A-A'", [40.0])
    assert exagero in desenho.EXAGEROS and "(seco)" in svg and "97,50" in svg and "dobra" in svg and ">A&#x27;<" in svg
    d = dxf.Dxf()
    desenho.secao_no_dxf(d, 0.0, 100.0, furos, 1, "A-A'", 1.0, [40.0])
    texto = d.bytes().decode("cp1252")
    assert "SECAO_NA" in d.camadas and "\r\n 20\r\n97.5000\r\n" in texto and "\r\n 20\r\n92.0000\r\n" in texto and "97,50" in texto


def test_rotulos_do_dxf_nao_se_cobrem():
    pares = [(60.0 * i + dx, 0.0, 10, 4) for i in range(5) for dx in (0, 2)]
    lugares = dxf.arrumar_rotulos(pares, 2.0)
    caixas = [(a, b + 2.2 - 2 * (1.3 + 1.35 * 3), a + 14, b + 2.2) for a, b, _longe in lugares]
    for i, p in enumerate(caixas):
        assert not any(p[0] < o[2] - 1e-6 and o[0] < p[2] - 1e-6 and p[1] < o[3] - 1e-6 and o[1] < p[3] - 1e-6 for o in caixas[i + 1:])


# ---- segunda rodada ----
def uma(cabecalho, *linhas):
    return c.carregar(cabecalho + "\n" + "\n".join(linhas) + "\n")


@pytest.mark.parametrize("cota, na, esperado", [
    ("TOC Elevation (ft amsl)", "Depth to Water (ft btoc)", 90 * 0.3048), ("Elevation (ft MSL)", "DTW (ft)", 90 * 0.3048), ("Elevation (ft NAVD88)", "Depth to water (feet)", 90 * 0.3048),
    ("Elevation ftUS", "Depth to water (m)", 100 * 0.3048 - 10), ("Elevation feet above sea level", "Depth to water (ft bgs)", 90 * 0.3048),
    ("Cota (pies s.n.m.)", "Nivel de agua (pies)", 90 * 0.3048), ("Elevation (m)", "Depth to Water (cm)", 99.9), ("Cota (m)", "Nível d'água (cm)", 99.9), ("Cota (m s.n.m.)", "NA (mm)", 99.99)])
def test_unidade_em_qualquer_lugar_do_nome(cota, na, esperado):
    r = uma(f"nome;E;N;fuso;{cota};{na}", "A;500000;7000000;22S;100,0;10,0", "B;500100;7000000;22S;100,0;10,0")
    assert cargas(r) == [pytest.approx(esperado)] * 2 and (tem(r, "metros"))


def test_unidades_na_linha_de_baixo():
    r = uma("Well;Easting;Northing;Zone;Elevation;Depth to water", ";m;m;;ft;ft", "A;500000;7000000;22S;100.5;10.0")
    assert cargas(r) == [pytest.approx(90.5 * 0.3048)] and not tem(r, "ignorada")


def test_na_medido_do_terreno_ou_do_tubo():
    dados = "A;500000;7000000;22S;105,0;104,4;2,2"
    for na, esperado in (("Depth to water (m bgs)", 102.2), ("Depth to water below ground", 102.2), ("NA abaixo do terreno (m)", 102.2), ("Depth to groundwater (m)", 102.8), ("Prof. do NA a partir do topo do tubo", 102.8)):
        assert cargas(uma(f"nome;E;N;fuso;TOC elevation;Ground elevation;{na}", dados)) == [pytest.approx(esperado)], na
    r = uma("nome;E;N;fuso;Cota do terreno;Prof. do NA a partir do topo do tubo", "A;500000;7000000;22S;104,4;2,8")
    assert cargas(r) == [None] and tem(r, "A", "falta a cota do topo do tubo")
    r = uma("nome;E;N;fuso;Cota do topo do tubo;NA (m bgs)", "A;500000;7000000;22S;105,0;2,2")
    assert cargas(r) == [None] and tem(r, "falta a cota do terreno")
    r = uma("nome;E;N;fuso;Elevation;Depth to water (m btoc)", "A;500000;7000000;22S;105,0;2,2")
    assert cargas(r) == [pytest.approx(102.8)] and tem(r, "confira")


def test_cota_final_nunca_vira_boca():
    r = uma("Furo;E;N;fuso;Cota final;NA;Prof", "SP-1;500000;7000000;22S;727;3,2;15")
    assert r.pocos[0].cota_boca is None and cargas(r) == [None] and "Cota final" in r.ignoradas and tem(r, "coluna da cota")
    r = uma("Furo;E;N;fuso;Cota final;Cota inicial;NA;Prof", "SP-1;500000;7000000;22S;727;742;3,2;15")
    assert r.pocos[0].cota_boca == 742 and cargas(r) == [pytest.approx(738.8)]
    r = uma("Furo;E;N;fuso;Cota de projeto;Cota natural;NA", "SP-1;500000;7000000;22S;727;742;3,2")
    assert r.pocos[0].cota_boca == 742 and r.avisos == []


@pytest.mark.parametrize("norte", ["Coord. N", "Coordenada N (m)", "Coord. Norte UTM", "Norte"])
def test_coluna_de_item_chamada_n(norte):
    r = uma(f"N;Furo;Coord. E;{norte};fuso;Cota;NA", "1;SP-1;500000;7000000;22S;727;3", "2;SP-2;500100;7000000;22S;727;3")
    assert [p.n for p in r.pocos] == [7000000, 7000000] and r.avisos == []


def test_uma_data_digitada_errada_nao_inverte_o_arquivo():
    linhas = [f"P{i};{500000 + i * 40};7000000;22S;100;2;{dia}" for i, dia in enumerate(["10/03/2026"] * 4 + ["08/06/2026"] * 4 + ["06/13/2026"])]
    r = uma("nome;E;N;fuso;cota;NA;data", *linhas)
    assert [p.data for p in r.pocos] == [None] * 8 + [date(2026, 6, 13)] and tem(r, "06/13/2026", "As 8 datas")


def test_outra_coluna_de_data_prova_a_ordem(ingles):
    r = uma("Well,Easting,Northing,Zone,Date installed,Date", "A,500000,7000000,22S,08/22/2019,03/10/2026")
    assert r.pocos[0].data == date(2026, 3, 10) and tem(r, "08/22/2019")


@pytest.mark.parametrize("texto", ["14-jun-26", "14/jun/2026", "14 de junho de 2026", "Jun 14, 2026", "14 June 2026", "14-jun.-2026"])
def test_data_com_o_mes_escrito(texto):
    assert c.data(texto) == date(2026, 6, 14)


def test_milhar_decidido_pela_coluna_inteira():
    def pocos(cotas, e="333010", na="2.50"):
        return c.carregar("poço;E;N;fuso;cota;NA\n" + "\n".join(f"P{i};{e.replace('010', str(100 + i))};7395420;23S;{k};{na}" for i, k in enumerate(cotas)))
    litoral = ["3.105", "2.905", "2.605", "2.955", "3.055", "2.455"]
    # Uma delas passaria de 3.000 m: a coluna inteira é decimal, com qualquer sinal no resto do arquivo.
    assert [p.cota_boca for p in pocos(litoral, na="2").pocos] == [float(x) for x in litoral]
    r = pocos(litoral, e="333010,10", na="2,50")
    assert [p.cota_boca for p in r.pocos] == [float(x) for x in litoral] and None not in cargas(r)
    # Sem prova na coluna, a carga não sai.
    r = pocos(["2.905", "2.605"], e="333010,10", na="2,50")
    assert cargas(r) == [None, None] and tem(r, "2905")
    # Prova na própria coluna.
    r = pocos(["1.105", "1.098,50"], na="2,50")
    assert [p.cota_boca for p in r.pocos] == [1105, 1098.5]


def test_carga_corrigida_com_nome_longo():
    r = uma("poço;E;N;fuso;cota;NA;fase livre (m);Carga hidráulica corrigida (m)", "A;500000;7000000;22S;100;3;0,5;97,4")
    assert cargas(r) == [97.4]


def test_zona_so_com_o_hemisferio():
    r = c.carregar("furo;E;N;zona\nA;500000;7000000;Sul\n", fuso_padrao="22S")
    assert r.epsg == 31982 and r.avisos == []


def test_fora_do_brasil_avisa_uma_vez():
    r = uma("pozo;latitud;longitud", "A;-34,60;-58,40", "B;-34,61;-58,41", "C;-34,62;-58,42")
    assert sum("fora do Brasil" in a for a in r.avisos) == 1 and tem(r, "A, B, C")


def test_secao_em_dxf_com_furos_colados_nao_cobre_texto():
    furos = [{"nome": f"SP-{i}", "distancia": 3.0 * i + 5, "topo": 100.0, "prof": 10.0, "cota_na": 97.0, "afastamento": 0.0, "seco": False} for i in range(12)]
    d, textos = dxf.Dxf(), []
    original = d.texto
    d.texto = lambda camada, x, y, h, t, *a, **k: (textos.append((camada, x, y, h, t)), original(camada, x, y, h, t, *a, **k))
    desenho.secao_no_dxf(d, 200.0, 240.0, furos, 1, "Seção 1", 2.0)
    fundos = [(x - 0.45 * h * len(t), y - h / 2, x + 0.45 * h * len(t), y + h / 2) for camada, x, y, h, t in textos if camada == "SECAO_PROFUNDIDADE"]
    assert len(fundos) == 12 and not any(p[0] < o[2] and o[0] < p[2] and p[1] < o[3] and o[1] < p[3] for i, p in enumerate(fundos) for o in fundos[i + 1:])
    assert any("X = 200 +" in t[4] for t in textos)


# ---- terceira rodada ----
@pytest.mark.parametrize("nome", ["Data da coleta", "Data de coleta", "Data de amostragem", "Data da campanha", "Data do monitoramento", "Data de medição do NA", "Data e hora da medição", "Sampling date", "Fecha de muestreo", "Date measured"])
def test_data_da_medicao_com_outros_nomes(nome):
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;" + nome, data=lambda i, p: "18/03/2026" if i < 3 else "22/09/2026"))
    assert tem(r, "Campanhas misturadas") and r.pocos[0].data == date(2026, 3, 18)


def test_data_que_nao_e_a_da_medicao():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;Data de instalação"))
    assert r.pocos[0].data is None and tem(r, "Data de instalação", "campanhas misturadas")
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;Data da medição;Data de instalação", lambda i, p: "01/01/2020"))
    assert r.pocos[0].data == date(2026, 9, 14) and r.avisos == []


@pytest.mark.parametrize("coluna", ["FLNA (m)", "FL", "Espessura FL", "DNAPL", "NO (m)", "N.O. (m)"])
def test_fase_livre_abreviada(coluna):
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;" + coluna, lambda i, p: "1,20" if i == 4 else ""))
    assert cargas(r)[4] is None and cargas(r)[0] is not None and tem(r, "PM-05", "fase livre")


@pytest.mark.parametrize("nome", ["Ponto de monitoramento", "Poço de monitoramento", "Poços", "PM", "Poço (PM)", "Ponto de amostragem", "Monitoring well", "Pozo de monitoreo", "Sondagens", "Piezômetro"])
def test_nome_do_poco_com_outros_nomes(nome):
    assert c.carregar(tabela(nome + ";E;N;fuso;cota;NA;data")).pocos[0].nome == "PM-01"


@pytest.mark.parametrize("nome, referencia", [("NA (m) - TOC", "tubo"), ("Prof. NA (TOC)", "tubo"), ("NA do topo do tubo", "tubo"), ("NA terreno", "terreno"), ("Leitura do NA", ""), ("NA medido em campo", "")])
def test_na_com_a_referencia_solta(nome, referencia):
    r = c.carregar(tabela(f"poço;E;N;fuso;cota;{nome};data"))
    assert cargas(r)[0] == pytest.approx(98.0) and r.referencia_na == referencia


@pytest.mark.parametrize("nome, campo", [("Cota topográfica", "cota_boca"), ("Cota altimétrica", "cota_boca"), ("Cota relativa", "cota_boca"), ("Cota do topo do PVC", "cota_ref")])
def test_cota_com_outros_nomes(nome, campo):
    assert getattr(c.carregar(tabela(f"poço;E;N;fuso;{nome};NA;data")).pocos[0], campo) == 100.5


def test_profundidade_duvidosa_avisa():
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data;Prof. medida", lambda i, p: "2"))
    assert tem(r, "Prof. medida", "fora da conta")
    for nome in ("Prof. construída", "Profundidade do fundo do poço"):
        assert c.carregar(tabela("poço;E;N;fuso;cota;NA;data;" + nome, lambda i, p: "8")).pocos[0].prof_total == 8
    assert not tem(c.carregar(tabela("poço;E;N;fuso;cota;NA;data;Prof. do filtro", lambda i, p: "8")), "profundidade do furo")


def test_cota_de_planalto_perto_de_mil():
    cotas = ["998", "1.001", "1.002", "999", "1.000", "997"]
    r = c.carregar(tabela("poço;E;N;fuso;cota;NA;data", cota=lambda i, p: cotas[i]))
    assert [p.cota_boca for p in r.pocos] == [998, 1001, 1002, 999, 1000, 997] and None not in cargas(r)


@pytest.mark.parametrize("cota, prof", [("Cota de início", "Profundidade executada (m)"), ("Cota topográfica", "Profundidade sondada"), ("Cota IBGE", "Metros perfurados"), ("Cota absoluta", "Comprimento (m)")])
def test_nomes_comuns_de_sondagem(cota, prof):
    for nome in ("Ponto de sondagem", "Furo de sondagem", "Sondagem SPT"):
        r = uma(f"{nome};E (SIRGAS 2000);N (SIRGAS 2000);Fuso;{cota};{prof}", "SP-1;500000;7000000;22S;742;15")
        assert (r.pocos[0].cota_boca, r.pocos[0].prof_total) == (742, 15)


def test_cota_e_profundidade_parecidas_avisam_sem_na():
    r = uma("Furo;E;N;Fuso;Cota final;Prof. média", "SP-1;500000;7000000;22S;742;15")
    assert tem(r, "Cota final", "fora da conta") and tem(r, "Prof. média", "fora da conta")


def test_e_n_em_sad69_no_nome_avisa():
    assert tem(uma("Furo;E (SAD 69);N (SAD 69);Fuso", "SP-1;500000;7000000;22S"), "outro sistema de referência")


def test_na_de_48_horas_vem_antes():
    assert cargas(uma("Furo;E;N;Fuso;Cota;NA 24h;NA 48h", "SP-1;500000;7000000;22S;100;2;3")) == [97]


@pytest.mark.parametrize("n, passo", [(40, 25.0), (12, 3.0)])
def test_na_no_dxf_da_secao_continua_legivel(n, passo):
    furos = [{"nome": f"SP-{i:02d}", "distancia": passo * i + 2, "topo": 742.0 - i * 0.1, "prof": 12.0, "cota_na": 739.0 - i * 0.1, "afastamento": 0.0, "seco": False} for i in range(n)]
    d, textos = dxf.Dxf(), []
    d.texto = lambda camada, x, y, h, t, angulo=0.0, meio=False: textos.append((camada, x, y, h, t, angulo, meio))
    altura = desenho.altura_de_texto(passo * n)
    desenho.secao_no_dxf(d, 0.0, passo * n, furos, 5, "Seção 1", altura)
    caixas = []
    for camada, x, y, h, t, angulo, meio in textos:
        if camada in ("SECAO_NA", "SECAO_COTA", "SECAO_PROFUNDIDADE", "SECAO_NOME", "SECAO_EIXO") and t != "Seção 1" and not t.startswith("X ="):
            w = h * 0.75 * len(t)
            caixas.append((camada, (x - h, y, x, y + w) if angulo else (x - w / 2, y - h / 2, x + w / 2, y + h / 2) if meio else (x, y, x + w, y + h)))
    assert all(h == pytest.approx(altura * 0.7) for camada, _x, _y, h, *_r in textos if camada == "SECAO_NA")
    batidas = [(a, b) for i, (a, p) in enumerate(caixas) for b, o in caixas[i + 1:] if p[0] < o[2] and o[0] < p[2] and p[1] < o[3] and o[1] < p[3]]
    assert not batidas, batidas[:6]
    do_na = [(x, t) for camada, x, _y, _h, t, *_r in textos if camada == "SECAO_NA"]
    if passo * n / n < altura * 5:
        assert do_na == [(f["distancia"], "NA " + desenho.fmt(f["cota_na"])) for f in furos]  # cada cota no eixo do seu furo
    else:
        assert all(min(range(n), key=lambda i: abs(furos[i]["distancia"] - (x + altura * 1.5))) == k for k, (x, _t) in enumerate(do_na))  # ao lado do seu furo
    assert min(y for camada, _x, y, *_r in textos if camada == "SECAO_PROFUNDIDADE") > (742 - n * 0.1 - 12) * 5 - altura * 8  # perto do furo


@pytest.mark.parametrize("unidades, esperado", [("Units;m;m;;ft;ft", 90 * 0.3048), ("-;m;m;-;ft;ft", 90 * 0.3048), ("Unidades;m;m;;pies;pies", 90 * 0.3048), (";m;m;;msnm;cm", 99.9),
                                                 (";m;m;;pies s.n.m.;pies", 90 * 0.3048), (";m;m;;msnm;m", 90), (";(m);(m);;(ft amsl);(ft btoc)", 90 * 0.3048)])
def test_linha_de_unidades_de_varios_jeitos(unidades, esperado):
    r = uma("Well;Easting;Northing;Zone;Elevation;Depth to water", unidades, "A;500000;7000000;22S;100;10")
    assert cargas(r) == [pytest.approx(esperado)] and not tem(r, "ignorada")


def test_so_uma_coluna_em_pes():
    r = uma("Well;Easting;Northing;Zone;Elevation (ft);Depth to water", "A;500000;7000000;22S;345;10.25")
    assert cargas(r) == [None] and tem(r, "Depth to water", "não diz a unidade")
    assert cargas(uma("Well;Easting;Northing;Zone;Elevation (ft);Depth to water (m)", "A;500000;7000000;22S;345;10")) == [pytest.approx(95.156)]


@pytest.mark.parametrize("cota", ["Elev (m)", "Elevation (masl)", "GL", "RL", "Measuring point elevation", "Well elevation", "Cota de la tubería", "Cota del brocal"])
@pytest.mark.parametrize("na", ["Measured depth to water", "Depth to GW", "GWL", "Groundwater level (m bgl)", "DepthToWater", "Profundidad al agua", "Profundidad nivel estático", "Piezometric level",
                                "Nivel de agua desde el brocal", "Nivel de agua (m b.b.p.)", "Nivel de agua (mbnt)", "Depth to water after 24 h"])
def test_nomes_comuns_em_ingles_e_espanhol(cota, na):
    r = uma(f"HoleID;E;N;Zone;{cota};{na};Date/Time", "A;500000;7000000;22S;100;10;2026-03-10 08:00")
    terreno_sem_cota = r.referencia_na == "terreno" and r.pocos[0].cota_boca is None
    assert r.pocos[0].prof_na == 10 and r.pocos[0].data == date(2026, 3, 10) and cargas(r) == [None if terreno_sem_cota else 90]


def test_primeira_agua_e_depois_de_24_horas():
    assert cargas(uma("Well;E;N;Zone;Elevation;Depth to first water;Depth to water after 24 h", "A;500000;7000000;22S;100;9;3")) == [97]


@pytest.mark.parametrize("nome", ["Monitoring Well", "Site ID", "Location ID", "HoleID", "Piezometer", "Piezómetro", "Perforación", "Pozo de monitoreo", "Sampling point"])
def test_nome_em_ingles_e_espanhol(nome):
    assert uma(f"{nome};E;N;Zone", "A;500000;7000000;22S").pocos[0].nome == "A"


@pytest.mark.parametrize("outra", ["Data da coleta", "Data da medição", "Data de leitura do NA", "Sampling date"])
def test_data_solta_ao_lado_da_data_da_medicao(outra):
    r = uma(f"Poço;E;N;Fuso;Cota;NA;Data;{outra}", "A;500000;7000000;22S;100;10;30/09/2026;18/03/2026", "B;500100;7000000;22S;100;10;30/09/2026;22/09/2026")
    assert [p.data for p in r.pocos] == [date(2026, 3, 18), date(2026, 9, 22)] and tem(r, "mais de uma coluna de data", outra)
    r = uma(f"Poço;E;N;Fuso;Cota;NA;{outra};Data", "A;500000;7000000;22S;100;10;18/03/2026;30/09/2026")
    assert r.pocos[0].data == date(2026, 3, 18)


def test_fundo_do_poco_pode_ser_cota():
    r = uma("Poço;E;N;Fuso;Cota;NA;Fundo do poço (m)", "A;500000;7000000;22S;100;10;92,00")
    assert r.pocos[0].prof_total is None and tem(r, "Fundo do poço", "fora da conta") and cargas(r) == [90]


def test_analise_quimica_nao_e_fase_livre():
    assert cargas(uma("Poço;E;N;Fuso;Cota;NA;Fluoreto FL (mg/L);DNAPL (µg/L)", "A;500000;7000000;22S;100;10;0,4;12")) == [90]
    assert cargas(uma("Poço;E;N;Fuso;Cota;NA;FL (m)", "A;500000;7000000;22S;100;10;0,4")) == [None]


def test_celula_mesclada_continua_o_poco_de_cima():
    r = uma("Poço;E;N;Fuso;Cota;Data;NA", "A;500000;7000000;22S;100;18/03/2026;10", ";;;;;22/06/2026;11", ";;;;;;12", ";500300;7000000;22S;100;22/06/2026;9", ";;;;;22/09/2026;8")
    assert [(p.nome, p.e, p.cota_boca, p.carga) for p in r.pocos] == [("A", 500000, 100, 90), ("A", 500000, 100, 89)]
    assert tem(r, "célula mesclada", "linhas 3") and tem(r, "Linha 4") and tem(r, "Linha 5") and tem(r, "Linha 6")


@pytest.mark.parametrize("colunas", ["E (SAD 69);N (SAD 69);E (SIRGAS 2000);N (SIRGAS 2000)", "E (SAD 69);N (SAD 69);E;N"])
def test_par_em_sad69_deixado_de_lado_nao_manda_converter(colunas):
    a, b, c1, d = colunas.split(";")
    assert not tem(uma(f"Furo;{c1};{d};{a};{b};Fuso", "SP-1;500000;7000000;500050;7000040;22S"), "Converta")


@pytest.mark.parametrize("colunas", ["E (SAD 69);N (SAD 69);E (SIRGAS 2000);N (SIRGAS 2000)", "E (SAD 69);N (SAD 69);E;N"])
def test_dois_pares_de_coordenadas_usa_o_sirgas(colunas):
    r = uma(f"Furo;{colunas};Fuso", "SP-1;500050;7000040;500000;7000000;22S")
    assert (r.pocos[0].e, r.pocos[0].n) == (500000, 7000000) and not tem(r, "outro sistema de referência")


@pytest.mark.parametrize("nas", ["NA 24h;NA 7 dias", "NA inicial;NA 30 min", "NA 30 min;NA 24 h", "NA;NA após 24h", "NA inicial;NA após 1 semana", "NA 24h;NA 1 mês"])
def test_na_mais_demorado_vale(nas):
    assert cargas(uma(f"Furo;E;N;Fuso;Cota;{nas}", "SP-1;500000;7000000;22S;100;2;3")) == [97]
    assert cargas(uma(f"Furo;E;N;Fuso;Cota;{';'.join(reversed(nas.split(';')))}", "SP-1;500000;7000000;22S;100;3;2")) == [97]


@pytest.mark.parametrize("nivel", ["Water level (m amsl)", "Nivel de agua (msnm)", "Nivel freático (msnm)", "NA (m.a.n.m.)", "Nível d'água (m s.n.m.)", "GWL (masl)"])
def test_nivel_acima_do_mar_e_carga(nivel):
    assert cargas(uma(f"Well;E;N;Zone;Elevation;{nivel}", "A;500000;7000000;22S;105;60")) == [60]
    r = uma(f"Well;E;N;Zone;Elevation;{nivel};Depth to water (m)", "A;500000;7000000;22S;105;60;45", "B;500100;7000000;22S;105;;44")
    assert r.pocos[0].prof_na == 45 and cargas(r) == [60, 61]


def test_nivel_acima_do_mar_pela_linha_de_unidades():
    assert cargas(uma("Pozo;E;N;Zona;Cota;Nivel de agua", ";m;m;;msnm;msnm", "A;500000;7000000;22S;105;60")) == [60]


@pytest.mark.parametrize("carga", ["Head", "Groundwater elevation", "Cota del agua"])
def test_carga_sem_unidade_com_cota_em_pes(carga):
    r = uma(f"Well;E;N;Zone;Elevation (ft);{carga}", "A;500000;7000000;22S;345;334.75")
    assert cargas(r) == [None] and tem(r, carga, "não diz a unidade")


@pytest.mark.parametrize("prof", ["Total depth", "Profundidad"])
def test_profundidade_sem_unidade_com_o_resto_em_pes(prof):
    r = uma(f"Well;E;N;Zone;Elevation (ft);Depth to water (ft);{prof}", "A;500000;7000000;22S;100;10;40.5")
    assert r.pocos[0].prof_total is None and tem(r, prof, "Ficou fora da conta") and cargas(r) == [pytest.approx(90 * 0.3048)]


def test_data_de_leitura_vence_a_de_amostragem():
    for a, b in (("Sampling date", "Gauging date"), ("Sampling date", "Water level date"), ("Fecha de muestreo", "Fecha de lectura")):
        for ordem in ((a, b), (b, a)):
            r = uma("Well;E;N;Zone;Elevation;NA;" + ";".join(ordem), "A;500000;7000000;22S;100;10;" + ";".join("2026-03-18" if x == b else "2026-09-22" for x in ordem))
            assert r.pocos[0].data == date(2026, 3, 18) and tem(r, a, "mais de uma coluna de data")


def test_local_e_poco():
    r = uma("Location ID;Monitoring Well;E;N;Zone", "Área 1;PM-01;500000;7000000;22S", "Área 1;PM-02;500100;7000000;22S")
    assert [p.nome for p in r.pocos] == ["PM-01", "PM-02"]


def test_agua_e_produto_nao_sao_profundidade_do_furo():
    r = uma("Well;E;N;Zone;Elevation;NA;Depth to water (m bgs);Depth to first water;Depth to product", "A;500000;7000000;22S;100;10;10;9;8")
    assert not tem(r, "profundidade do furo")


@pytest.mark.parametrize("cota", ["MP elevation", "Reference elevation", "Top of PVC elevation"])
@pytest.mark.parametrize("na", ["GW depth", "Profundidad NF"])
def test_mais_nomes_em_ingles_e_espanhol(cota, na):
    r = uma(f"HoleID;EAST;NORTH;Zone;{cota};{na}", "A;500000;7000000;22S;100;10")
    assert r.pocos[0].cota_ref == 100 and cargas(r) == [90]


@pytest.mark.parametrize("meio", [[";;;;99,60;22/09/2026;2,70"], ["", ";;;;;22/09/2026;2,70"], [";;;;;18/03/2026;2,70"]])
def test_nome_esquecido_nao_vira_o_poco_de_cima(meio):
    r = uma("Poço;E;N;Fuso;Cota;Data;NA", "PM-04;500000;7000000;22S;100,00;18/03/2026;2", *meio)
    assert len(r.pocos) == 1 and tem(r, "nome vazio")


def test_celula_mesclada_marca_o_ponto():
    r = uma("Poço;E;N;Fuso;Cota;Data;NA", "A;500000;7000000;22S;100;18/03/2026;10", ";;;;;22/06/2026;11")
    assert any("mesclada" in n for n in r.pocos[1].notas) and not r.pocos[0].notas


@pytest.mark.parametrize("cota, na", [("-9999", "3"), ("105", "999"), ("105", "9999"), ("105", "-999"), ("105", "-9999,00"), ("9999", "3")])
def test_codigo_de_sem_dado(cota, na):
    r = uma("Poço;E;N;Fuso;Cota;NA", f"A;500000;7000000;22S;{cota};{na}")
    assert cargas(r) == [None] and tem(r, "sem dado")
    assert cargas(uma("Poço;E;N;Fuso;Cota;Carga", "A;500000;7000000;22S;105;-9999")) == [None]


def test_cota_999_continua_valendo():
    assert cargas(uma("Poço;E;N;Fuso;Cota;NA", "A;500000;7000000;22S;999;3")) == [996]


def test_polegadas_e_apostrofo():
    for titulo in ("Depth to water (in)", 'Depth to water (")', "Depth to water (inches)"):
        r = c.preparar(c.ler_linhas([["Well", "E", "N", "Zone", "Elevation (m)", titulo], ["A", "500000", "7000000", "22S", "100", "10"]]))
        assert cargas(r) == [pytest.approx(100 - 0.254)]
    r = c.preparar(c.ler_linhas([["Well", "E", "N", "Zone", "Elevation (')", "Depth to water (')"], ["A", "500000", "7000000", "22S", "100", "10"]]))
    assert cargas(r) == [pytest.approx(90 * 0.3048)]
    assert cargas(uma("Well;E;N;Zone;Elevation;Water level in well", "A;500000;7000000;22S;100;10")) == [90]


@pytest.mark.parametrize("a, b", [("Depth to water (m)", "Corrected depth to water (m)"), ("Nivel de agua", "Nivel de agua corregido"), ("NA (m)", "NA corrigido (m)")])
def test_na_corrigido_vale(a, b):
    assert cargas(uma(f"Poço;E;N;Fuso;Cota;{a};{b};FLNA (m)", "A;500000;7000000;22S;100;3,25;3,00;0,3")) == [97]


@pytest.mark.parametrize("altura", ["Stickup (m)", "Stick-up", "Altura del brocal (m)", "Altura do tubo"])
def test_altura_do_tubo_avisa(altura):
    assert tem(uma(f"Poço;E;N;Fuso;Cota do terreno;{altura};NA", "A;500000;7000000;22S;105;0,6;3,85"), "altura do tubo")
    assert not tem(uma(f"Poço;E;N;Fuso;Cota do terreno;{altura};NA;Cota do topo do tubo", "A;500000;7000000;22S;105;0,6;3,85;105,6"), "altura do tubo")


def test_carga_que_nao_combina_e_cota_absurda():
    for carga in ("120", "0"):
        assert tem(uma("Poço;E;N;Fuso;Cota;Carga", f"A;500000;7000000;22S;105;{carga}"), "não combina")
    assert tem(uma("Poço;E;N;Fuso;Cota;NA", *[f"P{i};{500000 + i * 50};7000000;22S;{z};3" for i, z in enumerate((105, 104, "1053", 106))]), "P2", "muito longe das outras")


def test_cota_do_na_com_profundidades():
    linhas = [f"P{i};{500000 + i * 50};7000000;22S;{z};{v}" for i, (z, v) in enumerate(((100, "2,5"), (101, "3"), (99, "2,8")))]
    r = uma("Poço;E;N;Fuso;Cota;Cota do NA (m)", *linhas)
    assert cargas(r) == [None] * 3 and tem(r, "Cota do NA", "parece ter a profundidade")
    r = uma("Poço;E;N;Fuso;Cota;Cota do NA (m);Prof. do poço", *[x + ";8" for x in linhas])
    assert cargas(r) == [None] * 3
    assert cargas(uma("Poço;E;N;Fuso;Cota;Carga hidráulica", *linhas)) == [2.5, 3, 2.8]
    assert cargas(uma("Poço;E;N;Fuso;Cota;Cota do NA (m)", "A;500000;7000000;22S;100;60", "B;500100;7000000;22S;4;1")) == [60, 1]


def test_na_fora_dos_outros():
    r = uma("Poço;E;N;Fuso;Cota;NA", *[f"P{i};{500000 + i * 50};7000000;22S;100;{v}" for i, v in enumerate(("2,5", "2,7", "27,0", "3", "2,9"))])
    assert tem(r, "P2", "muito mais fundo") and not tem(r, "P1", "muito mais fundo")


def test_na_vazio_usa_a_outra_leitura():
    r = uma("Poço;E;N;Fuso;Cota;NA;NA corrigido;FLNA (m)", "A;500000;7000000;22S;100;3;;", "B;500100;7000000;22S;100;4;3,5;0,6", "C;500200;7000000;22S;100;4;;0,6")
    assert cargas(r) == [97, 96.5, None] and tem(r, "A", "Usei") and tem(r, "C", "fase livre")
    assert cargas(uma("Furo;E;N;Fuso;Cota;NA 24h;NA 48h", "A;500000;7000000;22S;100;3;", "B;500100;7000000;22S;100;3;4")) == [97, 96]
    assert cargas(uma("Furo;E;N;Fuso;Cota do terreno;NA (m bgs);NA (m btoc)", "A;500000;7000000;22S;100;;4")) == [None]


@pytest.mark.parametrize("unidade", ["in", "'", "pulg", "(in)", "pulgadas"])
def test_polegadas_e_apostrofo_na_linha_de_unidades(unidade):
    r = c.preparar(c.ler_linhas([["Well", "E", "N", "Zone", "Elevation", "Depth to water"], ["", "m", "m", "", "m", unidade], ["A", "500000", "7000000", "22S", "100", "10"]]))
    assert cargas(r) == [pytest.approx(100 - 10 * (0.3048 if unidade == "'" else 0.0254))]


def test_unidade_desconhecida_na_linha_de_unidades():
    r = uma("Well;E;N;Zone;Elevation;Depth to water", ";m;m;;m;yd", "A;500000;7000000;22S;100;10")
    assert cargas(r) == [None] and tem(r, "Depth to water (yd)", "Não conheço a unidade")


def test_nivel_piezometrico_avisa_e_altura_zero_cala():
    assert tem(uma("Well;E;N;Zone;Elevation;Piezometric level (m)", "A;500000;7000000;22S;105;60"), "profundidade ou cota")
    assert not tem(uma("Well;E;N;Zone;Elevation;Stickup;NA", "A;500000;7000000;22S;105;0,00;3"), "altura do tubo")
    assert tem(uma("Well;E;N;Zone;Elevation;Casing height;NA", "A;500000;7000000;22S;105;0,5;3"), "altura do tubo")


@pytest.mark.parametrize("vazio", ["-", "n/a", "-9999"])
def test_na_sem_leitura_usa_a_outra(vazio):
    assert cargas(uma("Poço;E;N;Fuso;Cota;NA;NA corrigido", f"A;500000;7000000;22S;100;3;{vazio}")) == [97]
    assert cargas(uma("Poço;E;N;Fuso;Cota;NA 24h;NA 48h", "A;500000;7000000;22S;100;3;seco")) == [None]


def test_na_fora_com_tres_pocos_e_carga_isolada():
    xs = [f"P{i};{500000 + i * 50};7000000;22S;100;" for i in range(4)]
    assert tem(uma("Poço;E;N;Fuso;Cota;NA", *[x + v for x, v in zip(xs, ("2,5", "2,8", "27,0"))]), "P2", "muito mais fundo")
    assert tem(uma("Poço;E;N;Fuso;Cota;Cota do NA", *[x + v for x, v in zip(xs, ("97", "97,2", "2,70", "97,1"))]), "P2", "muito mais fundo")
