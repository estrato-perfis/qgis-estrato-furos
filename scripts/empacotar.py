"""Gera dist/estrato_furos-<versão>.zip, pronto para enviar ao plugins.qgis.org.

    python scripts/empacotar.py

O ZIP tem uma única pasta (estrato_furos/) com o plugin, os README e a LICENSE, e nenhum __pycache__.
"""
import configparser
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PLUGIN = RAIZ / "estrato_furos"
LEIAMES = ("README.md", "README.en.md", "README.es.md")
IMAGENS = "https://raw.githubusercontent.com/estrato-perfis/qgis-estrato-furos/main/imagens/"


def main():
    meta = configparser.ConfigParser(interpolation=None)
    meta.read(PLUGIN / "metadata.txt", encoding="utf-8")
    versao = meta["general"]["version"]
    if "PREENCHER" in meta["general"]["email"] or "ORGANIZACAO" in meta["general"]["repository"]:
        print("AVISO: o metadata.txt ainda tem PREENCHER (email) e/ou ORGANIZACAO (URLs). Troque antes de enviar ao plugins.qgis.org.", file=sys.stderr)
    destino = RAIZ / "dist" / f"estrato_furos-{versao}.zip"
    destino.parent.mkdir(exist_ok=True)
    arquivos = [p for p in sorted(PLUGIN.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")]
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for p in arquivos:
            z.write(p, Path("estrato_furos") / p.relative_to(PLUGIN))
        z.write(RAIZ / "LICENSE", "estrato_furos/LICENSE")
        for nome in LEIAMES:  # no ZIP não vão as imagens: os README apontam para as do GitHub
            texto = (RAIZ / nome).read_text(encoding="utf-8").replace("](imagens/", f"]({IMAGENS}")
            z.writestr(f"estrato_furos/{nome}", texto)
    print(f"Gerado: {destino} ({destino.stat().st_size} bytes, {len(arquivos) + 1 + len(LEIAMES)} arquivos)")


if __name__ == "__main__":
    main()
