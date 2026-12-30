"""Arquivos bons e ruins: o CSV do Estrato, planilhas de campo, fuso faltando, cota zero, unidade, milhar, GMS, colunas trocadas."""
import random
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estrato_furos.nucleo import csv_pocos as c, utm  # noqa: E402

CAB_ESTRATO = "Código;Categoria;Cliente;Projeto;Data;E (m);N (m);Fuso;Hemisfério;Latitude;Longitude;Cota (m);Profundidade (m);N.A. (m);Tipo de N.A.;Situação"


def br(v, casas):
    return f"{v:.{casas}f}".replace(".", ",")


def linha_estrato(nome, e, n, cota, prof, na, tipo, data="12/11/2026"):
    lat, lon = utm.utm_para_latlon(e, n, 22, "S")
    return f"{nome};Sondagem SPT;Cliente Fictício;Obra Fictícia;{data};{br(e, 2)};{br(n, 2)};22;S;{br(lat, 6)};{br(lon, 6)};{cota};{prof};{na};{tipo};Revisado"


def estrato(*linhas):
    return "\ufeff" + "\r\n".join([CAB_ESTRATO, *linhas]) + "\r\n"


def tem(r, *trechos):
    return any(all(t in a for t in trechos) for a in r.avisos)


def test_csv_do_mapa_dos_pontos_do_estrato():
    r = c.carregar(estrato(
        linha_estrato("SP-01", 741816.18, 6944710.16, "12,40", "10,45", "2,10", "final"),
        linha_estrato("SP-02", 741916.18, 6944710.16, "0,00", "8,45", "1,95", "inicial", "13/11/2026"),
        linha_estrato("SP-03", 741816.18, 6944810.16, "12,10", "9,45", "", "não encontrado")))
    a, b, d = r.pocos
    assert r.formato == "estrato_pontos" and r.epsg == 31982
    assert (a.nome, a.cota_boca, a.prof_na, a.prof_total, a.tipo_na) == ("SP-01", 12.40, 2.10, 10.45, "final")
    assert a.carga == pytest.approx(10.30)
    # Cota 0,00: avisa e não calcula.
    assert b.cota_boca == 0 and b.carga is None and tem(r, "SP-02", "0,00")
    # A data é a do furo, não a da medição: não é campanha.
    assert a.data is None and a.data_furo == date(2026, 11, 12)
    assert not tem(r, "Campanhas misturadas") and tem(r, "Estrato", "inicial ou final")
    assert d.tipo_na == "não encontrado" and d.carga is None
    # E/N e latitude/longitude concordam: nada a avisar. As outras colunas vão junto.
    assert not tem(r, "latitude")
    assert [n for n, _num in r.extras] == ["Categoria", "Cliente", "Projeto", "Situação"]


def test_cota_zero_de_verdade_quando_a_pessoa_confirma():
    t = estrato(linha_estrato("SP-02", 741916.18, 6944710.16, "0,00", "8,45", "1,95", "final"))
    r = c.carregar(t, cota_zero_vale=True)
    assert r.pocos[0].carga == pytest.approx(-1.95) and not tem(r, "0,00")


def test_csv_da_campanha_do_estrato_usa_a_referencia_e_nao_o_terreno():
    t = ("\ufeffPoço;Unidade;Data e hora;Situação;Tipo de leitura;Referência da leitura;N.A. (m);2ª leitura (m);Produto (m);Espessura de fase livre (m);"
         "Cota da referência (m);Carga (m);Posição;Excluído da interpolação;Motivo da exclusão;E (m);N (m);Fuso;Observação\r\n"
         "PM-01;;12/11/2026 09:30;Medido;Estabilizado;Topo do tubo;2,50;;;;100,50;98,000;;Não;;741816,18;6944710,16;22S;\r\n"
         "PM-02;;12/11/2026 10:10;Fase livre;Estabilizado;Topo do tubo;3,00;;2,80;0,200;100,00;97,150;;Não;;741916,18;6944710,16;22S;\r\n"
         "PM-03;;12/11/2026 10:40;Bombeado;Estabilizado;Topo do tubo;9,00;;;;100,00;91,000;;Sim;Bombeado;741816,18;6944810,16;22S;\r\n")
    r = c.carregar(t)
    a, b, d = r.pocos
    assert a.cota_ref == 100.5 and a.cota_boca is None and a.carga == pytest.approx(98.0) and a.data == date(2026, 11, 12)
    assert b.carga == pytest.approx(97.15) and tem(r, "PM-02", "fase livre")  # vale a carga corrigida do arquivo
    assert d.excluido and not a.excluido
    assert not tem(r, "Campanhas misturadas")


