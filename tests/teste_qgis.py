"""Teste do plugin dentro do QGIS, sem interface. O mesmo arquivo roda no QGIS 3 e no QGIS 4.

    "C:\\Program Files\\QGIS 3.40.15\\bin\\python-qgis-ltr.bat" tests\\teste_qgis.py [resultados.json]

Usa só dados fictícios. Sai com código 0 se tudo passou. Com um caminho, grava os números, para comparar uma versão com a outra.
"""
import json
import math
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from qgis.core import (  # noqa: E402
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingFeedback,
    QgsProject,
    QgsVectorLayer,
)

if os.name == "nt":
    QgsApplication.setPrefixPath(os.environ.get("QGIS_PREFIX_PATH", "C:/Program Files/QGIS 3.40.15/apps/qgis-ltr"), True)
app = QgsApplication([], False)
app.initQgis()
for pasta in (os.path.join(QgsApplication.prefixPath(), "python", "plugins"), os.path.join(QgsApplication.pkgDataPath(), "python", "plugins")):
    sys.path.append(pasta)
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()
import estrato_furos  # noqa: E402
from estrato_furos.nucleo import i18n  # noqa: E402

plugin = estrato_furos.classFactory(None)
i18n.definir_idioma("pt_BR")
plugin.initProcessing()
EXEMPLOS = os.path.join(RAIZ, "estrato_furos", "exemplos")
numeros, falhas = {}, []
tmp = tempfile.mkdtemp(prefix="estrato-")


class Feedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__(False)
        self.avisos, self.infos = [], []

    def pushWarning(self, msg):  # noqa: N802
        self.avisos.append(msg)

    def pushInfo(self, msg):  # noqa: N802
        self.infos.append(msg)

    def pushFormattedMessage(self, html, text):  # noqa: N802
        self.infos.append(text)


def confere(condicao, mensagem):
    print("ok:" if condicao else "FALHOU:", mensagem)
    if not condicao:
        falhas.append(mensagem)


def perto(a, b, tol=1e-6):
    return a is not None and abs(a - b) <= tol


def rodar(nome, **p):
    fb = Feedback()
    return processing.run(f"estrato_furos:{nome}", p, feedback=fb), fb


def recusa(trecho, nome, **p):
    try:
        rodar(nome, **p)
        confere(False, f"{nome} deveria recusar: {trecho}")
    except QgsProcessingException as e:
        confere(trecho in str(e) and "Traceback" not in str(e), f"{nome} recusa com mensagem clara: {str(e)[:110]!r}")


def arquivo(nome, texto, cod="utf-8"):
    caminho = os.path.join(tmp, nome)
    with open(caminho, "wb") as a:
        a.write(texto.encode(cod))
    return caminho


ids = {a.id().split(":")[1] for a in QgsApplication.processingRegistry().providerById("estrato_furos").algorithms()}
confere(ids == {"carregar_csv", "gradiente_tres_pocos", "mapa_potenciometrico", "furos_na_secao", "exportar_dxf"}, "os cinco algoritmos na Caixa de Ferramentas")

# ---- 1. O que a 0.1.0 fazia continua igual ----
r, fb = rodar("carregar_csv", ENTRADA=os.path.join(EXEMPLOS, "pocos-ficticios.csv"), SEPARADOR=0, SAIDA="memory:")
camada = r["SAIDA"]
confere(camada.featureCount() == 4 and camada.crs().authid() == "EPSG:31982", "exemplo antigo: 4 pontos em EPSG:31982")
confere(camada.fields().names()[:10] == ["nome", "e", "n", "fuso", "hemisferio", "cota_boca", "prof_na", "data", "carga_hidraulica", "fuso_orig"], "os dez campos da 0.1.0, na mesma ordem")
por_nome = {f["nome"]: f for f in camada.getFeatures()}
pm1 = por_nome["PM-01"]
confere(perto(pm1.geometry().asPoint().x(), 741816.18) and perto(pm1.geometry().asPoint().y(), 6944710.16), "geometria de PM-01")
confere([round(por_nome[n]["carga_hidraulica"], 3) for n in sorted(por_nome)] == [97.5, 97.0, 97.0, 97.0], "cargas 97,5 / 97,0 / 97,0 / 97,0")
confere(pm1["data"].toString("yyyy-MM-dd") == "2026-11-12" and not fb.avisos, "data lida e nenhum aviso no arquivo limpo")
confere(sum("utm_source=plugin-qgis" in i for i in fb.infos) == 1 and not any("PM-" in i for i in fb.infos if "utm_" in i), "uma linha com o link do Estrato, sem dado do arquivo")
recusa("exatamente 3", "gradiente_tres_pocos", ENTRADA=camada, CAMPO_CARGA="carga_hidraulica", SAIDA="memory:")
QgsProject.instance().addMapLayer(camada)
camada.selectByIds([por_nome[n].id() for n in ("PM-01", "PM-02", "PM-03")])
g, fb = rodar("gradiente_tres_pocos", ENTRADA=QgsProcessingFeatureSourceDefinition(camada.id(), True), CAMPO_CARGA="carga_hidraulica", CAMPO_NOME="nome", CAMPO_DATA="data", COMPRIMENTO=0.0, SAIDA="memory:")
confere(perto(g["GRADIENTE"], 0.0070710678, 1e-8) and perto(g["AZIMUTE"], 45.0) and g["SENTIDO"] == "Nordeste (45°)", "gradiente 0,00707 m/m para Nordeste (45°)")
seta = next(g["SAIDA"].getFeatures())
v = seta.geometry().asPolyline()
confere(len(v) == 5 and v[1].x() > v[0].x() and perto(v[1].x() - v[0].x(), v[1].y() - v[0].y()), "a seta aponta para nordeste")
confere(g["SAIDA"].fields().names() == ["gradiente", "azimute", "sentido", "pocos", "carga_max", "carga_min"], "campos da seta iguais aos da 0.1.0")
numeros["gradiente3"] = [g["GRADIENTE"], g["AZIMUTE"]]

