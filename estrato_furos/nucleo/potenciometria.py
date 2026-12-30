# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Mapa potenciométrico por triangulação linear (Python puro).

É o método clássico feito à mão: ligar os poços em triângulos e interpolar a carga em linha reta em cada lado. As isolinhas
respeitam o valor medido em cada poço e não passam do contorno dos poços (nada é extrapolado).
"""

from __future__ import annotations

import math
from fractions import Fraction

from .hidraulica import RAZAO_MINIMA_TRIANGULO, cardeal
from .i18n import _

MAX_PONTOS = 3000
MAX_NIVEIS = 500


def _lado(a, b, c):
    """Sinal exato da área de abc (positivo: anti-horário). Só recorre a frações quando o arredondamento pode errar o sinal."""
    p, q = (b[0] - a[0]) * (c[1] - a[1]), (b[1] - a[1]) * (c[0] - a[0])
    d = p - q
    if abs(d) > 1e-12 * (abs(p) + abs(q)):
        return d
    ax, ay, bx, by, cx, cy = (Fraction(v) for v in (*a, *b, *c))
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _no_circulo(a, b, c, d):
    """Positivo quando d está dentro do círculo que passa por abc (anti-horário)."""
    adx, ady, bdx, bdy, cdx, cdy = a[0] - d[0], a[1] - d[1], b[0] - d[0], b[1] - d[1], c[0] - d[0], c[1] - d[1]
    al, bl, cl = adx * adx + ady * ady, bdx * bdx + bdy * bdy, cdx * cdx + cdy * cdy
    det = al * (bdx * cdy - bdy * cdx) - bl * (adx * cdy - ady * cdx) + cl * (adx * bdy - ady * bdx)
    escala = al * (abs(bdx * cdy) + abs(bdy * cdx)) + bl * (abs(adx * cdy) + abs(ady * cdx)) + cl * (abs(adx * bdy) + abs(ady * bdx))
    if abs(det) > 1e-11 * escala:
        return det
    ax, ay, bx, by, cx, cy, dx, dy = (Fraction(v) for v in (*a, *b, *c, *d))
    adx, ady, bdx, bdy, cdx, cdy = ax - dx, ay - dy, bx - dx, by - dy, cx - dx, cy - dy
    return ((adx * adx + ady * ady) * (bdx * cdy - bdy * cdx) - (bdx * bdx + bdy * bdy) * (adx * cdy - ady * cdx)
            + (cdx * cdx + cdy * cdy) * (adx * bdy - ady * bdx))


def triangular(pontos, cancelado=None):
    """Triangulação de Delaunay (Bowyer-Watson com sinais exatos). pontos: [(x, y), ...] distintos.

    Devolve triplas de índices, em sentido anti-horário. Pontos todos alinhados devolvem lista vazia.
    """
    n = len(pontos)
    if n < 3:
        return []
    x0, y0 = sum(p[0] for p in pontos) / n, sum(p[1] for p in pontos) / n
    pts = [(p[0] - x0, p[1] - y0) for p in pontos]  # perto da origem: UTM tem números grandes
    r = max(max(abs(x), abs(y)) for x, y in pts) or 1.0
    longe = 1e5 * r
    pts += [(-3 * longe, -longe), (3 * longe, -longe), (0.0, 3 * longe)]
    triangulos = {(n, n + 1, n + 2)}
    for i in sorted(range(n), key=lambda k: pts[k]):
        if cancelado is not None and cancelado():
            return []
        p = pts[i]
        ruins = [t for t in triangulos if _no_circulo(pts[t[0]], pts[t[1]], pts[t[2]], p) > 0]
        arestas = {}
        for a, b, c in ruins:
            for u, v in ((a, b), (b, c), (c, a)):
                if (v, u) in arestas:
                    del arestas[(v, u)]
                else:
                    arestas[(u, v)] = True
        triangulos.difference_update(ruins)
        for u, v in arestas:
            if _lado(pts[u], pts[v], p) > 0:
                triangulos.add((u, v, i))
    return sorted(t for t in triangulos if max(t) < n and _lado(pts[t[0]], pts[t[1]], pts[t[2]]) > 0)


def abertura(a, b, c):
    """Altura do triângulo dividida pelo maior lado: perto de zero, os três pontos estão quase alinhados."""
    maior = max(math.dist(a, b), math.dist(b, c), math.dist(c, a))
    if not maior > 0:
        return 0.0
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / (maior * maior)


def filtrar_triangulos(pontos, triangulos, lado_maximo=0.0):
    """Tira os triângulos com lado maior que lado_maximo (0 = não tira) e os quase sem área na borda da rede."""
    bons = []
    for t in triangulos:
        a, b, c = (pontos[i][:2] for i in t)
        if lado_maximo and max(math.dist(a, b), math.dist(b, c), math.dist(c, a)) > lado_maximo:
            continue
        if abertura(a, b, c) < 1e-6:
            continue
        bons.append(t)
    return bons


def equidistancia_automatica(minimo, maximo, alvo=8):
    """Passo 1, 2 ou 5 x 10^k que dá perto de `alvo` linhas."""
    faixa = maximo - minimo
    if not faixa > 0:
        return 0.0
    bruto = faixa / alvo
    base = 10.0 ** math.floor(math.log10(bruto))
    return min((base * m for m in (1, 2, 5, 10)), key=lambda p: abs(math.log(p / bruto)))


def casas_do_passo(passo):
    """Casas decimais que o rótulo precisa para o passo (0,25 -> 2; 5 -> 0)."""
    for casas in range(0, 7):
        if abs(round(passo, casas) - passo) <= 1e-9 * max(1.0, abs(passo)):
            return casas
    return 6


def niveis(minimo, maximo, passo):
    """Múltiplos do passo entre o mínimo e o máximo."""
    if not passo > 0:
        return []
    primeiro, ultimo = math.ceil(minimo / passo - 1e-9), math.floor(maximo / passo + 1e-9)
    if ultimo - primeiro + 1 > MAX_NIVEIS:
        raise ValueError(_("A equidistância é pequena demais: daria {n} isolinhas. Use um valor maior.", n=ultimo - primeiro + 1))
    casas = casas_do_passo(passo) + 2
    return [round(k * passo, casas) for k in range(primeiro, ultimo + 1)]


def isolinhas(pontos, triangulos, valores_nivel):
    """[(nível, [(x, y), ...]), ...]. pontos: [(x, y, h)]. Linha fechada repete o primeiro vértice no fim."""
    saida = []
    for nivel in valores_nivel:
        vizinhos = {}  # lado cortado -> lados cortados ligados a ele
        for t in triangulos:
            cortes = []
            for u, v in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                if (pontos[u][2] >= nivel) != (pontos[v][2] >= nivel):
                    cortes.append((min(u, v), max(u, v)))
            if len(cortes) == 2:
                vizinhos.setdefault(cortes[0], []).append(cortes[1])
                vizinhos.setdefault(cortes[1], []).append(cortes[0])
        livres = set(vizinhos)
        # Começa pelas pontas (linhas abertas); o que sobra é fechado.
        for inicio in sorted(vizinhos, key=lambda k: (len(vizinhos[k]) != 1, k)):
            if inicio not in livres:
                continue
            cadeia, atual = [inicio], inicio
            livres.discard(inicio)
            while True:
                proximo = next((k for k in vizinhos[atual] if k in livres), None)
                if proximo is None:
                    break
                livres.discard(proximo)
                cadeia.append(proximo)
                atual = proximo
            if len(cadeia) > 2 and len(vizinhos[inicio]) == 2 and inicio in vizinhos[atual]:
                cadeia.append(inicio)
            linha = []
            for u, v in cadeia:
                (xu, yu, hu), (xv, yv, hv) = pontos[u], pontos[v]
                f = (nivel - hu) / (hv - hu)
                q = (xu + f * (xv - xu), yu + f * (yv - yu))
                if not linha or math.dist(linha[-1], q) > 1e-6:
                    linha.append(q)
            if len(linha) >= 2:
                saida.append((nivel, linha))
    return saida


def suavizar(linha, vezes=2):
    """Corta os cantos (Chaikin). Só melhora o desenho: a linha deixa de passar pelo ponto interpolado exato."""
    fechada = len(linha) > 3 and math.dist(linha[0], linha[-1]) < 1e-9
    for _volta in range(vezes):
        if len(linha) < 3:
            break
        nova = [] if fechada else [linha[0]]
        for (x1, y1), (x2, y2) in zip(linha, linha[1:]):
            nova += [(0.75 * x1 + 0.25 * x2, 0.75 * y1 + 0.25 * y2), (0.25 * x1 + 0.75 * x2, 0.25 * y1 + 0.75 * y2)]
        nova.append(nova[0] if fechada else linha[-1])
        linha = nova
    return linha


def fluxo_do_triangulo(a, b, c):
    """(gradiente, azimute do fluxo) do plano por três pontos (x, y, h). Azimute None quando o gradiente é zero."""
    x2, y2, x3, y3 = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    det = x2 * y3 - x3 * y2
    d2, d3 = b[2] - a[2], c[2] - a[2]
    return _direcao((d2 * y3 - d3 * y2) / det, (x2 * d3 - x3 * d2) / det)


def _direcao(se, sn):
    g = math.hypot(se, sn)
    if g < 1e-12:
        return 0.0, None
    return g, (math.degrees(math.atan2(-se, -sn)) + 360) % 360


def setas_locais(pontos, triangulos):
    """Uma por triângulo bem aberto: dicionários com centro, gradiente, azimute, cardeal, triângulo e o lado menor."""
    saida = []
    for t in triangulos:
        a, b, c = (pontos[i] for i in t)
        if abertura(a[:2], b[:2], c[:2]) < RAZAO_MINIMA_TRIANGULO:
            continue
        g, az = fluxo_do_triangulo(a, b, c)
        if az is None:
            continue
        saida.append({
            "centro": ((a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3), "gradiente": g, "azimute": az, "cardeal": cardeal(az),
            "triangulo": t, "lado": min(math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2]), math.dist(c[:2], a[:2])),
        })
    return saida


def plano_medio(pontos):
    """Plano h = a + b*x + c*y por mínimos quadrados, com três poços ou mais.

    Devolve gradiente, azimute do fluxo, cardeal, r2 (None quando todas as cargas são iguais), rms (m) e resíduos (medido - plano).
    Com três poços o plano é exato. ValueError quando os poços estão alinhados ou quase.
    """
    n = len(pontos)
    if n < 3:
        raise ValueError(_("Preciso de pelo menos 3 poços com carga."))
    xm, ym, hm = (sum(p[i] for p in pontos) / n for i in range(3))
    d = [(p[0] - xm, p[1] - ym, p[2] - hm) for p in pontos]
    sxx, syy, sxy = sum(x * x for x, _y, _h in d), sum(y * y for _x, y, _h in d), sum(x * y for x, y, _h in d)
    sxh, syh, shh = sum(x * h for x, _y, h in d), sum(y * h for _x, y, h in d), sum(h * h for _x, _y, h in d)
    # Espalhamento menor / maior da nuvem de poços: perto de zero, eles estão numa linha só.
    meio, raiz = (sxx + syy) / 2, math.hypot((sxx - syy) / 2, sxy)
    if not meio + raiz > 0 or math.sqrt(max(0.0, meio - raiz) / (meio + raiz)) < RAZAO_MINIMA_TRIANGULO:
        raise ValueError(_("Os poços estão alinhados ou quase alinhados: não dá para calcular o sentido do fluxo. Inclua um poço fora da linha."))
    det = sxx * syy - sxy * sxy
    se, sn = (sxh * syy - syh * sxy) / det, (syh * sxx - sxh * sxy) / det
    residuos = [h - se * x - sn * y for x, y, h in d]
    soma = sum(r * r for r in residuos)
    g, az = _direcao(se, sn)
    return {"gradiente": g, "azimute": az, "cardeal": cardeal(az) if az is not None else None,
            "r2": 1 - soma / shh if shh > 1e-12 else None, "rms": math.sqrt(soma / n), "residuos": residuos, "centro": (xm, ym)}
