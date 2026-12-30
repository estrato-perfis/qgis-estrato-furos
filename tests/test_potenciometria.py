"""Triangulação, isolinhas e plano médio conferidos com respostas conhecidas de antemão (contas à mão e campos planos)."""
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estrato_furos.nucleo import hidraulica  # noqa: E402
from estrato_furos.nucleo import potenciometria as pot  # noqa: E402


def area(p, t):
    a, b, c = (p[i] for i in t)
    return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2


def casco(pts):
    pts = sorted(set(pts))

    def meia(seq):
        r = []
        for p in seq:
            while len(r) > 1 and (r[-1][0] - r[-2][0]) * (p[1] - r[-2][1]) - (r[-1][1] - r[-2][1]) * (p[0] - r[-2][0]) <= 0:
                r.pop()
            r.append(p)
        return r[:-1]
    h = meia(pts) + meia(pts[::-1])
    return abs(sum(h[i][0] * h[(i + 1) % len(h)][1] - h[(i + 1) % len(h)][0] * h[i][1] for i in range(len(h)))) / 2


@pytest.mark.parametrize("semente", range(8))
def test_delaunay_cobre_o_casco_e_nenhum_circulo_tem_ponto_dentro(semente):
    rnd = random.Random(semente)
    pts = list({(round(740000 + rnd.random() * 500, 2), round(6944000 + rnd.random() * 500, 2)) for _i in range(40)})
    tri = pot.triangular(pts)
    assert all(area(pts, t) > 0 for t in tri)
    assert sum(area(pts, t) for t in tri) == pytest.approx(casco(pts), rel=1e-3)
    for t in tri:
        for i, p in enumerate(pts):
            if i not in t:
                assert pot._no_circulo(*(pts[k] for k in t), p) <= 0


def test_delaunay_em_grade_regular_e_alinhados():
    grade = [(740000.0 + 10 * i, 6944000.0 + 10 * j) for i in range(8) for j in range(8)]  # todos os quadrados são cocirculares
    tri = pot.triangular(grade)
    assert len(tri) == 2 * 49 and sum(area(grade, t) for t in tri) == pytest.approx(4900)
    assert pot.triangular([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0), (5.0, 5.0)]) == []
    assert pot.triangular([(0.0, 0.0), (1.0, 1.0)]) == []


def test_isolinha_conta_a_mao():
    # Quadrado de 100 m, carga cai 1 m de oeste para leste: a linha de 9,5 fica em x = 50, reta, de norte a sul.
    p = [(0, 0, 10.0), (100, 0, 9.0), (100, 100, 9.0), (0, 100, 10.0)]
    linhas = pot.isolinhas(p, pot.triangular([q[:2] for q in p]), [9.5, 9.25])
    assert len(linhas) == 2
    for nivel, linha in linhas:
        assert all(x == pytest.approx((10 - nivel) * 100) for x, _y in linha)
        assert {round(linha[0][1]), round(linha[-1][1])} == {0, 100}


def test_isolinhas_em_campo_plano_caem_no_plano():
    rnd = random.Random(7)
    pts = [(740000 + rnd.random() * 800, 6944000 + rnd.random() * 800) for _i in range(60)]
    p = [(x, y, 50 + 0.004 * (x - 740000) - 0.003 * (y - 6944000)) for x, y in pts]
    hs = [q[2] for q in p]
    ns = pot.niveis(min(hs), max(hs), 0.5)
    linhas = pot.isolinhas(p, pot.triangular(pts), ns)
    assert {n for n, _l in linhas} == set(ns)
    for nivel, linha in linhas:
        for x, y in linha:
            assert 50 + 0.004 * (x - 740000) - 0.003 * (y - 6944000) == pytest.approx(nivel, abs=1e-6)
    assert len(linhas) == len(ns)  # num plano, uma linha inteira por nível, sem pedaços soltos


def test_isolinha_fechada_em_volta_de_um_poco_alto():
    p = [(0, 0, 1.0), (100, 0, 1.0), (100, 100, 1.0), (0, 100, 1.0), (50, 50, 3.0)]
    (nivel, linha), = pot.isolinhas(p, pot.triangular([q[:2] for q in p]), [2.0])
    assert linha[0] == linha[-1] and len(linha) == 5
    assert {(round(x), round(y)) for x, y in linha} == {(25, 25), (75, 25), (75, 75), (25, 75)}
    assert pot.suavizar(linha)[0] == pot.suavizar(linha)[-1]


