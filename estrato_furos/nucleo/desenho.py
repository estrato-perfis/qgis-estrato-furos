# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Desenho simples (SVG) dos furos na linha da seção: posição, cota, profundidade e NA. Sem camadas e sem interpretação."""

from __future__ import annotations

import math
import re
from html import escape

from .i18n import _, fmt
from .potenciometria import casas_do_passo, equidistancia_automatica, niveis

LARGURA, ESQUERDA, DIREITA, TOPO = 1000, 78, 40, 50
ALTURA_MIN, ALTURA_MAX = 220, 460
TINTA, CLARO, AZUL, TERRA = "#1d2530", "#d8dde3", "#1f6fb2", "#8a5a2b"


HALO = ' stroke="white" stroke-width="3" paint-order="stroke"'


def _texto(x, y, texto, tamanho=12, cor=TINTA, ancora="middle", extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{tamanho}" fill="{cor}" text-anchor="{ancora}"{extra}>{escape(str(texto))}</text>'


EXAGEROS = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100)


def altura_de_texto(tamanho):
    """1, 2 ou 5 x 10^k m, perto de 1/120 do tamanho do desenho."""
    if not tamanho > 0:
        return 1.0
    bruto = tamanho / 120
    base = 10.0 ** math.floor(math.log10(bruto))
    return min((base * m for m in (1, 2, 5, 10)), key=lambda p: abs(math.log(p / bruto)))


def pontas(nome):
    """As letras das duas pontas: "A-B" -> ("A", "B"); "Seção A-A'" -> ("A", "A'"). Outro nome não tem letras."""
    achado = re.search(r"(?:^|\s)([A-Z]\d?'?)\s*[-–—]\s*([A-Z]\d?['’´]?)$", str(nome).strip())
    return achado.groups() if achado else ("", "")


