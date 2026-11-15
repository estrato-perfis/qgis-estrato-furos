"""Copia utm.py e hidraulica.py da biblioteca geotecnia-br para o núcleo do plugin (monorepo estrato-opensource).

    python scripts/sincronizar_nucleo.py
"""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
LIB = RAIZ.parent / "geotecnia-br" / "python" / "geotecnia_br"
DESTINO = RAIZ / "estrato_furos" / "nucleo"

for nome in ("utm", "hidraulica"):
    origem = LIB / f"{nome}.py"
    cabecalho = (
        f"# Cópia da biblioteca geotecnia-br (MIT), em geotecnia-br/python/geotecnia_br/{nome}.py.\n"
        "# Não edite aqui: rode scripts/sincronizar_nucleo.py depois de mudar a biblioteca.\n"
    )
    (DESTINO / f"{nome}.py").write_text(cabecalho + origem.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    print("Copiado:", nome)
