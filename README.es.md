# Estrato: furos e poços (complemento de QGIS)

[Português](README.md) · [English](README.en.md)

De la planilla de sondeos y pozos al **mapa potenciométrico**, a la **línea de la sección** y al **DXF**, dentro de QGIS. Para quien trabaja con sondeos, pozos de monitoreo e hidrogeología.

![Mapa potenciométrico con datos ficticios](imagens/mapa.png)

De [Estrato Perfis](https://estratoperfis.com.br): perfiles de sondeo SPT, pozos de monitoreo y secciones geológicas 2D.

> Apoyo al cálculo. No sustituye la norma ni al responsable técnico. Los datos de las imágenes son ficticios.

[Página en el repositorio oficial de QGIS](https://plugins.qgis.org/plugins/estrato_furos/) · Para citar: [DOI 10.5281/zenodo.24248218](https://doi.org/10.5281/zenodo.24248218)

## Empiece en un minuto

1. En QGIS, abra **Complementos → Administrar e instalar complementos**, busque **Estrato** e instale.
2. Haga clic en el botón de Estrato en la barra y en **Abrir el ejemplo (datos ficticios)**. El mapa de arriba aparece listo.
3. Para sus datos, guarde la planilla modelo desde el mismo menú, complétela y ábrala con la función de cargar sondeos y pozos.

Las funciones también están en **Complementos → Estrato: furos e poços** y en la Caja de herramientas de Procesos. La interfaz sigue el idioma de QGIS: portugués, español o, para los demás, inglés. Funciona en QGIS 3 (desde 3.22) y QGIS 4, sin instalar nada más. Ningún dato sale de su computadora.

## Qué hace

### 1. Cargar sondeos y pozos

Abre CSV, Excel (`.xlsx`, `.xls`) o LibreOffice (`.ods`) y crea los puntos en **SIRGAS 2000 / UTM**, con etiqueta. Calcula la **carga hidráulica**: cota menos profundidad del nivel de agua.

| Columna | Obligatoria | Observación |
|---|---|---|
| `nombre` | sí | también `pozo`, `sondeo`, `código`, `id` |
| `este`, `norte` | sí* | metros, UTM; también `E`/`N`, `x`/`y` |
| `huso` | sí* | `21`, `21S`, `21J`. Sin la columna, elija el huso en la pantalla |
| `latitud`, `longitud` | * | en lugar de E, N y huso. Grados decimales o `27°35'48,8"S` |
| `hemisferio` | no | `S` o `N`. Si falta, supone S y avisa |
| `cota` | no | de la boca, en metros. Si hay cota del tope del tubo, la carga usa esa |
| `nivel de agua` | no | profundidad, en metros |
| `profundidad` | no | del sondeo, en metros |
| `fecha` | no | de la medición: `DD/MM/AAAA` o `AAAA-MM-DD`. Si el archivo prueba que el mes va delante, todas se leen así, con aviso |

El orden, los acentos y la unidad en el encabezado no importan. Las demás columnas se conservan. La salida cubre los husos 18S a 25S y 18N a 22N.

El registro muestra **qué columnas reconoció** el complemento y cuáles quedaron fuera del cálculo. Las columnas en pies, como `Cota (pies)`, se convierten a metros. Una fila por medición.

**Lo dudoso se vuelve aviso**, en el registro y en el campo `aviso` de la capa, y **una carga dudosa no se calcula**:

- cota 0,00 (suele ser un campo sin completar), agua más profunda que el sondeo, tope del tubo faltante en un pozo, columna de agua que parece cota, fase libre sin la carga corregida, `1.105` que puede ser 1,105 o 1105;
- E y N cambiados, husos mezclados, punto lejos de los demás, coordenadas en SAD 69 u otro datum (no se convierten), posición que no coincide con la latitud y longitud;
- pozo repetido, pozo que cambia de cota o de lugar, campañas mezcladas, fechas dudosas y filas ignoradas.

### 2. Mapa potenciométrico

De una vez:

- **isolíneas** de la carga, con su valor, por triangulación. Respetan el valor de cada pozo y **no pasan del contorno de los pozos**: nada se extrapola;
- **flechas grises**: gradiente y sentido del flujo en cada triángulo de pozos vecinos;
- **flecha naranja**: plano medio por todos los pozos (mínimos cuadrados), con R². No se dibuja con R² menor que 0,7.

Si hay más de una campaña, escriba la fecha o el período. Los pozos en el mismo lugar con cargas distintas (multinivel) se rechazan, con la explicación.

### 3. Gradiente hidráulico por tres pozos

Seleccione 3 pozos y reciba el gradiente (m/m), el azimut del flujo y la flecha.

### 4. Sondeos en la línea de la sección

Dibuje la línea y reciba, para cada sondeo, la **distancia**, el **desplazamiento** y el **lado**, más una página con los sondeos dibujados en su cota, el nivel de agua y la tabla. La misma sección también sale en **DXF**. El dibujo no interpreta las capas.

### 5. DXF para CAD

Sondeos en su coordenada real, con nombre, cota, agua, carga y profundidad, e isolíneas con la carga en Z. Cada cosa en una capa; los sondeos sin cota van en una aparte. Formato DXF R12.

## Límites

- La triangulación es lineal. Ríos, drenes, barreras y bombeo no entran en el cálculo: el trazado final es de quien interpreta.
- Hasta 3.000 pozos por mapa.

Desarrollo: vea el [LÉAME en portugués](README.md#desenvolvimento). Licencia: GPL-2.0-or-later.