# ---- 2. CSV do Estrato e planilhas ----
cab = "Código;Categoria;Cliente;Projeto;Data;E (m);N (m);Fuso;Hemisfério;Latitude;Longitude;Cota (m);Profundidade (m);N.A. (m);Tipo de N.A.;Situação"
estrato = arquivo("pontos.csv", "\ufeff" + "\r\n".join([
    cab, "SP-01;Sondagem SPT;Cliente Fictício;Obra Fictícia;12/11/2026;741816,18;6944710,16;22;S;;;12,40;10,45;2,10;final;Revisado",
    "SP-02;Sondagem SPT;Cliente Fictício;Obra Fictícia;13/11/2026;741916,18;6944710,16;22;S;;;0,00;8,45;1,95;inicial;Rascunho"]) + "\r\n")
r, fb = rodar("carregar_csv", ENTRADA=estrato, SAIDA="memory:")
fs = {f["nome"]: f for f in r["SAIDA"].getFeatures()}
confere(perto(fs["SP-01"]["carga_hidraulica"], 10.30) and fs["SP-01"]["Cliente"] == "Cliente Fictício" and fs["SP-01"]["tipo_na"] == "final", "CSV do Estrato abre sem editar nada e leva as outras colunas")
confere(str(fs["SP-02"]["carga_hidraulica"]) in ("NULL", "None") and "0,00" in fs["SP-02"]["aviso"] and any("0,00" in a for a in fb.avisos), "cota 0,00 avisa e não vira carga")
confere(str(fs["SP-01"]["data"]) in ("NULL", "None") and fs["SP-01"]["data_furo"].toString("dd/MM/yyyy") == "12/11/2026", "a data do furo não entra como data da medição")
r, fb = rodar("carregar_csv", ENTRADA=estrato, COTA_ZERO=True, SAIDA="memory:")
confere(any(perto(f["carga_hidraulica"], -1.95) for f in r["SAIDA"].getFeatures()), "com a caixa marcada, a cota 0,00 vale")

from osgeo import gdal, ogr, osr  # noqa: E402

gdal.UseExceptions()
for ext, driver in ((".xlsx", "XLSX"), (".ods", "ODS")):
    caminho = os.path.join(tmp, "planilha" + ext)
    base = ogr.GetDriverByName(driver).CreateDataSource(caminho)
    capa = base.CreateLayer("Capa")
    capa.CreateField(ogr.FieldDefn("Relatório", ogr.OFTString))
    aba = base.CreateLayer("Furos")
    for n, t in (("Furo", ogr.OFTString), ("E (m)", ogr.OFTReal), ("N (m)", ogr.OFTReal), ("Cota (m)", ogr.OFTReal), ("NA (m)", ogr.OFTReal), ("Data", ogr.OFTDate)):
        aba.CreateField(ogr.FieldDefn(n, t))
    for i, (e, n, c, na) in enumerate(((741816.18, 6944710.16, 100.0, 2.5), (741916.18, 6944710.16, 99.5, 2.5)), 1):
        f = ogr.Feature(aba.GetLayerDefn())
        for k, val in enumerate((f"PM-{i}", e, n, c, na)):
            f.SetField(k, val)
        f.SetField(5, 2026, 11, 12, 0, 0, 0, 0)
        aba.CreateFeature(f)
    f = capa = aba = base = None
    recusa("fuso", "carregar_csv", ENTRADA=caminho, SAIDA="memory:")
    r, fb = rodar("carregar_csv", ENTRADA=caminho, FUSO=5, SAIDA="memory:")
    fs = list(r["SAIDA"].getFeatures())
    confere(len(fs) == 2 and perto(fs[0]["carga_hidraulica"], 97.5) and perto(fs[0]["e"], 741816.18) and fs[0]["data"].toString("yyyy-MM-dd") == "2026-11-12"
            and r["SAIDA"].crs().authid() == "EPSG:31982" and "Furos" in fb.infos[0], f"planilha {ext}: acha a aba certa, números e datas")
recusa("aba", "carregar_csv", ENTRADA=caminho, FUSO=5, ABA="Não existe", SAIDA="memory:")
recusa("planilha", "carregar_csv", ENTRADA=arquivo("falsa.xlsx", "isto não é uma planilha"), SAIDA="memory:")
recusa("vazio", "carregar_csv", ENTRADA=arquivo("vazio.csv", ""), SAIDA="memory:")
recusa("obrigatórias", "carregar_csv", ENTRADA=arquivo("outro.csv", "foo;bar\n1;2\n"), SAIDA="memory:")

