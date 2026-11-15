# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Geometria da seta do sentido do fluxo (Python puro)."""

from __future__ import annotations

import math


def seta_do_fluxo(tres_pontos, azimute, comprimento=None, abertura_graus=25.0, proporcao_cabeca=0.25):
    """Vértices (x, y) de uma seta que parte do baricentro do triângulo e aponta no azimute do fluxo.

    tres_pontos: [(x, y), ...] três pontos em metros. azimute: graus a partir do norte, sentido horário.
    comprimento: em metros; sem valor, metade do maior lado do triângulo.
    A polilinha é: início, ponta, asa esquerda, ponta, asa direita.
    """
    cx = sum(p[0] for p in tres_pontos) / 3
    cy = sum(p[1] for p in tres_pontos) / 3
    if comprimento is None:
        lados = [
            math.dist(tres_pontos[0], tres_pontos[1]),
            math.dist(tres_pontos[1], tres_pontos[2]),
            math.dist(tres_pontos[0], tres_pontos[2]),
        ]
        comprimento = max(lados) / 2
    a = math.radians(azimute)
    dx, dy = math.sin(a), math.cos(a)
    ponta = (cx + dx * comprimento, cy + dy * comprimento)
    cabeca = comprimento * proporcao_cabeca
    asas = []
    for lado in (+1, -1):
        b = a + math.pi + lado * math.radians(abertura_graus)  # volta para trás, abrindo para cada lado
        asas.append((ponta[0] + math.sin(b) * cabeca, ponta[1] + math.cos(b) * cabeca))
    return [(cx, cy), ponta, asas[0], ponta, asas[1]]
