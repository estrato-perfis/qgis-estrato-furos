# Estrato: furos e poços (QGIS plugin)

[Português](README.md) · [Español](README.es.md)

From a spreadsheet of boreholes and wells to a **potentiometric map**, a **section line** and a **DXF**, inside QGIS. For site investigation, monitoring wells and hydrogeology.

![Potentiometric map with fictitious data](imagens/mapa.png)

By [Estrato Perfis](https://estratoperfis.com.br): SPT borehole logs, monitoring wells and 2D geological sections.

> Calculation aid. It does not replace standards or the professional in charge. The data in the pictures is fictitious.

[Page in the official QGIS repository](https://plugins.qgis.org/plugins/estrato_furos/) · To cite: [DOI 10.5281/zenodo.24248218](https://doi.org/10.5281/zenodo.24248218)

## One-minute start

1. In QGIS, open **Plugins → Manage and Install Plugins**, search for **Estrato** and install it.
2. Click the Estrato toolbar button, then **Open the example (fictitious data)**. The map above appears, ready.
3. For your own data, use **Save the spreadsheet template**, fill it in and open it with **Load boreholes and wells**.

The tools are also in **Plugins → Estrato: furos e poços** and in the Processing Toolbox, and they work in the model designer and in `qgis_process`. The interface follows the QGIS language: Portuguese, Spanish, or English for all others. It runs on QGIS 3 (3.22 or newer) and QGIS 4 with no extra dependencies. No data leaves your computer.

## What it does

### 1. Load boreholes and wells

Opens CSV, Excel (`.xlsx`, `.xls`) or LibreOffice (`.ods`) and creates labelled points in **SIRGAS 2000 / UTM**. Computes **hydraulic head**: elevation minus depth to water.

| Column | Required | Notes |
|---|---|---|
| `name` | yes | also `well`, `borehole`, `id` |
| `easting`, `northing` | yes* | metres, UTM; also `E`/`N`, `x`/`y` |
| `zone` | yes* | `22`, `22S`, `22J`. If the column is missing, pick the zone in the dialog |
| `latitude`, `longitude` | * | instead of E, N and zone. Decimal degrees or `27°35'48.8"S` |
| `hemisphere` | no | `S` or `N`. If missing, S is assumed, with a warning |
| `elevation` | no | collar elevation, metres. If there is a `toc` (top of casing) column, head uses it |
| `depth to water` | no | metres |
| `total depth` | no | metres |
| `date` | no | of the measurement: `YYYY-MM-DD` or `DD/MM/YYYY`. If any date in the file proves that the month comes first, all are read that way, with a warning |

Column order, accents, case and units in the header, such as "Elevation (m)", do not matter. Other columns are kept in the layer. The output CRS covers UTM zones 18S to 25S and 18N to 22N.

The log shows **which columns were recognised** and which were left out of the calculation. Columns in feet, such as `Elevation (ft)`, are converted to metres. One row per measurement.

**Doubtful data becomes a warning**, in the log and in the layer's "warning" field (stored as `aviso`), and **a doubtful head is not computed**:

- elevation 0.00 (usually an empty field), water deeper than the hole, top of casing missing in one well, a water-level column that looks like an elevation, free product without a corrected head, `1,105` that could be 1.105 or 1105;
- swapped E and N, mixed zones, a point far from the others, coordinates in SAD 69 or another datum (not converted), a position that disagrees with latitude and longitude;
- repeated wells, wells that change elevation or position, mixed monitoring rounds, ambiguous dates and skipped rows.

### 2. Potentiometric map

In one run:

- labelled head **contours** by triangulation. They honour each measured value and **never extend beyond the wells**: nothing is extrapolated;
- **grey arrows**: gradient and flow direction in each triangle of neighbouring wells;
- **orange arrow**: least-squares plane through all wells, with R², which tells whether one gradient represents the area. It is not drawn when R² is below 0.7.

If the layer has more than one monitoring round, type the date or period. Wells marked as excluded are left out. Wells at the same place with different heads (nested wells) are refused, with an explanation. Works with any point layer, anywhere in the world.

### 3. Three-point hydraulic gradient

Select 3 wells to get the gradient (m/m), the flow azimuth and an arrow. Nearly aligned wells are refused, different dates raise a warning, and the log says when a 1 cm reading error is enough to turn the flow direction.

### 4. Boreholes along a section line

Draw the section line and get, for each borehole, the **distance** along the line, the **offset** and the **side**, plus a page with the boreholes drawn at true elevation, water levels and a table. The same section can be saved as **DXF**. The drawing does not interpret layers.

### 5. DXF for CAD

Boreholes at real coordinates, with name, elevation, water level, head and depth, and contours with head as Z. Each item goes on its own layer; boreholes without elevation go on a separate one. Format: DXF R12.

## Limits

- Triangulation is linear. Rivers, drains, walls and pumping are not considered: the final map belongs to whoever interprets it.
- Up to 3,000 wells per map.

Development notes are in the [Portuguese README](README.md#desenvolvimento). License: GPL-2.0-or-later.