r, fb = rodar("carregar_csv", ENTRADA=arquivo("dificil.csv", (
    "nome,E,N,fuso,hemisferio,cota_boca,prof_na,data\nPM-01,741816.18,6944710.16,22,S,100.0,2.5,2026-10-01\nPM-02,741916.18,6944710.16,22,S,99.5,2.5,2026-11-12\n"
    "PM-02,741916.18,6944710.16,22,S,99.5,2.5,2026-11-12\nPM-03,741816.18,6944810.16,22,S,,3.0,2026-11-12\nPM-04,203418.5,6944710.16,23,S,99.0,2.0,2026-11-12\n")), SEPARADOR=2, SAIDA="memory:")
texto = "\n".join(fb.avisos)
confere(all(t in texto for t in ("Campanhas misturadas", "sem nivelamento", "repetido", "mistura fusos")) and r["SAIDA"].featureCount() == 5, "avisa campanhas, falta de cota, repetido e fusos")
# Reprojeção de fuso conferida pelo PROJ, e não pela conta do plugin.
f4 = next(f for f in r["SAIDA"].getFeatures() if f["nome"] == "PM-04")
de, para = osr.SpatialReference(), osr.SpatialReference()
de.ImportFromEPSG(31983)
para.ImportFromEPSG(31982)
x, y, _z = osr.CoordinateTransformation(de, para).TransformPoint(203418.5, 6944710.16)
confere(perto(f4.geometry().asPoint().x(), x, 0.001) and perto(f4.geometry().asPoint().y(), y, 0.001), "a mudança de fuso bate com o PROJ (1 mm)")
r, _f = rodar("carregar_csv", ENTRADA=arquivo("gms.csv", "furo;latitude;longitude\nA;27°35'48,84\"S;48°32'53,52\"O\n"), SAIDA="memory:")
geo = osr.SpatialReference()
geo.ImportFromEPSG(4674)
geo.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
x, y, _z = osr.CoordinateTransformation(geo, para).TransformPoint(-(48 + 32 / 60 + 53.52 / 3600), -(27 + 35 / 60 + 48.84 / 3600))
p = next(r["SAIDA"].getFeatures()).geometry().asPoint()
confere(perto(p.x(), x, 0.001) and perto(p.y(), y, 0.001), "graus, minutos e segundos batem com o PROJ (1 mm)")

# Saída em shapefile (nomes cortados em 10 letras) e em GeoPackage.
for ext in ("shp", "gpkg"):
    r, _f = rodar("carregar_csv", ENTRADA=estrato, SAIDA=os.path.join(tmp, f"saida.{ext}"))
    c = QgsVectorLayer(r["SAIDA"], "x", "ogr")
    confere(c.isValid() and c.featureCount() == 2, f"grava em {ext}")

# ---- 3. Mapa potenciométrico ----
rede, fb = rodar("carregar_csv", ENTRADA=os.path.join(EXEMPLOS, "rede-ficticia.csv"), SAIDA="memory:")
rede = rede["SAIDA"]
confere(rede.featureCount() == 9 and not fb.avisos, "rede de exemplo com 9 poços, sem avisos")
m, fb = rodar("mapa_potenciometrico", ENTRADA=rede, CAMPO_CARGA="carga_hidraulica", ISOLINHAS="memory:", SETAS="memory:")
confere(m["POCOS"] == 9 and m["ISOLINHAS"].featureCount() >= 5 and m["ISOLINHAS"].crs().authid() == "EPSG:31982", f"{m['ISOLINHAS'].featureCount()} isolinhas em EPSG:31982")
numeros["mapa"] = [m["GRADIENTE"], m["AZIMUTE"], m["R2"], sorted((f["nivel"], round(f.geometry().length(), 4)) for f in m["ISOLINHAS"].getFeatures())]
setas = list(m["SETAS"].getFeatures())
confere(sum(f["tipo"] == "geral" for f in setas) == 1 and sum(f["tipo"] == "local" for f in setas) >= 6, "setas de cada triângulo e uma geral")
# Isolinhas conferidas pelo TIN do próprio QGIS: interpola a carga no meio de cada trecho.
from qgis.analysis import QgsInterpolator, QgsTinInterpolator  # noqa: E402

dado = QgsInterpolator.LayerData()
dado.source = rede
dado.interpolationAttribute = rede.fields().indexOf("carga_hidraulica")
dado.valueSource = QgsInterpolator.ValueAttribute if hasattr(QgsInterpolator, "ValueAttribute") else QgsInterpolator.ValueSource.ValueAttribute
dado.sourceType = QgsInterpolator.SourcePoints if hasattr(QgsInterpolator, "SourcePoints") else QgsInterpolator.SourceType.SourcePoints
tin = QgsTinInterpolator([dado])
pior, conferidos = 0.0, 0
for f in m["ISOLINHAS"].getFeatures():
    linha = f.geometry().asPolyline()
    for a, b in zip(linha, linha[1:]):
        res, valor = tin.interpolatePoint((a.x() + b.x()) / 2, (a.y() + b.y()) / 2, None)
        if res == 0:
            pior, conferidos = max(pior, abs(valor - f["nivel"])), conferidos + 1
confere(conferidos > 20 and pior < 1e-6, f"isolinhas iguais ao TIN do QGIS em {conferidos} trechos (maior diferença: {pior:.1e} m)")
import numpy as np  # noqa: E402

