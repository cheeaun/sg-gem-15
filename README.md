# Singapore DTM DEM

An interactive 3D terrain of Singapore, built from Google's 15 m GEM-15 digital terrain model and rendered with three.js.

![Screenshot of web app](./screenshots/screenshot-1.jpg)

![Screenshot of web app](./screenshots/screenshot-2.jpg)

![Screenshot of web app](./screenshots/screenshot-3.jpg)

## Features

- 3D relief of the whole island, with five colour ramps and a 10 m contour mode.
- Hover cross-sections: north–south and east–west profiles for the point under the cursor, using the terrain's own colours.
- Base map in Default, Grey (OneMap) and Satellite (Esri World Imagery) styles, with opacity and blend controls.
- Flat 2D map or tilted 3D view, with adjustable vertical exaggeration.
- Streams only the terrain needed for the current view from a 13.4 MB Cloud-Optimised GeoTIFF.

## Development

### Generate GeoTIFF
```bash
python3 -m venv .venv
.venv/bin/python -m pip install rasterio pyproj numpy requests
.venv/bin/python pipeline/gem15_singapore.py
```

### Run dev server

```
npm install
npm run dev
# → http://localhost:8123/
```

### Generate PMTiles DEM (optional)

The viewer reads the COG directly, but the same terrain is also available as a
MapLibre-ready `raster-dem` archive. This needs the [`pmtiles` CLI](https://github.com/protomaps/go-pmtiles/releases) on `PATH`:

```bash
.venv/bin/python pipeline/gem15_pmtiles.py            # z0–z14, WebP, Terrarium
pmtiles serve data/gem15_singapore                   # optional local tile server
```

`singapore_dem.pmtiles` is a Terrarium-encoded (`h = R·256 + G + B/256 − 32768 m`)
256 px tile pyramid in Web Mercator, one file served by HTTP range requests. In
MapLibre:

```json
"dem": { "type": "raster-dem", "url": "pmtiles://https://…/singapore_dem.pmtiles", "encoding": "terrarium" }
```

Measured sizes on the current dataset:

| Archive | Size | Note |
| --- | --- | --- |
| `singapore_dtm.tif` (COG) | 13.4 MB | Full 15 m source grid + 30/60/120/240 m overviews |
| `singapore_dem.pmtiles` (z14, WebP) | 10.1 MB | 9.5 m/px, the first level finer than the 15 m source |

The source is 15 m, at z≈13.35, so z14 is the first level that keeps every
source sample. No-data is encoded as 0 m and heights are floored at 0 m, because
Terrarium has no nodata value; reservoirs below sea level flatten.

## Deploy to GitHub Pages

Pushes to `main` build and publish the site automatically. In the repository
settings, set **Pages → Build and deployment → Source** to **GitHub Actions**.
You can also run the workflow manually from the Actions tab.

## Data and attribution

**Elevation — GEM-15 v1.1.** Google's Near-Global Elevation Models at 15 m, DTM band, EGM2008 orthometric metres. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**This dataset is produced by Google.**

The data was cropped to Singapore, masked to the national boundary and outlying islands, and converted to a Cloud-Optimised GeoTIFF; those are the changes made for this viewer.

Citations:

- Batchu, V. V., Neumann, M., Li, T., Allen, B., Zhang, J., & Van Arsdale, C. (2026). *GEM-15: Global surface and terrain elevation models (15 meters) from sub-meter optical stereo imagery.* EarthArXiv. [doi:10.31223/X55N75](https://doi.org/10.31223/X55N75)
- Elkhrachy, I. (2026). *Inherited reference artefacts in Google's GEM-15: orbit-geometry diagnosis, destriping and slope-adaptive fusion, validated with ICESat-2 and airborne lidar in drylands.* EarthArXiv. [doi:10.31223/X5DV5N](https://doi.org/10.31223/X5DV5N)

- Dataset: [GEM-15 v1.1 on Earth Engine](https://developers.google.com/earth-engine/datasets/catalog/projects_climate-and-sustainability_assets_gem-15_v1_1)
- Base map: [OneMap](https://www.onemap.gov.sg/), © OneMap contributors | [Singapore Land Authority](https://www.sla.gov.sg/)
- Satellite: [Esri World Imagery](https://www.esri.com/), © Esri, Vantor, Earthstar Geographics, and the GIS User Community

## Changelog

Dataset versions consumed by this viewer; each entry keeps its own version-to-version diff figure.

### GEM-15 v1.1 — current

![GEM-15 v1.0, v1.1 and their difference over Singapore](./screenshots/dem-v1-vs-v1.1.webp)

*Left and centre share one hypsometric colour ramp and hillshade; right is the signed difference from v1.0 at ±10 m (red = higher in v1.1, blue = lower, white = unchanged), from the 60 m overview.*

Measured from the two generated COGs on their identical grid, over the 3,171,954 land cells valid in both versions (the land mask is unchanged).

- **Vertical datum EGM96 → EGM2008**, so heights are now EGM2008 orthometric metres and absolute values shift slightly.
- **New DTM model with ALOS-track destriping**; the [catalog entry](https://developers.google.com/earth-engine/datasets/catalog/projects_climate-and-sustainability_assets_gem-15_v1_1) describes the method.
- **New source layout:** version-pinned COGs at `gem-15_v1.1.0/p0_p100/{cell}/dtm/zall/mosaic.tif` for the same two cells, `w103s1` and `w104s1`, on the same 15 m EPSG:32648 grid.
- **Singapore effect:** median −0.14 m, RMS 2.80 m; 53% of cells change more than 1 m and 1.4% more than 10 m, growing with elevation (RMS 1.6 m at 2–10 m, 6.8 m at 50–100 m) as buildings and canopy leave the terrain. The largest drop is −49.4 m (56.3 → 6.9 m at UTM 48N 374856, 144227). The summit rises 165.3 → 177.1 m near Bukit Timah, cells above 100 m go from 2,704 to 3,052, and cells below 0 m fall from 35,436 to 12,258. The area below 0 m sits a median 0.7 m higher, so reservoirs are closer to sea level.
- COG 13.43 MB (was 13.56 MB); height range −36.3…177.1 m (was −32.9…165.3 m); 0 cells clamped at the −40 m floor.

### GEM-15 v1.0

- Initial release used by this viewer: EGM96 orthometric heights, cells `gem-15/p0_p100/{cell}/dtm/zall/mosaic.tif` fetched via the GCS download API. Height range −32.9…165.3 m, 35,436 cells below 0 m.


