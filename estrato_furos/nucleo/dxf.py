# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Escritor de DXF R12 (o formato que todo CAD abre), em Python puro. Coordenadas reais, em metros."""

from __future__ import annotations

import math
import re
import unicodedata

CORES = {"vermelho": 1, "amarelo": 2, "verde": 3, "ciano": 4, "azul": 5, "magenta": 6, "branco": 7, "cinza": 8, "laranja": 30, "verde_escuro": 94, "azul_claro": 150}


def nome_de_camada(texto):
    """R12 só aceita letras sem acento, números, "_", "-" e "$", até 31 caracteres."""
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii").upper()
    return re.sub(r"[^A-Z0-9_$-]+", "_", t).strip("_")[:31] or "0"


def _texto(valor):
    """Uma linha só; o que não cabe no Windows-1252 vira o código do CAD (\\U+XXXX)."""
    t = " ".join(str(valor).split())
    return "".join(c if _cabe(c) else f"\\U+{ord(c):04X}" for c in t if ord(c) <= 0xFFFF)[:250]


def _cabe(c):
    try:
        c.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def arrumar_rotulos(blocos, altura):
    """Posição de cada bloco de texto ao lado do seu ponto, sem um cobrir o outro quando dá.

    blocos: [(x, y, letras da linha maior, número de linhas)]. Devolve [(x, y, longe)] do começo da primeira linha;
    longe: o texto não ficou encostado no ponto e precisa de uma linha de chamada.
    """
    celula, grade = altura * 12, {}

    def celulas(c):
        for i in range(math.floor(c[0] / celula), math.floor(c[2] / celula) + 1):
            for j in range(math.floor(c[1] / celula), math.floor(c[3] / celula) + 1):
                yield i, j

    def ocupar(c):
        for k in celulas(c):
            grade.setdefault(k, []).append(c)

    def batidas(c, proprio):
        vistos = {o for k in celulas(c) for o in grade.get(k, ()) if o != proprio}
        return sum(max(0.0, min(c[2], o[2]) - max(c[0], o[0])) * max(0.0, min(c[3], o[3]) - max(c[1], o[1])) for o in vistos)
    marcas = [(x - altura / 2, y - altura / 2, x + altura / 2, y + altura / 2) for x, y, _n, _k in blocos]
    for m in marcas:
        ocupar(m)
    saida = []
    for (x, y, letras, linhas), marca in zip(blocos, marcas):
        largura, alto = letras * altura * 0.7, altura * (1.3 + 1.35 * (linhas - 1))
        opcoes = []
        for dy in (altura * 0.3, altura * 0.3 + alto, -altura * 1.6, altura * 0.3 + 2 * alto, -altura * 1.6 - alto):
            opcoes += [(x + altura, y + dy), (x - altura - largura, y + dy)]
        caixas = [(a, b + altura * 1.1 - alto, a + largura, b + altura * 1.1) for a, b in opcoes]
        i = min(range(len(opcoes)), key=lambda k: (round(batidas(caixas[k], marca), 6), k))
        ocupar(caixas[i])
        saida.append((*opcoes[i], i > 1))
    return saida


class Dxf:
    def __init__(self):
        self.camadas, self._corpo = {}, []
        self._xs, self._ys = [], []

    def camada(self, nome, cor=7):
        nome = nome_de_camada(nome)
        self.camadas.setdefault(nome, cor)
        return nome

    def _escreve(self, *pares):
        for codigo, valor in pares:
            self._corpo.append(f"{codigo:>3}\n{valor:.4f}\n" if isinstance(valor, float) else f"{codigo:>3}\n{valor}\n")

    def _cresce(self, x, y):
        self._xs.append(x)
        self._ys.append(y)

    def ponto(self, camada, x, y, z=0.0):
        self._cresce(x, y)
        self._escreve((0, "POINT"), (8, camada), (10, float(x)), (20, float(y)), (30, float(z)))

    def circulo(self, camada, x, y, raio, z=0.0):
        self._cresce(x, y)
        self._escreve((0, "CIRCLE"), (8, camada), (10, float(x)), (20, float(y)), (30, float(z)), (40, float(raio)))

    def texto(self, camada, x, y, altura, valor, angulo=0.0, meio=False):
        self._cresce(x, y)
        self._escreve((0, "TEXT"), (8, camada), (10, float(x)), (20, float(y)), (30, 0.0), (40, float(altura)), (1, _texto(valor)))
        if angulo:
            self._escreve((50, float(angulo)))
        if meio:
            self._escreve((72, 1), (11, float(x)), (21, float(y)), (31, 0.0), (73, 2))

    def polilinha(self, camada, vertices, z=0.0):
        fechada = len(vertices) > 3 and vertices[0] == vertices[-1]
        pts = vertices[:-1] if fechada else vertices
        self._escreve((0, "POLYLINE"), (8, camada), (66, 1), (10, 0.0), (20, 0.0), (30, float(z)), (70, 1 if fechada else 0))
        for x, y in pts:
            self._cresce(x, y)
            self._escreve((0, "VERTEX"), (8, camada), (10, float(x)), (20, float(y)), (30, float(z)))
        self._escreve((0, "SEQEND"), (8, camada))

    def bytes(self):
        corpo, self._corpo = self._corpo, []
        self._escreve((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$DWGCODEPAGE"), (3, "ANSI_1252"))
        if self._xs:
            self._escreve((9, "$EXTMIN"), (10, float(min(self._xs))), (20, float(min(self._ys))), (30, 0.0),
                          (9, "$EXTMAX"), (10, float(max(self._xs))), (20, float(max(self._ys))), (30, 0.0))
        self._escreve((9, "$PDMODE"), (70, 34), (9, "$PDSIZE"), (40, 0.0), (0, "ENDSEC"))
        self._escreve((0, "SECTION"), (2, "TABLES"),
                      (0, "TABLE"), (2, "LTYPE"), (70, 1), (0, "LTYPE"), (2, "CONTINUOUS"), (70, 64), (3, "Solid line"), (72, 65), (73, 0), (40, 0.0), (0, "ENDTAB"),
                      (0, "TABLE"), (2, "LAYER"), (70, len(self.camadas) + 1),
                      (0, "LAYER"), (2, "0"), (70, 0), (62, 7), (6, "CONTINUOUS"))
        for nome, cor in self.camadas.items():
            self._escreve((0, "LAYER"), (2, nome), (70, 0), (62, cor), (6, "CONTINUOUS"))
        self._escreve((0, "ENDTAB"),
                      (0, "TABLE"), (2, "STYLE"), (70, 1), (0, "STYLE"), (2, "STANDARD"), (70, 0), (40, 0.0), (41, 1.0), (50, 0.0), (71, 0), (42, 2.5), (3, "arial.ttf"), (4, ""), (0, "ENDTAB"),
                      (0, "ENDSEC"), (0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
        cabeca, self._corpo = self._corpo, corpo
        return ("".join(cabeca) + "".join(corpo) + "  0\nENDSEC\n  0\nEOF\n").replace("\n", "\r\n").encode("cp1252")