def test_csv_de_maquina_do_estrato_com_epsg():
    t = ("poco,x,y,epsg,cota_referencia,cota_terreno,topo_filtro_cota,base_filtro_cota,unidade,data_hora,pw,carga,espessura_fase_livre,carga_corrigida,"
         "origem_cota,sigma_z,tipo_leitura,situacao,motivo_exclusao\r\n"
         "PM-01,741816.18,6944710.16,31982,100.5,100,95,90,,2026-11-12T09:30,2.5,98,,,nivelamento-rn,0.01,estabilizado,medido,\r\n"
         "PM-02,741916.18,6944710.16,31982,100,99.5,95,90,,2026-11-12T10:10,3,97,0.2,97.15,nivelamento-rn,0.01,estabilizado,fase-livre,\r\n"
         "PM-03,741816.18,6944810.16,31982,100,99.5,95,90,,2026-11-12T10:40,9,91,,,nivelamento-rn,0.01,estabilizado,bombeado,Bombeado\r\n")
    r = c.carregar(t)
    assert (r.fuso, r.hemisferio) == (22, "S")
    assert [round(p.carga, 3) for p in r.pocos] == [98.0, 97.15, 91.0]
    assert [p.cota_boca for p in r.pocos] == [100, 99.5, 99.5]
    assert [p.excluido for p in r.pocos] == [False, False, True]


def test_topo_do_tubo_tem_preferencia_sobre_o_terreno():
    r = c.carregar("poço;E;N;fuso;cota terreno;cota topo do tubo;NA\nA;741816,18;6944710,16;22S;100,00;100,60;2,60\n")
    assert r.pocos[0].carga == pytest.approx(98.0) and r.pocos[0].cota_ref == 100.60


def test_fuso_padrao():
    t = "nome;E;N\nA;741816,18;6944710,16\n"
    with pytest.raises(c.ErroCsv, match="obrigat.*fuso"):
        c.carregar(t)
    r = c.carregar(t, fuso_padrao="22S")
    assert r.epsg == 31982 and r.avisos == []


@pytest.mark.parametrize("texto, esperado", [
    ("22", (22, "", False)), ("22S", (22, "S", False)), ("22 Sul", (22, "S", False)), ("22J", (22, "S", False)), ("20N", (20, "N", False)),
    ("Fuso 22 S", (22, "S", False)), ("MC -51", (22, "", True)), ("51", (22, "", True)), ("51°W", (22, "", True)), ("23K", (23, "S", False)), ("", (None, "", False))])
def test_fuso_escrito_de_varios_jeitos(texto, esperado):
    assert c.ler_fuso(texto) == esperado


def test_latitude_e_longitude_decimais_e_gms():
    r = c.carregar("furo;latitude;longitude\nA;-27,596900;-48,548200\nB;27°35'48,84\"S;48°32'53,52\"O\nC;27 35 48.84 S;48 32 53.52 W\n")
    a, b, d = r.pocos
    esperado = utm.latlon_para_utm(-27.5969, -48.5482)
    for p in (a, b, d):
        assert p.e == pytest.approx(esperado["e"], abs=0.02) and p.n == pytest.approx(esperado["n"], abs=0.02)
    assert r.epsg == 31982


def test_longitude_sem_sinal_e_latlon_ruim():
    r = c.carregar("furo;lat;long\nA;-27,5969;48,5482\nB;-275969;-48,5\nC;-27,6;\n")
    assert len(r.pocos) == 1 and tem(r, "A", "sinal de menos") and sum("Linha ignorada" in a for a in r.avisos) == 2


def test_en_e_latlon_que_discordam():
    lat, lon = utm.utm_para_latlon(741816.18, 6944710.16, 22, "S")
    r = c.carregar(f"nome;E;N;fuso;lat;lon\nA;741816,18;6944710,16;22S;{lat};{lon}\nB;741880,00;6944750,00;22S;{lat};{lon}\n".replace(".", ","))
    assert tem(r, "B:", "75 m") and not tem(r, "A:")


def test_e_n_trocados_e_milhar():
    r = c.carregar("nome;E;N;fuso;cota;NA\nA;6944710,16;741816,18;22S;1.230,50;2,5 m\nB;741.916;6.944.710;22S;1.230;2.500\n")
    a, b = r.pocos
    assert (a.e, a.n, a.cota_boca, a.prof_na) == (741816.18, 6944710.16, 1230.5, 2.5) and tem(r, "A:", "trocados")
    assert (b.e, b.n, b.cota_boca, b.prof_na) == (741916, 6944710, 1230, 2.5) and tem(r, "B", "1.230")


