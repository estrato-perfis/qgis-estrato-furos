# Estrato: furos e poços (plugin do QGIS). Licença GPL-2.0-or-later.
"""Tradução sem arquivo binário: o texto em português é a chave; `traducoes/en.json` e `traducoes/es.json` trazem o resto.

Python puro, para o núcleo (testado sem o QGIS) e a interface usarem a mesma função. Texto sem tradução sai em português.
"""

from __future__ import annotations

import json
import os

PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "traducoes")
IDIOMAS = ("pt", "en", "es")
_estado = {"idioma": "pt", "textos": {}}


def idioma_de(locale):
    """'pt_BR' -> pt; 'es_AR' -> es; o resto -> en. Vazio -> pt."""
    base = str(locale or "pt").replace("-", "_").split("_")[0].lower()
    return base if base in ("pt", "es") else "en"


def definir_idioma(locale):
    idioma = idioma_de(locale)
    textos = {}
    if idioma != "pt":
        with open(os.path.join(PASTA, f"{idioma}.json"), encoding="utf-8") as arquivo:
            textos = json.load(arquivo)
    _estado["idioma"], _estado["textos"] = idioma, textos
    return idioma


def idioma():
    return _estado["idioma"]


def _(texto, /, **valores):
    traduzido = _estado["textos"].get(texto) or texto
    return traduzido.format(**valores) if valores else traduzido


def dia_escrito(d):
    """10/03/2026; em inglês, 2026-03-10, que não deixa dúvida entre dia e mês."""
    return d.isoformat() if idioma() == "en" else d.strftime("%d/%m/%Y")


def fmt(valor, casas=2):
    """Número com o decimal do idioma (vírgula em português e espanhol), sem separador de milhar e sem '-0,00'."""
    texto = f"{valor:.{casas}f}"
    if float(texto) == 0:
        texto = f"{0:.{casas}f}"
    return texto if _estado["idioma"] == "en" else texto.replace(".", ",")