fs = list(rede.getFeatures())
A = np.array([[1, f.geometry().asPoint().x() - 741800, f.geometry().asPoint().y() - 6944800] for f in fs])
h = np.array([f["carga_hidraulica"] for f in fs])
sol, resto, _p, _s = np.linalg.lstsq(A, h, rcond=None)
confere(perto(m["GRADIENTE"], math.hypot(sol[1], sol[2]), 1e-10) and perto(m["AZIMUTE"], math.degrees(math.atan2(-sol[1], -sol[2])) % 360, 1e-6)
        and perto(m["R2"], 1 - resto[0] / ((h - h.mean()) ** 2).sum(), 1e-9), f"gradiente médio e R² iguais aos do numpy ({m['GRADIENTE']:.6f}; {m['AZIMUTE']:.2f}°; {m['R2']:.4f})")
casco = QgsGeometry.unaryUnion([f.geometry() for f in fs]).convexHull().buffer(0.01, 4)
confere(all(casco.contains(f.geometry()) for f in m["ISOLINHAS"].getFeatures()), "nenhuma isolinha sai do contorno dos poços")
# A mesma rede em graus e no Mercator da web dá o mesmo gradiente (a conta é feita em UTM).
for epsg in ("EPSG:4674", "EPSG:3857"):
    outra = processing.run("native:reprojectlayer", {"INPUT": rede, "TARGET_CRS": QgsCoordinateReferenceSystem(epsg), "OUTPUT": "memory:"})["OUTPUT"]
    m2, fb = rodar("mapa_potenciometrico", ENTRADA=outra, CAMPO_CARGA="carga_hidraulica", ISOLINHAS="memory:")
    confere(perto(m2["GRADIENTE"], m["GRADIENTE"], 1e-7) and m2["ISOLINHAS"].crs().authid() == "EPSG:31982" and any("31982" in i or "22S" in i for i in fb.infos), f"camada em {epsg}: conta feita em UTM, com o mesmo gradiente")
m2, _f = rodar("mapa_potenciometrico", ENTRADA=rede, CAMPO_CARGA="carga_hidraulica", EQUIDISTANCIA=0.5, SUAVIZAR=True, ISOLINHAS="memory:")
confere({f["nivel"] % 0.5 for f in m2["ISOLINHAS"].getFeatures()} == {0.0}, "equidistância pedida (0,5 m)")
recusa("pequena demais", "mapa_potenciometrico", ENTRADA=rede, CAMPO_CARGA="carga_hidraulica", EQUIDISTANCIA=0.0001, ISOLINHAS="memory:")
_r, fb = rodar("mapa_potenciometrico", ENTRADA=rede, CAMPO_CARGA="prof_na", ISOLINHAS="memory:")
confere(any("profundidade da água" in a for a in fb.avisos), "avisa quando o campo é a profundidade da água")

duas = arquivo("duas.csv", "nome;E;N;fuso;cota;NA;data\n" + "".join(f"PM-{i};{741800 + x};{6944700 + y};22S;100;{na + d};{dia}\n" for d, dia in ((0, "10/03/2026"), (1, "15/09/2026"))
                                                                  for i, (x, y, na) in enumerate(((0, 0, 1), (100, 0, 2), (0, 100, 1), (100, 100, 2)), 1)))
duas = rodar("carregar_csv", ENTRADA=duas, SAIDA="memory:")[0]["SAIDA"]
recusa("10/03/2026 (4), 15/09/2026 (4)", "mapa_potenciometrico", ENTRADA=duas, CAMPO_CARGA="carga_hidraulica", CAMPO_DATA="data", ISOLINHAS="memory:")
for campanha in ("15/09/2026", "2026-09-14 a 2026-09-16"):
    m2, fb = rodar("mapa_potenciometrico", ENTRADA=duas, CAMPO_CARGA="carga_hidraulica", CAMPO_DATA="data", CAMPANHA=campanha, ISOLINHAS="memory:")
    confere(m2["POCOS"] == 4 and perto(m2["GRADIENTE"], 0.01) and perto(m2["AZIMUTE"], 90) and max(f["nivel"] for f in m2["ISOLINHAS"].getFeatures()) <= 98, f"campanha {campanha!r}: 4 poços, 0,01 m/m para leste")
recusa("Não entendi", "mapa_potenciometrico", ENTRADA=duas, CAMPO_CARGA="carga_hidraulica", CAMPO_DATA="data", CAMPANHA="março", ISOLINHAS="memory:")
recusa("Nenhum poço", "mapa_potenciometrico", ENTRADA=duas, CAMPO_CARGA="carga_hidraulica", CAMPO_DATA="data", CAMPANHA="01/01/2020", ISOLINHAS="memory:")