def secao_svg(comprimento, furos, exagero=0.0, nome="", dobras=()):
    """furos: dicionários com nome, distancia, topo (cota, m), prof (m ou None), cota_na (m ou None) e seco. dobras: distâncias dos vértices do meio.

    Devolve (svg, exagero vertical usado).
    """
    furos = sorted(furos, key=lambda f: f["distancia"])
    largura_util = LARGURA - ESQUERDA - DIREITA
    escala_x = largura_util / comprimento
    alto = max(f["topo"] for f in furos)
    baixo = min(min(f["topo"] - (f["prof"] or 0), f["topo"] if f["cota_na"] is None else f["cota_na"]) for f in furos)
    alto = max([alto] + [f["cota_na"] for f in furos if f["cota_na"] is not None])
    if alto - baixo < 0.5:
        baixo = alto - 0.5
    folga = (alto - baixo) * 0.06
    alto, baixo = alto + folga, baixo - folga
    if exagero > 0:
        escala_y = escala_x * exagero
    else:
        altura = min(ALTURA_MAX, max(ALTURA_MIN, (alto - baixo) * escala_x))
        escala_y = altura / (alto - baixo)
        # Número redondo, para a escala vertical poder ser dita no relatório.
        escala_y = escala_x * max((e for e in EXAGEROS if e <= escala_y / escala_x + 1e-9), default=1)
    altura = (alto - baixo) * escala_y

    # Nome e afastamento em fileiras, para furos próximos não escreverem um em cima do outro.
    fileiras, fila = [], {}
    for f in furos:
        x, meia = ESQUERDA + f["distancia"] * escala_x, max(28, 4.2 * len(f["nome"]))
        k = next((i for i, fim in enumerate(fileiras) if x - meia > fim), len(fileiras))
        if k == len(fileiras):
            fileiras.append(0.0)
        fileiras[k] = x + meia
        fila[id(f)] = k
    posicoes = [f["distancia"] * escala_x for f in furos]
    # Só com espaço dos dois lados os números cabem junto do furo sem invadir o vizinho.
    folgados = {id(f) for i, f in enumerate(furos) if all(abs(posicoes[i] - p) >= 58 for k, p in enumerate(posicoes) if k != i)}
    topo = TOPO + 16 * (len(fileiras) - 1) + (16 if folgados else 0)
    altura += 18 if folgados else 0  # lugar para a profundidade escrita embaixo do furo mais fundo
    total = topo + altura + 56

    def px(d):
        return ESQUERDA + d * escala_x

    def py(cota):
        return topo + (alto - cota) * escala_y

    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {LARGURA} {total:.0f}" width="100%" font-family="Arial, Helvetica, sans-serif" role="img">',
         f'<rect width="{LARGURA}" height="{total:.0f}" fill="white"/>']
    passo = equidistancia_automatica(baixo, alto, max(3, altura / 45))
    for cota in niveis(baixo, alto, passo):
        s.append(f'<line x1="{ESQUERDA}" y1="{py(cota):.1f}" x2="{LARGURA - DIREITA}" y2="{py(cota):.1f}" stroke="{CLARO}" stroke-width="0.8"/>')
        s.append(_texto(ESQUERDA - 8, py(cota) + 4, fmt(cota, casas_do_passo(passo)), 12, ancora="end"))
    passo = equidistancia_automatica(0, comprimento, 9)
    base = topo + altura
    for d in niveis(0, comprimento, passo):
        s.append(f'<line x1="{px(d):.1f}" y1="{base:.1f}" x2="{px(d):.1f}" y2="{base + 6:.1f}" stroke="{TINTA}"/>')
        s.append(_texto(px(d), base + 20, fmt(d, casas_do_passo(passo))))
    s.append(f'<path d="M{ESQUERDA} {topo:.1f}V{base:.1f}H{LARGURA - DIREITA}" fill="none" stroke="{TINTA}"/>')
    s.append(_texto(ESQUERDA + largura_util / 2, base + 42, _("Distância na linha da seção (m)"), 13))
    meio = topo + altura / 2
    s.append(_texto(18, meio, _("Cota (m)"), 13, extra=f' transform="rotate(-90 18 {meio:.1f})"'))
    for letra, x in zip(pontas(nome), (ESQUERDA, LARGURA - DIREITA)):
        if letra:
            s.append(_texto(x, topo - 8, letra, 16, extra=' font-weight="bold"'))
    for d in dobras:
        s.append(f'<line x1="{px(d):.1f}" y1="{topo:.1f}" x2="{px(d):.1f}" y2="{base:.1f}" stroke="#8a8f98" stroke-width="1" stroke-dasharray="2 4"/>')
        s.append(_texto(px(d) + 4, base - 6, _("dobra"), 11, "#55606d", "start"))
    if len(furos) > 1:
        s.append('<path d="M' + " L".join(f"{px(f['distancia']):.1f} {py(f['topo']):.1f}" for f in furos)
                 + f'" fill="none" stroke="{TERRA}" stroke-width="1.2" stroke-dasharray="5 4"/>')
    for f in furos:
        x, y, com_valores = px(f["distancia"]), py(f["topo"]), id(f) in folgados
        linha_nome = 20 + 16 * fila[id(f)]
        s.append(f'<line x1="{x:.1f}" y1="{linha_nome + (20 if com_valores else 5)}" x2="{x:.1f}" y2="{y:.1f}" stroke="{CLARO}" stroke-width="0.8"/>')
        s.append(_texto(x, linha_nome, f["nome"], 13, extra=' font-weight="bold"'))
        if com_valores:
            s.append(_texto(x, linha_nome + 15, fmt(f["topo"]), 11, "#55606d", extra=HALO))
        if f["prof"]:
            fundo = py(f["topo"] - f["prof"])
            s.append(f'<rect x="{x - 4:.1f}" y="{y:.1f}" width="8" height="{fundo - y:.1f}" fill="#f1e6d6" stroke="{TINTA}" stroke-width="1.1"/>')
            if com_valores:
                s.append(_texto(x, fundo + 13, _("{p} m", p=fmt(f["prof"])) + (" " + _("(seco)") if f.get("seco") else ""), 11, "#55606d", extra=HALO))
        else:
            s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="white" stroke="{TINTA}" stroke-width="1.3"/>')
        if f["cota_na"] is not None:
            # O triângulo fica em cima do próprio furo, para não parecer do vizinho.
            na = py(f["cota_na"])
            s.append(f'<path d="M{x - 7:.1f} {na:.1f}h14M{x - 4:.1f} {na - 7:.1f}h8l-4 7z" fill="{AZUL}" stroke="{AZUL}" stroke-width="1.4"/>')
            if com_valores:
                s.append(_texto(x + 10, na + 1, fmt(f["cota_na"]), 11, AZUL, "start", HALO))
    s.append("</svg>")
    return "".join(s), escala_y / escala_x