def test_ponto_decimal_com_tres_casas_nao_vira_milhar():
    r = c.carregar("nome,E,N,fuso,cota,NA\nA,741816.180,6944710.160,22S,1.230,0.500\n")
    assert r.pocos[0].cota_boca == 1.23 and not tem(r, "1.230")


def test_na_com_texto_negativo_ou_fundo_demais_nao_derruba_o_ponto():
    r = c.carregar("nome;E;N;fuso;cota;NA;profundidade;data\nA;741816,18;6944710,16;22S;10;seco;8;12/11/2026\nB;741826,18;6944710,16;22S;10;-2,5;8;12/11/2026\n"
                   "C;741836,18;6944710,16;22S;10;9;8;12/11/2026\nD;741846,18;6944710,16;22S;10;1;8;32/13/2026\n")
    assert [p.nome for p in r.pocos] == ["A", "B", "C", "D"]
    assert [p.carga for p in r.pocos] == [None, None, None, 9.0]
    assert r.pocos[0].seco and r.pocos[0].tipo_na == "seco" and tem(r, "B", "negativa") and tem(r, "C", "mais fundo") and tem(r, "D", "data inválida")


def test_cabecalho_depois_do_titulo_e_linha_de_unidade():
    t = "Obra Fictícia;;;;\nRelatório de campo;;;;\n\nFuro;E (m);N (m);Fuso;Cota (m)\n;(m);(m);;\nSP-1;741816,18;6944710,16;22S;10,2\n"
    r = c.carregar(t)
    assert [p.nome for p in r.pocos] == ["SP-1"] and r.pocos[0].linha == 6


def test_colunas_extras_e_codigos():
    r = c.carregar("nome;E;N;fuso;Benzeno (µg/L);Lote\nA;741816,18;6944710,16;22S;1,5;007\nB;741826,18;6944710,16;22S;;008\n")
    assert r.extras == [("Benzeno (µg/L)", True), ("Lote", False)]
    assert r.pocos[0].extras == (1.5, "007") and r.pocos[1].extras == (None, "008")


def test_mesmo_lugar():
    r = c.carregar("nome;E;N;fuso\nA;741816,18;6944710,16;22S\nB;741816,18;6944710,16;22S\n")
    assert tem(r, "Mesma coordenada", "A, B")


def test_separador_errado_vazio_e_binario():
    with pytest.raises(c.ErroCsv, match="obrigat"):
        c.carregar("nome;E;N;fuso\nA;741816,18;6944710,16;22S\n", separador="\t")
    for vazio in ("", "\ufeff", " \n\n", ";;;\n;;;\n"):
        with pytest.raises(c.ErroCsv):
            c.carregar(vazio)
    rnd = random.Random(3)
    with pytest.raises(c.ErroCsv):
        c.carregar(c.decodificar(bytes(rnd.randrange(256) for _i in range(5000))))


def test_utf16_e_acentos():
    t = "nome;E;N;fuso;hemisfério\nPoço Água;741816,18;6944710,16;22;S\n"
    for cod in ("utf-16", "utf-8", "utf-8-sig", "cp1252"):
        assert c.carregar(c.decodificar(t.encode(cod))).pocos[0].nome == "Poço Água"


def test_avisos_repetidos_sao_resumidos_e_vinte_mil_pontos_abrem_rapido():
    linhas = ["nome;E;N;fuso;cota;NA"] + [f"P{i};{700000 + i % 200},5;{6900000 + i // 200},5;22S;;2" for i in range(20000)]
    t0 = time.perf_counter()
    r = c.carregar("\n".join(linhas))
    assert time.perf_counter() - t0 < 15
    assert len(r.pocos) == 20000 and len(r.avisos) == c.MAX_AVISOS_POR_TIPO + 1 and "19992" in r.avisos[-1]


def test_ponto_longe_dos_outros():
    linhas = "".join(f"P{i};{741800 + 40 * i},0;{6944700 + 30 * i},0;22S\n" for i in range(5))
    r = c.carregar("nome;E;N;fuso\n" + linhas + "X;741800,0;6994700,0;22S\n")
    assert [a for a in r.avisos if "km" in a] and tem(r, "X:", "49,9 km") and "longe" in r.pocos[-1].notas[0]
    assert not c.carregar("nome;E;N;fuso\n" + linhas).avisos