multi = arquivo("multi.csv", "nome;E;N;fuso;cota;NA\nPM-1A;741800;6944700;22S;100;1\nPM-1B;741800;6944700;22S;100;5\nPM-2;741900;6944700;22S;100;2\nPM-3;741800;6944800;22S;100;2\n")
multi = rodar("carregar_csv", ENTRADA=multi, SAIDA="memory:")[0]["SAIDA"]
recusa("multinível", "mapa_potenciometrico", ENTRADA=multi, CAMPO_CARGA="carga_hidraulica", CAMPO_NOME="nome", ISOLINHAS="memory:")
reta = rodar("carregar_csv", ENTRADA=arquivo("reta.csv", "nome;E;N;fuso;cota;NA\n" + "".join(f"P{i};{741800 + 10 * i};{6944700 + 10 * i};22S;100;{i}\n" for i in range(5))), SAIDA="memory:")[0]["SAIDA"]
recusa("mesma linha", "mapa_potenciometrico", ENTRADA=reta, CAMPO_CARGA="carga_hidraulica", ISOLINHAS="memory:")
reta.selectByIds([f.id() for f in reta.getFeatures()][:3])
QgsProject.instance().addMapLayer(reta)
recusa("alinhados", "gradiente_tres_pocos", ENTRADA=QgsProcessingFeatureSourceDefinition(reta.id(), True), CAMPO_CARGA="carga_hidraulica", SAIDA="memory:")
excl = rodar("carregar_csv", ENTRADA=arquivo("excl.csv", "poco,x,y,epsg,cota_referencia,pw,carga,motivo_exclusao\nA,741800,6944700,31982,100,1,99,\nB,741900,6944700,31982,100,2,98,\nC,741800,6944800,31982,100,1,99,\nD,741900,6944800,31982,100,40,60,Bombeado\n"), SAIDA="memory:")[0]["SAIDA"]
m2, fb = rodar("mapa_potenciometrico", ENTRADA=excl, CAMPO_CARGA="carga_hidraulica", CAMPO_NOME="nome", ISOLINHAS="memory:")
confere(m2["POCOS"] == 3 and any("excluídos" in a and "D" in a for a in fb.avisos), "poço excluído na campanha do Estrato fica fora do mapa")

# ---- 4. Seção ----
linha = QgsVectorLayer("LineString?crs=EPSG:31982&field=nome:string", "secao", "memory")
f = QgsFeature(linha.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(741690, 6944700), QgsPointXY(741920, 6944700)]))
f.setAttributes(["A-A'"])
linha.dataProvider().addFeature(f)
html = os.path.join(tmp, "secao.html")
s, fb = rodar("furos_na_secao", ENTRADA=rede, LINHA=linha, FAIXA=20, CAMPO_SECAO="nome", CAMPO_NOME="nome", CAMPO_COTA="cota_boca", CAMPO_PROF="prof_total", CAMPO_NA="prof_na", SAIDA="memory:", PROJECOES="memory:", HTML=html)
fs = list(s["SAIDA"].getFeatures())
confere([f["furo"] for f in fs] == ["PM-01", "PM-02", "PM-03"], "três furos a até 20 m da linha, em ordem")
confere(perto(fs[1]["distancia"], 107.03, 1e-3) and perto(fs[1]["afastamento"], 14.35, 1e-3) and fs[1]["lado"] == "esquerda" and fs[2]["lado"] == "direita", "distância 107,03 m, afastamento 14,35 m, lados certos")
geom_linha = next(linha.getFeatures()).geometry()
confere(all(perto(f["distancia"], geom_linha.lineLocatePoint(f.geometry()), 1e-3) and perto(f["afastamento"], geom_linha.distance(f.geometry()), 1e-3) for f in fs), "distâncias iguais às do GEOS")
with open(html, encoding="utf-8") as arquivo:
    pagina = arquivo.read()
confere(pagina.count("<svg") == 1 and "A-A&#x27;" in pagina and "107,03" in pagina and "não é o terreno medido" in pagina, "página com desenho, tabela e aviso")
numeros["secao"] = [[f["furo"], f["distancia"], f["afastamento"], f["cota_na"]] for f in fs]

# ---- 5. DXF ----
m["ISOLINHAS"].setName("Isolinhas da carga")
dxf = os.path.join(tmp, "furos.dxf")
d, fb = rodar("exportar_dxf", ENTRADA=rede, CAMPO_NOME="nome", LINHAS=[m["ISOLINHAS"], linha], COTA_Z=True, CAMPO_COTA="cota_boca", SAIDA=dxf)
base = ogr.Open(dxf)
aba = base.GetLayer(0)
lidas = [(f.GetField("Layer"), f.GetField("Text"), f.GetGeometryRef().GetGeometryName(), f.GetGeometryRef().GetX() if f.GetGeometryRef().GetGeometryName() == "POINT" else None) for f in aba]
base = aba = None
confere(("FUROS_NOME", "PM-01") in {(a, b) for a, b, _c, _d in lidas} and ("FUROS_COTA_BOCA", "Cota: 16,74") in {(a, b) for a, b, _c, _d in lidas}, "o GDAL lê o DXF: nomes e cotas")
confere(sum(a == "ISOLINHAS_DA_CARGA" for a, *_r in lidas) == m["ISOLINHAS"].featureCount(), "isolinhas no DXF")
numeros["dxf"] = len(lidas)
if len(sys.argv) > 1:
    with open(os.path.splitext(sys.argv[1])[0] + ".dxf", "wb") as saida, open(dxf, "rb") as entrada:
        saida.write(entrada.read())

