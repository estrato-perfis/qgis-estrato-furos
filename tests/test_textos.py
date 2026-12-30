"""Traduções completas, com os mesmos campos entre chaves, e páginas de ajuda com a mesma estrutura."""
import json
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts")]

from estrato_furos.nucleo import csv_pocos, i18n  # noqa: E402
from textos import textos  # noqa: E402

PLUGIN = RAIZ / "estrato_furos"


@pytest.fixture(autouse=True)
def volta_ao_portugues():
    yield
    i18n.definir_idioma("pt_BR")


@pytest.mark.parametrize("idioma", ["en", "es"])
def test_traducoes_completas(idioma):
    prontos = json.loads((PLUGIN / "traducoes" / f"{idioma}.json").read_text(encoding="utf-8"))
    assert set(prontos) == set(textos())
    for original, traduzido in prontos.items():
        assert traduzido.strip(), original
        assert sorted(re.findall(r"\{\w+\}", original)) == sorted(re.findall(r"\{\w+\}", traduzido)), original


@pytest.mark.parametrize("idioma", ["en", "es"])
def test_ajuda_com_a_mesma_estrutura(idioma):
    paginas = sorted((PLUGIN / "ajuda" / "pt").glob("*.html"))
    assert len(paginas) == 5
    for p in paginas:
        outra = (PLUGIN / "ajuda" / idioma / p.name).read_text(encoding="utf-8")
        original = p.read_text(encoding="utf-8")
        assert re.findall(r"</?h3|</?ul|</?ol|</?p|href=\"[^\"]*\"", original) == re.findall(r"</?h3|</?ul|</?ol|</?p|href=\"[^\"]*\"", outra), p.name
        assert outra != original


def test_idioma_e_numeros():
    assert [i18n.idioma_de(x) for x in ("pt_BR", "pt_PT", "es_AR", "en_US", "de", "", None)] == ["pt", "pt", "es", "en", "en", "pt", "pt"]
    assert i18n.fmt(-0.001) == "0,00" and i18n.fmt(97.5) == "97,50"
    i18n.definir_idioma("en_US")
    assert i18n.fmt(97.5) == "97.50"
    with pytest.raises(csv_pocos.ErroCsv) as erro:
        csv_pocos.carregar("")
    assert "empty" in str(erro.value).lower()


def test_metadados():
    import configparser
    m = configparser.ConfigParser(interpolation=None)
    m.read(PLUGIN / "metadata.txt", encoding="utf-8")
    g = m["general"]
    assert g["name"] == "Estrato: furos e poços" and g["experimental"] == "False" and g["qgisMinimumVersion"] == "3.22"
    assert g["version"] in g["changelog"].splitlines()[0] and g["version"] in (RAIZ / "CITATION.cff").read_text(encoding="utf-8")
