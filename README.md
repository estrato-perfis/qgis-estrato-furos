# Estrato: furos e poços (plugin do QGIS)

Plugin do QGIS para quem trabalha com sondagens e poços de monitoramento no Brasil. Ele é um **provedor de Processing**: os algoritmos aparecem na Caixa de Ferramentas, no grupo **Estrato: furos e poços**, e funcionam também no modelador gráfico e no `qgis_process`.

> Apoio ao cálculo. Não substitui a norma nem o responsável técnico. Plugin experimental, versão 0.1.0.

Do [Estrato Perfis](https://estratoperfis.com.br): perfis de sondagem SPT, poços de monitoramento e seções geológicas 2D.

Instale pelo QGIS: Complementos → Gerenciar e Instalar Complementos → procure "Estrato" (marque a opção de mostrar os experimentais). Página no repositório oficial: [plugins.qgis.org/plugins/estrato_furos](https://plugins.qgis.org/plugins/estrato_furos/). Para citar: [DOI 10.5281/zenodo.24248219](https://doi.org/10.5281/zenodo.24248219).

## O que faz

### 1. Carregar furos e poços de CSV (UTM SIRGAS 2000)

Lê um CSV e cria uma camada de pontos em **SIRGAS 2000 / UTM do fuso** certo (EPSG 31978 a 31985 para 18S a 25S; 31972 a 31976 para 18N a 22N). Calcula a **carga hidráulica** = cota da boca − profundidade do nível d'água.

Colunas (a ordem não importa; acentos e maiúsculas são ignorados):

| Coluna | Obrigatória | Observação |
|---|---|---|
| `nome` | sim | também vale `poço`, `furo`, `id` |
| `E` | sim | metros (UTM) |
| `N` | sim | metros (UTM) |
| `fuso` | sim | 1 a 60; pode vir com o hemisfério, como `22S` |
| `hemisfério` | não | `S` ou `N`. Sem ela, assume S e avisa |
| `cota_boca` | não | metros |
| `prof_na` | não | profundidade do NA, em metros, medida da boca |
| `data` | não | `AAAA-MM-DD` ou `DD/MM/AAAA` |

O separador pode ser vírgula ou ponto e vírgula (o plugin detecta), e o decimal pode ser vírgula ou ponto. O arquivo pode estar em UTF-8 ou em Windows-1252 (Excel brasileiro). Um CSV de exemplo, com 4 poços fictícios, está em `exemplos/pocos-ficticios.csv`.

**Fusos misturados:** o plugin reprojeta tudo para o fuso da maioria e avisa.

**Avisos no log** (painel "Registro" do Processing):

- campanhas misturadas (datas de medição diferentes);
- poço com NA mas sem cota da boca (sem nivelamento): a carga não é calculada;
- poços repetidos (mesmo nome e mesma data);
- linhas ignoradas (número inválido, fuso fora do intervalo, E/N fora do intervalo UTM);
- hemisfério que parece trocado (N muito alto no hemisfério norte, por exemplo).

### 2. Gradiente hidráulico por três poços

A partir de uma camada de pontos com o campo da carga, ajusta um plano pelas **três** cargas e entrega:

- o **gradiente** (m/m), também em %;
- o **azimute do fluxo** (graus a partir do norte, sentido horário, da carga maior para a menor) e o ponto cardeal;
- uma **seta** (camada de linha) a partir do centro do triângulo, apontando o sentido do fluxo.

Como usar: selecione exatamente 3 poços na camada e marque "Somente feições selecionadas" (ou use uma camada com só 3 pontos). A camada precisa estar em coordenadas projetadas, em metros. Poços alinhados ou coincidentes são recusados (o plano fica instável). Os três devem ser da **mesma campanha**: se o campo `data` mostrar datas diferentes, o algoritmo avisa.

## Instalação

Após a publicação no repositório oficial: *Complementos → Gerenciar e Instalar Complementos*, marque "Mostrar também os complementos experimentais" em *Configurações*, procure **Estrato: furos e poços** e instale.

Instalação manual: baixe o ZIP (`dist/`), e em *Complementos → Gerenciar e Instalar Complementos → Instalar a partir do ZIP*, escolha o arquivo. Requer QGIS 3.22 ou mais novo.

## Para ir além

- Do poço ao mapa de isolinhas: guia [Como fazer um mapa potenciométrico](https://estratoperfis.com.br/guias/como-fazer-mapa-potenciometrico).
- Gradiente e velocidade de fluxo (com K e porosidade efetiva): [calculadora gratuita](https://estratoperfis.com.br/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo).

## Desenvolvimento

O núcleo de cálculo é Python puro (`estrato_furos/nucleo/`), testado sem o QGIS:

```bash
python -m pip install pytest
python -m pytest tests
```

Teste dentro do QGIS, sem interface (ajuste o caminho do QGIS se preciso):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
& "C:\Program Files\QGIS 3.40.15\bin\python-qgis-ltr.bat" tests\teste_qgis.py
```

Gerar o ZIP para o plugins.qgis.org: `python scripts/empacotar.py` (cria `dist/estrato_furos-<versão>.zip`).

Os arquivos `utm.py` e `hidraulica.py` do núcleo são cópias da biblioteca [geotecnia-br](https://github.com/estrato-perfis/geotecnia-br) (MIT). O teste `test_nucleo_igual_a_biblioteca` confere se continuam iguais.

## Licença

GPL-2.0-or-later. Veja `LICENSE`.