# ---- 5b. O que a avaliação às cegas pediu ----
def camada_de(crs, campos, linhas):
    c = QgsVectorLayer(f"Point?crs={crs}&" + "&".join(f"field={x}" for x in campos), "poços", "memory")
    for x, y, *atributos in linhas:
        f = QgsFeature(c.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        f.setAttributes(atributos)
        c.dataProvider().addFeature(f)
    c.updateExtents()
    return c


def vazio_(v):
    return v is None or str(v) == "NULL"


def avisou(fb, *trechos):
    return any(all(t in a for t in trechos) for a in fb.avisos)


malha = [(741000 + 100 * i, 6944000 + 100 * j) for i in range(3) for j in range(3)]
pes = camada_de("EPSG:31982", ["nome:string", "head_ft:double"], [(x, y, f"P{k}", (100 - 0.01 * (x - 741000)) / 0.3048) for k, (x, y) in enumerate(malha)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=pes, CAMPO_CARGA="head_ft", CAMPO_NOME="nome", ISOLINHAS="memory:", SETAS="memory:")
confere(perto(r["GRADIENTE"], 0.01, 1e-9) and avisou(fb, "head_ft", "0.3048"), "carga em pés: converte para metros e avisa")
em_pes = camada_de("EPSG:2277", ["nome:string", "carga:double"], [(3100000 + 300 * i, 10000000 + 300 * j, f"P{i}{j}", 100.0 - i) for i in range(3) for j in range(3)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=em_pes, CAMPO_CARGA="carga", CAMPO_NOME="nome", ISOLINHAS="memory:", SETAS="memory:")
confere(avisou(fb, "mapa da camada está em pés"), "mapa em pés: avisa que a carga foi lida em metros")
texto = camada_de("EPSG:31982", ["nome:string", "carga:double", "data:string", "aviso:string"],
                  [(x, y, f"P{k}", 100 - 0.01 * (x - 741000), "03/13/2026" if k < 5 else "2026-03-10" if k < 8 else None, "NA 0,00: conferir" if k == 2 else None) for k, (x, y) in enumerate(malha)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=texto, CAMPO_CARGA="carga", CAMPO_NOME="nome", CAMPO_DATA="data", ISOLINHAS="memory:", SETAS="memory:")
confere(avisou(fb, "mês na frente", "03/13/2026") and avisou(fb, "10/03/2026 (3)", "13/03/2026 (5)"), "data americana em texto: lê a camada inteira do mesmo jeito e avisa")
r, fb = rodar("mapa_potenciometrico", ENTRADA=texto, CAMPO_CARGA="carga", CAMPO_NOME="nome", CAMPO_DATA="data", CAMPANHA="13/03/2026", ISOLINHAS="memory:", SETAS="memory:")
confere(r["POCOS"] == 5, "campanha escolhida com data americana em texto")
r, fb = rodar("mapa_potenciometrico", ENTRADA=texto, CAMPO_CARGA="carga", CAMPO_NOME="nome", CAMPO_DATA="data", ISOLINHAS="memory:", SETAS="memory:")
confere(avisou(fb, "sem data", "P8"), "poço sem data ao lado de poço com data: avisa")
confere(avisou(fb, "P2 (NA 0,00: conferir)"), "o mapa repete o aviso do carregamento")
confere({f["campanha"] for f in r["ISOLINHAS"].getFeatures()} == {"10/03/2026 - 13/03/2026"}, "a campanha vai nas isolinhas")
cone = camada_de("EPSG:31982", ["nome:string", "carga:double"], [(x, y, f"P{k}", 90.0 if k == 4 else 100 - 0.001 * (x - 741000)) for k, (x, y) in enumerate(malha)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=cone, CAMPO_CARGA="carga", CAMPO_NOME="nome", ISOLINHAS="memory:", SETAS="memory:")
confere(avisou(fb, "explica pouco") and "geral" not in {f["tipo"] for f in r["SETAS"].getFeatures()} and r["R2"] < 0.7, "cone de bombeamento: sem a seta geral")
achatado = camada_de("EPSG:31982", ["nome:string", "carga:double"], [(741000, 6944000, "A", 100.0), (741200, 6944000, "B", 99.95), (741100, 6944025, "C", 99.97)])
r, fb = rodar("gradiente_tres_pocos", ENTRADA=achatado, CAMPO_CARGA="carga", CAMPO_NOME="nome", SAIDA="memory:")
confere(avisou(fb, "Resultado sensível"), "três poços quase alinhados: diz quanto 1 cm muda")
longe = camada_de("EPSG:31982", ["nome:string", "carga:double"], [(x, y, f"P{k}", 100 - 0.01 * (x - 741000)) for k, (x, y) in enumerate(malha)] + [(200000, 6944500, "X", 98.0)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=longe, CAMPO_CARGA="carga", CAMPO_NOME="nome", ISOLINHAS="memory:", SETAS="memory:")
confere(avisou(fb, "X fica a"), "poço com fuso errado: o mapa também avisa")

# O NA lido pelo topo do tubo (0,80 m acima do terreno) sai na cota certa; o NA dado como cota também aparece.
tubo = camada_de("EPSG:31982", ["nome:string", "cota_boca:double", "cota_ref:double", "prof_na:double", "prof_total:double", "carga_hidraulica:double", "tipo_na:string"],
                 [(741010, 6944001, "A", 100.0, 100.8, 3.8, 8.0, 97.0, None), (741050, 6944002, "B", 99.0, None, None, 8.0, 96.5, None), (741090, 6943999, "C", 0.0, None, None, 6.0, None, None), (741095, 6943999, "D", 98.0, None, None, 6.0, None, "seco")])
reta = QgsVectorLayer("LineString?crs=EPSG:31982&field=nome:string", "secao", "memory")
f = QgsFeature(reta.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(741000, 6944000), QgsPointXY(741100, 6944000)]))
f.setAttributes(["A-A'"])
reta.dataProvider().addFeature(f)
html2, dxf2 = os.path.join(tmp, "s2.html"), os.path.join(tmp, "s2.dxf")
s2, fb = rodar("furos_na_secao", ENTRADA=tubo, LINHA=reta, CAMPO_SECAO="nome", CAMPO_NOME="nome", CAMPO_COTA="cota_boca", CAMPO_PROF="prof_total", CAMPO_NA="prof_na", CAMPO_CARGA="carga_hidraulica", EXAGERO=1, SAIDA="memory:", PROJECOES="memory:", HTML=html2, DXF=dxf2)
cotas = {f["furo"]: f["cota_na"] for f in s2["SAIDA"].getFeatures()}
confere(perto(cotas["A"], 97.0) and perto(cotas["B"], 96.5), "seção: a cota do NA respeita o topo do tubo e o NA dado como cota")
with open(html2, encoding="utf-8") as arquivo:
    pagina2 = arquivo.read()
confere("<td>seco</td>" in pagina2 and "97,00" in pagina2 and "A&#x27;" in pagina2, "seção: seco, cota do NA e letras das pontas na página")
base = ogr.Open(dxf2)
na = [(g.GetX(0), g.GetY(0)) for f in base.GetLayer(0) if f.GetField("Layer") == "SECAO_NA" for g in [f.GetGeometryRef()] if g.GetGeometryType() in (ogr.wkbLineString, ogr.wkbLineString25D) and g.GetPointCount() == 2]
confere(sorted(round(y, 3) for _x, y in na) == [96.5, 97.0], "seção em DXF: o NA está na cota certa")
numeros["secao_dxf"] = sorted(na)
dxf3 = os.path.join(tmp, "f3.dxf")
d3, fb = rodar("exportar_dxf", ENTRADA=tubo, CAMPO_NOME="nome", COTA_Z=True, CAMPO_COTA="cota_boca", LINHAS=[reta], SAIDA=dxf3)
base = ogr.Open(dxf3)
textos_dxf = {(f.GetField("Layer"), f.GetField("Text")) for f in base.GetLayer(0)}
confere(avisou(fb, "C", "FUROS_SEM_COTA") and "FUROS_SEM_COTA" in {a for a, _t in textos_dxf} and not any(t == "Cota: 0,00" for _a, t in textos_dxf), "DXF: cota 0,00 não vira medida")
confere(("SECAO_NOME", "A-A'") in textos_dxf and ("FUROS_PROF_NA", "NA: seco") in textos_dxf, "DXF: nome da seção e furo seco escritos")

# ---- 5c. Segunda rodada da avaliação ----
duas = camada_de("EPSG:31982", ["nome:string", "carga:double", "data:string", "aviso:string"],
                 [(x, y, f"P{k}", 100 - 0.01 * (x - 741000), "2026-03-10", None) for k, (x, y) in enumerate(malha)] + [(malha[0][0], malha[0][1], "P0", None, "2026-09-10", "seco")])
r, fb = rodar("mapa_potenciometrico", ENTRADA=duas, CAMPO_CARGA="carga", CAMPO_NOME="nome", CAMPO_DATA="data", CAMPANHA="10/03/2026", ISOLINHAS="memory:", SETAS="memory:")
confere(not avisou(fb, "aviso do carregamento"), "o mapa não repete o aviso de outra campanha")
iguais = camada_de("EPSG:31982", ["nome:string", "carga:double"], [(x, y, f"P{k}", 100.0) for k, (x, y) in enumerate(malha)])
r, fb = rodar("mapa_potenciometrico", ENTRADA=iguais, CAMPO_CARGA="carga", CAMPO_NOME="nome", ISOLINHAS="memory:", SETAS="memory:")
confere(not any("Isolinhas: " in i for i in fb.infos), "cargas iguais: sem falar em equidistância")
litoral = os.path.join(tmp, "litoral.csv")
with open(litoral, "w", encoding="utf-8") as arquivo:
    arquivo.write("furo;E;N;fuso;cota;prof;NA\nA;741010;6944001;22S;1,20;8;1,0\nB;741050;6944002;22S;0,00;8;0,5\nC;741090;6944003;22S;-0,40;8;0,3\n")
for vale in (True, False):
    c0, fb = rodar("carregar_csv", ENTRADA=litoral, COTA_ZERO=vale, SAIDA="memory:")
    c0 = c0["SAIDA"]
    s0, fb = rodar("furos_na_secao", ENTRADA=c0, LINHA=reta, CAMPO_NOME="nome", CAMPO_COTA="cota_boca", CAMPO_PROF="prof_total", CAMPO_NA="prof_na", CAMPO_CARGA="carga_hidraulica", SAIDA="memory:", PROJECOES="memory:")
    b = next(f["cota_na"] for f in s0["SAIDA"].getFeatures() if f["furo"] == "B")
    d0, fb0 = rodar("exportar_dxf", ENTRADA=c0, CAMPO_NOME="nome", COTA_Z=True, CAMPO_COTA="cota_boca", SAIDA=os.path.join(tmp, "z.dxf"))
    confere((perto(b, -0.5) and not avisou(fb0, "FUROS_SEM_COTA")) if vale else (vazio_(b) and avisou(fb0, "B", "FUROS_SEM_COTA")), f"cota 0,00 {'medida' if vale else 'não preenchida'}: a seção e o DXF seguem o carregamento")
recusado = os.path.join(tmp, "recusado.csv")
with open(recusado, "w", encoding="utf-8") as arquivo:
    arquivo.write("furo;E;N;fuso;Cota do terreno;prof;Prof. do NA a partir do topo do tubo\nA;741010;6944001;22S;101,20;8;1,0\nB;741050;6944002;22S;101,00;8;0,5\n")
c0, fb = rodar("carregar_csv", ENTRADA=recusado, SAIDA="memory:")
s0, fb = rodar("furos_na_secao", ENTRADA=c0["SAIDA"], LINHA=reta, CAMPO_NOME="nome", CAMPO_COTA="cota_boca", CAMPO_PROF="prof_total", CAMPO_NA="prof_na", CAMPO_CARGA="carga_hidraulica", SAIDA="memory:", PROJECOES="memory:")
confere(all(vazio_(f["cota_na"]) for f in s0["SAIDA"].getFeatures()) and avisou(fb, "não calculou a carga"), "a seção não refaz a conta que o carregamento recusou")
secoes = QgsVectorLayer("LineString?crs=EPSG:31982&field=sec:string", "linhas", "memory")
for nome, pts in (("A-A'", [(741000, 6944000), (741100, 6944000)]), ("B-B'", [(741000, 6944000), (741060, 6944010), (741100, 6944060)])):
    f = QgsFeature(secoes.fields())
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in pts]))
    f.setAttributes([nome])
    secoes.dataProvider().addFeature(f)
dxf5 = os.path.join(tmp, "s5.dxf")
s5, fb = rodar("furos_na_secao", ENTRADA=tubo, LINHA=secoes, CAMPO_SECAO="sec", CAMPO_NOME="nome", CAMPO_COTA="cota_boca", CAMPO_PROF="prof_total", CAMPO_NA="prof_na", CAMPO_CARGA="carga_hidraulica", EXAGERO=0, SAIDA="memory:", PROJECOES="memory:", DXF=dxf5)
base = ogr.Open(dxf5)
notas_xy = [f.GetField("Text") for f in base.GetLayer(0) if (f.GetField("Text") or "").startswith("X = ")]
confere(len(notas_xy) == 2 and len({t.split("x ")[-1] for t in notas_xy}) == 1 and any("200 + dist" in t for t in notas_xy), "duas seções no DXF: mesmo exagero e o X de cada uma escrito: " + " | ".join(notas_xy))
d6, fb = rodar("exportar_dxf", ENTRADA=tubo, CAMPO_NOME="nome", LINHAS=[secoes], SAIDA=os.path.join(tmp, "f6.dxf"))
base = ogr.Open(os.path.join(tmp, "f6.dxf"))
nomes_xy = {f.GetField("Text"): (f.GetGeometryRef().GetX(), f.GetGeometryRef().GetY()) for f in base.GetLayer(0) if f.GetField("Layer") == "LINHAS_NOME"}
confere(set(nomes_xy) == {"A-A'", "B-B'"} and len(set(nomes_xy.values())) == 2, "DXF: nome da seção em campo com outro nome, sem um em cima do outro")

# ---- 6. Estilos, idiomas e fim ----
ctx = QgsProcessingContext()
projeto = QgsProject()
ctx.setProject(projeto)
for destino in ("SETAS",):
    fb = Feedback()
    alg = QgsApplication.processingRegistry().createAlgorithmById("estrato_furos:mapa_potenciometrico")
    r2 = processing.run(alg, {"ENTRADA": rede, "CAMPO_CARGA": "carga_hidraulica", "ISOLINHAS": "TEMPORARY_OUTPUT", "SETAS": "TEMPORARY_OUTPUT"}, feedback=fb)
from estrato_furos import estilos  # noqa: E402

for funcao, c in ((estilos.pontos, rede), (estilos.isolinhas(2), m["ISOLINHAS"]), (estilos.setas, m["SETAS"]), (estilos.setas, g["SAIDA"]), (estilos.projecoes, s["PROJECOES"]), (estilos.pontos_da_secao, s["SAIDA"])):
    funcao(c)
    confere(c.renderer() is not None and (funcao is estilos.projecoes or c.labelsEnabled()), f"estilo em {c.name()!r}")
for idioma in ("en_US", "es_ES", "pt_BR"):
    i18n.definir_idioma(idioma)
    prov = QgsApplication.processingRegistry().providerById("estrato_furos")
    prov.refreshAlgorithms()
    for a in prov.algorithms():
        ajuda = a.shortHelpString()
        confere(len(ajuda) > 400 and "utm_source=plugin-qgis" in ajuda and 'href="/' not in ajuda, f"{idioma}: {a.displayName()}")
plugin.unload()
confere(QgsApplication.processingRegistry().providerById("estrato_furos") is None, "descarregar o plugin tira os algoritmos")
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", encoding="utf-8") as a:
        json.dump(numeros, a, indent=1)
print("\nFALHAS:" if falhas else "\nTUDO CERTO NO QGIS", Qgis.QGIS_VERSION, *falhas, sep="\n" if falhas else " ")
sys.stdout.flush()
os._exit(1 if falhas else 0)