def secao_no_dxf(dxf, x0, comprimento, furos, exagero, nome, altura, dobras=()):
    """A mesma seção em DXF. X = x0 + distância na linha; Y = cota vezes o exagero (com 1, Y é a própria cota)."""
    c = {k: dxf.camada(nome, cor) for k, nome, cor in (
        ("FURO", _("SECAO_FURO"), 7), ("NOME", _("SECAO_NOME"), 7), ("COTA", _("SECAO_COTA"), 30), ("PROFUNDIDADE", _("SECAO_PROFUNDIDADE"), 94),
        ("NA", _("SECAO_NA"), 5), ("BOCAS", _("SECAO_BOCAS"), 34), ("EIXO", _("SECAO_EIXO"), 8), ("AFASTAMENTO", _("SECAO_AFASTAMENTO"), 8))}
    alto = max([f["topo"] for f in furos] + [f["cota_na"] for f in furos if f["cota_na"] is not None])
    baixo = min(min(f["topo"] - (f["prof"] or 0), f["topo"] if f["cota_na"] is None else f["cota_na"]) for f in furos)
    # O que já ocupa o desenho: as colunas dos furos e os textos escritos (x0, y0, x1, y1).
    meia = altura * 0.35
    colunas = [(x0 + f["distancia"] - meia, (f["topo"] - (f["prof"] or 0)) * exagero, x0 + f["distancia"] + meia, f["topo"] * exagero) for f in furos]
    escritos = []

    def livre(caixa, menos=None):
        return not any(caixa[0] < o[2] and o[0] < caixa[2] and caixa[1] < o[3] and o[1] < caixa[3] for o in escritos + [k for k in colunas if k is not menos])

    # Furos juntos: a cota do NA vai para baixo do nome do furo, porque ao lado da coluna parece ser do vizinho.
    folga = min((abs(a["distancia"] - b["distancia"]) for a, b in zip(furos, furos[1:])), default=math.inf)
    com_na = [f for f in furos if f["cota_na"] is not None]
    na_em_cima = bool(com_na) and folga < altura * 1.6 + 0.63 * altura * max(len(fmt(f["cota_na"])) for f in com_na)
    mais = 1.0 if na_em_cima else 0.0
    degraus, fundos = [], []
    for i, f in enumerate(furos):
        x, y = x0 + f["distancia"], f["topo"] * exagero
        # Furos vizinhos muito juntos: os textos de cima sobem em degraus, e os de baixo descem até não cobrir o vizinho.
        degraus.append(i % 3 if len(furos) > 1 and min(abs(f["distancia"] - g["distancia"]) for g in furos if g is not f) < altura * 7 else 0)
        largura = max(0.45 * altura * len(f["nome"]), 0.32 * altura * len(fmt(f["topo"])))
        escritos.append((x - largura, y + altura * (0.6 + (4.0 + mais) * degraus[-1]), x + largura, y + altura * (3.9 + mais + (4.0 + mais) * degraus[-1])))
        if not f["prof"]:
            fundos.append(None)
            continue
        texto = _("{p} m", p=fmt(f["prof"])) + (" " + _("(seco)") if f.get("seco") else "")
        largura, y_texto = altura * 0.7 * 0.45 * len(texto), colunas[i][1] - altura * 0.9
        for _vez in range(60):
            if livre((x - largura, y_texto - altura * 0.45, x + largura, y_texto + altura * 0.45), colunas[i]):
                break
            y_texto -= altura * 0.95
        escritos.append((x - largura, y_texto - altura * 0.45, x + largura, y_texto + altura * 0.45))
        fundos.append((texto, y_texto))

    passo = equidistancia_automatica(baixo, max(alto, baixo + 0.5), 8)
    y0 = min([math.floor(baixo / passo - 0.2) * passo * exagero] + [t[1] - altura for t in fundos if t])  # o eixo fica abaixo de todos os textos
    y1 = max([alto * exagero + altura * 5] + [k[3] for k in escritos]) + altura
    dxf.polilinha(c["EIXO"], [(x0, y1), (x0, y0), (x0 + comprimento, y0)])
    for cota in niveis(min(baixo - passo, y0 / exagero), alto + 1e-9, passo):
        if cota * exagero >= y0:
            dxf.polilinha(c["EIXO"], [(x0 - altura * 0.6, cota * exagero), (x0, cota * exagero)])
            dxf.texto(c["EIXO"], x0 - altura * 4.5, cota * exagero - altura * 0.4, altura * 0.8, fmt(cota, casas_do_passo(passo)))
    passo = equidistancia_automatica(0, comprimento, 9)
    for d in niveis(0, comprimento, passo):
        dxf.polilinha(c["EIXO"], [(x0 + d, y0), (x0 + d, y0 - altura * 0.6)])
        dxf.texto(c["EIXO"], x0 + d, y0 - altura * 1.6, altura * 0.8, fmt(d, casas_do_passo(passo)), meio=True)
    dxf.texto(c["NOME"], x0, y0 - altura * 4, altura * 1.2, nome)
    vezes = fmt(exagero, 0 if exagero == int(exagero) else 1)
    dxf.texto(c["EIXO"], x0, y0 - altura * 5.6, altura * 0.8, _("X = distância na linha (m). Y = cota (m) x {v}.", v=vezes) if not x0
              else _("X = {x0} + distância na linha (m). Y = cota (m) x {v}.", x0=fmt(x0, 0), v=vezes))
    for letra, x in zip(pontas(nome), (x0, x0 + comprimento)):
        if letra:
            dxf.texto(c["NOME"], x, y1 + altura, altura * 1.5, letra, meio=True)
    for d in dobras:
        y = y0
        while y < y1:  # tracejada, para não parecer furo nem contato
            dxf.polilinha(c["EIXO"], [(x0 + d, y), (x0 + d, min(y + altura, y1))])
            y += altura * 2
        dxf.texto(c["EIXO"], x0 + d + altura * 0.4, y0 + altura * 0.4, altura * 0.8, _("dobra"))
    if len(furos) > 1:
        dxf.polilinha(c["BOCAS"], [(x0 + f["distancia"], f["topo"] * exagero) for f in furos])
    for f, coluna, degrau, embaixo in zip(furos, colunas, degraus, fundos):
        x, y, fundo = x0 + f["distancia"], coluna[3], coluna[1]
        if embaixo:
            dxf.polilinha(c["FURO"], [(x - meia, y), (x + meia, y), (x + meia, fundo), (x - meia, fundo), (x - meia, y)])
            dxf.texto(c["PROFUNDIDADE"], x, embaixo[1], altura * 0.7, embaixo[0], meio=True)
            if fundo - embaixo[1] > altura * 1.5:  # texto longe: um traço liga ao furo
                dxf.polilinha(c["PROFUNDIDADE"], [(x, fundo), (x, embaixo[1] + altura * 0.45)])
        else:
            dxf.circulo(c["FURO"], x, y, meia)
        dxf.texto(c["NOME"], x, y + altura * (3.3 + mais + (4.0 + mais) * degrau), altura, f["nome"], meio=True)
        dxf.texto(c["COTA"], x, y + altura * (2.0 + mais + (4.0 + mais) * degrau), altura * 0.7, fmt(f["topo"]), meio=True)
        dxf.texto(c["AFASTAMENTO"], x, y + altura * (1.0 + (4.0 + mais) * degrau), altura * 0.6, _("a {d} m", d=fmt(f["afastamento"], 1)), meio=True)
        if f["cota_na"] is not None:
            na, valor, h = f["cota_na"] * exagero, fmt(f["cota_na"]), altura * 0.7
            dxf.polilinha(c["NA"], [(x - altura * 0.8, na), (x + altura * 0.8, na)])
            dxf.polilinha(c["NA"], [(x, na), (x - altura * 0.4, na + altura * 0.7), (x + altura * 0.4, na + altura * 0.7), (x, na)])
            if na_em_cima:
                dxf.texto(c["NA"], x, y + altura * (1.95 + (4.0 + mais) * degrau), h, _("NA") + " " + valor, meio=True)
                continue
            longo = h * 0.9 * len(valor)
            lados = [(xt, na - h * 0.4, xt + longo, na + h * 0.6) for xt in (x + altura, x - altura - longo)]
            caixa = next((k for k in lados if k[0] > x0 + altura * 0.1 and livre(k)), lados[0])  # nem sobre os números do eixo
            escritos.append(caixa)
            dxf.texto(c["NA"], caixa[0], caixa[1], h, valor)


