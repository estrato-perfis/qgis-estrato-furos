# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Furos projetados na linha de uma seção (Python puro): distância ao longo da linha, afastamento e lado."""

from __future__ import annotations

import math


def comprimento(linha):
    return sum(math.dist(a, b) for a, b in zip(linha, linha[1:]))


def projetar(ponto, linha):
    """Ponto da linha mais perto de `ponto`. linha: [(x, y), ...], pode ter dobras.

    Devolve distancia (m desde o começo da linha), afastamento (m), lado ("E" esquerda, "D" direita, "" em cima da linha),
    pe (x, y do ponto na linha) e na_ponta (o furo está além do começo ou do fim: o pé é a própria ponta).
    """
    px, py = ponto
    melhor, andado, ultimo = None, 0.0, len(linha) - 2
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(linha, linha[1:])):
        dx, dy = x2 - x1, y2 - y1
        tamanho = math.hypot(dx, dy)
        if tamanho == 0:
            continue
        bruto = ((px - x1) * dx + (py - y1) * dy) / (tamanho * tamanho)
        t = min(1.0, max(0.0, bruto))
        pe = (x1 + t * dx, y1 + t * dy)
        d = math.dist((px, py), pe)
        if melhor is None or d < melhor["afastamento"] - 1e-9:
            cruz = dx * (py - y1) - dy * (px - x1)
            # Folga de 1 mm: um furo na própria ponta não está "além" dela.
            folga = 0.001 / tamanho
            alem = (i == 0 and bruto < -folga) or (i == ultimo and bruto > 1 + folga)
            melhor = {"distancia": andado + t * tamanho, "afastamento": d, "pe": pe,
                      "lado": "" if d < 0.005 else ("E" if cruz > 0 else "D"), "na_ponta": alem}
        andado += tamanho
    if melhor is None:
        raise ValueError("linha sem comprimento")
    return melhor