def test_nivel_igual_ao_valor_de_um_poco():
    p = [(0, 0, 10.0), (100, 0, 9.0), (100, 100, 8.0), (0, 100, 9.0)]
    linhas = pot.isolinhas(p, pot.triangular([q[:2] for q in p]), [9.0, 10.0, 8.0])
    # 9 m passa pelos dois poços de 9 m (a diagonal), sem travar nem duplicar.
    meio = [ln for n, ln in linhas if n == 9.0]
    assert len(meio) == 1 and {(round(x), round(y)) for x, y in (meio[0][0], meio[0][-1])} == {(100, 0), (0, 100)}


def test_plano_medio_exato_com_tres_pocos_igual_ao_calculo_antigo():
    p = [(741816.18, 6944710.16, 97.5), (741916.18, 6944710.16, 97.0), (741816.18, 6944810.16, 97.0)]
    m, g = pot.plano_medio(p), hidraulica.gradiente_tres_pocos(p)
    assert m["gradiente"] == pytest.approx(g["gradiente"], rel=1e-9) and m["azimute"] == pytest.approx(g["azimute"])
    assert m["r2"] == pytest.approx(1) and m["rms"] == pytest.approx(0, abs=1e-9)


def test_plano_medio_por_outro_caminho():
    """Confere os mínimos quadrados resolvendo as equações normais 3 x 3 por Cramer, com frações exatas."""
    from fractions import Fraction as F
    p = [(0, 0, 10.0), (100, 0, 9.4), (100, 80, 9.1), (0, 80, 9.9), (50, 40, 9.5)]
    m = pot.plano_medio(p)
    q = [[F(1), F(x), F(y), F(str(h))] for x, y, h in p]
    a = [[sum(r[i] * r[j] for r in q) for j in range(3)] for i in range(3)]
    b = [sum(r[i] * r[3] for r in q) for i in range(3)]

    def det(k):
        return (k[0][0] * (k[1][1] * k[2][2] - k[1][2] * k[2][1]) - k[0][1] * (k[1][0] * k[2][2] - k[1][2] * k[2][0])
                + k[0][2] * (k[1][0] * k[2][1] - k[1][1] * k[2][0]))
    sol = [float(det([[b[i] if j == c else a[i][j] for j in range(3)] for i in range(3)]) / det(a)) for c in range(3)]
    assert m["gradiente"] == pytest.approx(math.hypot(sol[1], sol[2]))
    assert m["azimute"] == pytest.approx(math.degrees(math.atan2(-sol[1], -sol[2])) % 360)
    res = [h - sol[0] - sol[1] * x - sol[2] * y for x, y, h in p]
    hm = sum(t[2] for t in p) / 5
    assert m["r2"] == pytest.approx(1 - sum(r * r for r in res) / sum((t[2] - hm) ** 2 for t in p))


def test_plano_medio_recusa_alinhados_e_aceita_cargas_iguais():
    with pytest.raises(ValueError, match="alinhados"):
        pot.plano_medio([(0, 0, 1), (10, 10, 2), (20, 20, 3), (30, 30.5, 4)])
    m = pot.plano_medio([(0, 0, 5), (10, 0, 5), (0, 10, 5)])
    assert m["gradiente"] == 0 and m["azimute"] is None and m["r2"] is None


def test_setas_locais_apontam_para_a_carga_menor():
    p = [(0, 0, 10.0), (100, 0, 9.0), (100, 100, 9.0), (0, 100, 10.0)]
    setas = pot.setas_locais(p, pot.triangular([q[:2] for q in p]))
    assert len(setas) == 2 and all(s["azimute"] == pytest.approx(90) and s["gradiente"] == pytest.approx(0.01) for s in setas)


def test_equidistancia_e_niveis():
    assert pot.equidistancia_automatica(97.0, 97.5) == pytest.approx(0.05)
    assert pot.equidistancia_automatica(0, 80) == pytest.approx(10)
    assert pot.niveis(97.0, 97.5, 0.25) == [97.0, 97.25, 97.5]
    assert pot.niveis(-0.3, 0.3, 0.1) == [-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3]
    assert [pot.casas_do_passo(v) for v in (5, 0.5, 0.25, 0.05)] == [0, 1, 2, 2]
    with pytest.raises(ValueError):
        pot.niveis(0, 100, 0.001)


def test_lado_maximo_abre_buraco():
    p = [(0, 0), (10, 0), (0, 10), (500, 0)]
    assert len(pot.filtrar_triangulos(p, pot.triangular(p))) == 2
    assert len(pot.filtrar_triangulos(p, pot.triangular(p), 50)) == 1


def test_muitos_pontos_em_tempo_razoavel():
    import time
    rnd = random.Random(1)
    pts = [(rnd.random() * 5000, rnd.random() * 5000) for _i in range(600)]
    t0 = time.perf_counter()
    assert len(pot.triangular(pts)) > 1100
    assert time.perf_counter() - t0 < 15
