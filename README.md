# Estrato: furos e poços (plugin do QGIS)

[English](README.en.md) · [Español](README.es.md)

Da planilha de furos e poços ao **mapa potenciométrico**, à **linha da seção** e ao **DXF**, dentro do QGIS. Para quem trabalha com sondagem, poços de monitoramento e hidrogeologia.

![Mapa potenciométrico com dados fictícios](imagens/mapa.png)

Do [Estrato Perfis](https://estratoperfis.com.br): perfis de sondagem SPT, poços de monitoramento e seções geológicas 2D.

> Apoio ao cálculo. Não substitui a norma nem o responsável técnico. Os dados das imagens são fictícios.

[Página no repositório oficial do QGIS](https://plugins.qgis.org/plugins/estrato_furos/) · Para citar: [DOI 10.5281/zenodo.24248218](https://doi.org/10.5281/zenodo.24248218)

## Comece em um minuto

1. No QGIS, abra **Complementos → Gerenciar e instalar complementos**, procure **Estrato: furos e poços** e instale.
2. Clique no botão do Estrato na barra e em **Abrir o exemplo (dados fictícios)**. O mapa da imagem aparece pronto.
3. Para os seus dados, use **Salvar a planilha-modelo**, preencha e abra com **Carregar furos e poços**.

As funções também ficam em **Complementos → Estrato: furos e poços** e na Caixa de Ferramentas de Processamento, e servem no modelador e no `qgis_process`. Funciona no QGIS 3 (a partir do 3.22) e no QGIS 4, sem instalar mais nada. Nenhum dado sai do seu computador.

## O que faz

### 1. Carregar furos e poços

Abre CSV, Excel (`.xlsx`, `.xls`) ou LibreOffice (`.ods`) e cria os pontos em **SIRGAS 2000 / UTM**, já com rótulo. Calcula a **carga hidráulica**: cota menos profundidade do nível d'água (NA).

| Coluna | Obrigatória | Observação |
|---|---|---|
| `nome` | sim | também `furo`, `poço`, `código`, `id` |
| `E`, `N` | sim* | metros, UTM |
| `fuso` | sim* | `22`, `22S`, `22J` ou o meridiano central (`-51`). Sem a coluna, escolha o fuso na tela |
| `latitude`, `longitude` | * | no lugar de E, N e fuso. Graus decimais ou `27°35'48,8"S` |
| `hemisfério` | não | `S` ou `N`. Sem ele, assume S e avisa |
| `cota` | não | cota da boca, em metros. Se houver `cota do topo do tubo`, a carga usa ela |
| `NA` | não | profundidade do nível d'água, em metros |
| `profundidade` | não | do furo, em metros |
| `data` | não | da medição: `DD/MM/AAAA` ou `AAAA-MM-DD` |

A ordem não importa. Acentos, maiúsculas e a unidade no nome ("Cota (m)") são ignorados, e o cabeçalho pode vir depois de um título. As outras colunas vão junto na camada.

**Arquivos do Estrato Perfis:** o CSV do Mapa dos Pontos e os da campanha de monitoramento abrem sem mudar nada. No do Mapa dos Pontos, a data é a do furo e o NA pode ser inicial ou final: não é uma campanha de medição, e o plugin lembra disso.

O registro mostra **quais colunas o plugin entendeu** e quais ficaram fora da conta. Nomes parecidos também servem, como `Cota do furo`, `NA final` e `Prof. do poço`. Uma linha para cada medição.

**O que é duvidoso vira aviso**, no registro e no campo `aviso` da camada, e **carga duvidosa não é calculada**:

- cota 0,00 (costuma ser campo não preenchido), NA mais fundo que o furo, topo do tubo faltando em um poço, coluna de NA que parece ser cota, fase livre sem a carga corrigida, `1.105` que pode ser 1,105 ou 1105;
- E e N trocados, fusos misturados, ponto longe dos outros, coordenada em SAD 69 ou outro datum (não é convertida), posição que discorda da latitude e longitude;
- poço repetido, poço que muda de cota ou de lugar, campanhas misturadas, datas em dúvida e linhas ignoradas.

### 2. Mapa potenciométrico

De uma vez:

- **isolinhas** da carga, com o valor escrito, por triangulação. Respeitam o valor de cada poço e **não passam do contorno dos poços**: nada é extrapolado;
- **setas cinzas**: gradiente e sentido do fluxo em cada triângulo de poços vizinhos;
- **seta laranja**: plano médio por todos os poços (mínimos quadrados), com o R², que diz se um gradiente só representa a área. Com R² abaixo de 0,7 ela não é desenhada.

Se a camada tem mais de uma campanha, escreva a data ou o período. Poços marcados como excluídos ficam de fora. Poços no mesmo lugar com cargas diferentes (multinível) são recusados, com a explicação.

### 3. Gradiente hidráulico por três poços

Selecione 3 poços e receba o gradiente (m/m), o azimute do fluxo e a seta. Poços quase alinhados são recusados, datas diferentes geram aviso, e o registro diz quando 1 cm de erro na leitura já muda o sentido do fluxo.

### 4. Furos na linha da seção

Desenhe a linha da seção e receba, para cada furo, a **distância** ao longo da linha, o **afastamento** e o **lado**, mais uma página com o desenho dos furos na cota certa, o NA e a tabela. A mesma seção também sai em **DXF**. O desenho não interpreta as camadas.

![Furos na linha da seção com dados fictícios](imagens/secao.png)

### 5. DXF para CAD

Furos na coordenada real, com nome, cota, NA, carga e profundidade, e as isolinhas com a carga no Z. Cada coisa em uma camada, para ligar e desligar no CAD. Furos sem cota ficam em uma camada separada, para não estragar a superfície. Formato DXF R12.

## Limites

- A camada do **Carregar** sai em SIRGAS 2000 / UTM, fusos 18S a 25S e 18N a 22N. As outras funções aceitam camadas de qualquer lugar.
- A triangulação é linear. Rios, drenos, paredes e bombeamento não entram na conta: o traçado final é de quem interpreta.
- O mapa aceita até 3.000 poços por vez.

## Para ir além

- Guia: [como fazer um mapa potenciométrico](https://estratoperfis.com.br/guias/como-fazer-mapa-potenciometrico).
- Velocidade do fluxo com K e porosidade efetiva: [calculadora gratuita](https://estratoperfis.com.br/ferramentas/gradiente-hidraulico-e-velocidade-de-fluxo).

## Desenvolvimento

O cálculo é Python puro (`estrato_furos/nucleo/`), testado sem o QGIS:

```bash
python -m pip install pytest
python -m pytest tests
```

Dentro do QGIS, sem interface (o mesmo arquivo roda no QGIS 3 e no 4):

```powershell
& "C:\Program Files\QGIS 3.40.15\bin\python-qgis-ltr.bat" tests\teste_qgis.py
```

- `python scripts/empacotar.py` gera o ZIP para a loja, em `dist/`.
- `python scripts/textos.py` mostra o que falta traduzir. As traduções são os JSON de `estrato_furos/traducoes/` e as páginas de `estrato_furos/ajuda/`.
- `utm.py` e `hidraulica.py` são cópias da biblioteca [geotecnia-br](https://github.com/estrato-perfis/geotecnia-br) (MIT). Um teste confere se continuam iguais.

## Licença

GPL-2.0-or-later. Veja `LICENSE`.