def pagina_html(titulo, blocos, avisos, rodape, idioma_da_pagina):
    """blocos: [(título da seção, svg ou None, exagero, linhas da tabela, legenda)]. Página sozinha, sem nada da internet."""
    p = [f'<!DOCTYPE html><html lang="{idioma_da_pagina}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(titulo)}</title><style>'
         "body{font:15px/1.5 Arial,Helvetica,sans-serif;color:#1d2530;max-width:1060px;margin:24px auto;padding:0 16px}h1{font-size:22px}h2{font-size:18px;margin-top:32px}"
         "table{border-collapse:collapse;margin:14px 0;width:100%}th,td{border-bottom:1px solid #d8dde3;padding:5px 8px;text-align:right}th:first-child,td:first-child{text-align:left}"
         "th{background:#f4f6f8}.aviso{background:#fff4d6;border-left:4px solid #d99a00;padding:6px 12px;margin:6px 0}.nota{color:#55606d;font-size:13px}"
         "@media print{body{margin:0;max-width:none}}</style></head><body>", f"<h1>{escape(titulo)}</h1>"]
    p += [f'<p class="aviso">{escape(a)}</p>' for a in avisos]
    cabecalho = [_("Furo"), _("Distância (m)"), _("Afastamento (m)"), _("Lado"), _("Cota (m)"), _("Profundidade (m)"), _("NA (m)"), _("Cota do NA (m)")]
    for nome, svg, legenda, linhas in blocos:
        p.append(f"<h2>{escape(nome)}</h2>")
        if svg:
            p.append(svg)
        p.append(f'<p class="nota">{escape(legenda)}</p>')
        p.append("<table><thead><tr>" + "".join(f"<th>{escape(c)}</th>" for c in cabecalho) + "</tr></thead><tbody>")
        p += ["<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in linha) + "</tr>" for linha in linhas]
        p.append("</tbody></table>")
    p.append(f'<p class="nota">{rodape}</p></body></html>')
    return "\n".join(p)
