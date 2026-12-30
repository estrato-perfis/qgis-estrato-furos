"""Lista os textos da interface e diz quais faltam em cada tradução.

    python scripts/textos.py            resumo do que falta
    python scripts/textos.py --listar   todos os textos, em JSON
"""
import ast
import json
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "estrato_furos"
# Textos que chegam à função de tradução por variável.
INDIRETOS = ("Norte", "Nordeste", "Leste", "Sudeste", "Sul", "Sudoeste", "Oeste", "Noroeste", "Cota", "NA", "Carga", "Prof.")


def textos():
    achados = dict.fromkeys(INDIRETOS)
    for arquivo in sorted(PLUGIN.rglob("*.py")):
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "_" and no.args and isinstance(no.args[0], ast.Constant):
                achados[no.args[0].value] = None
    return list(achados)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--listar" in sys.argv:
        print(json.dumps(textos(), ensure_ascii=False, indent=0))
    for idioma in ("en", "es"):
        prontos = json.loads((PLUGIN / "traducoes" / f"{idioma}.json").read_text(encoding="utf-8"))
        faltam, sobram = [t for t in textos() if t not in prontos], [t for t in prontos if t not in textos()]
        print(idioma, "faltam", len(faltam), "sobram", len(sobram), file=sys.stderr)
