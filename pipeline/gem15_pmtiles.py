#!/usr/bin/env python3
"""
gem15_pmtiles.py - encode the Singapore DTM as Terrarium raster-dem tiles in PMTiles.

Reads the Cloud-Optimised GeoTIFF written by gem15_singapore.py, reprojects it to
Web Mercator, slices it into a 256 px tile pyramid, encodes each tile as Terrarium
RGB (h = R*256 + G + B/256 - 32768 metres), packs them into MBTiles and converts
that to a single PMTiles archive with the pmtiles CLI.

Output (in ./data/gem15_singapore/, or --out DIR):
  singapore_dem.pmtiles   Terrarium-encoded raster-dem pyramid, z0 .. --maxzoom.
                          MapLibre reads it by byte range:
                          { type: "raster-dem", url: "pmtiles://.../singapore_dem.pmtiles",
                            encoding: "terrarium" }

The COG stays the viewer's source; this archive is the web-map-friendly copy for
MapLibre GL JS (or any client that speaks PMTiles + Terrarium).

Requirements:  the .venv with rasterio and numpy, plus the pmtiles CLI on PATH.
Usage:  .venv/bin/python pipeline/gem15_pmtiles.py [--maxzoom 14] [--out DIR]
"""

import argparse
import math
import os
import shutil
import sqlite3
import subprocess
import tempfile
import warnings

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject, transform_bounds

EARTH_R = 6378137.0
MERCATOR_EXTENT = math.pi * EARTH_R
TILE = 256
NODATA_SEA = 0.0  # no-data is encoded as sea level: Terrarium has no nodata value


def lon_to_merc_x(lon):
    return EARTH_R * math.radians(lon)


def lat_to_merc_y(lat):
    return EARTH_R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def encode_terrarium(h):
    """(h, w) float metres -> (3, h, w) uint8, h = R*256 + G + B/256 - 32768.

    Floor at 0 m: Terrarium has no nodata sentinel, so no-data pixels become sea
    level. Real land below 0 m (reservoirs, ~12k cells) is also floored: MapLibre
    renders negative elevations through the sea plane, and the sub-metre loss is
    invisible at this scale.
    """
    v = np.clip(h.astype("float64") + 32768.0, 32768.0, 65535.0 + 255 / 256)
    r = np.floor(v / 256.0)
    g = np.floor(v - r * 256.0)
    b = np.floor((v - np.floor(v)) * 256.0)
    return np.stack([r, g, b]).astype("uint8")


def overview_for(ds, target_res):
    """Pick the COG overview whose cell size is closest below the target resolution.

    Returns the 0-based rasterio overview index, or None for the base level.
    """
    levels = [(None, ds.width, abs(ds.transform.a))]
    for i, f in enumerate(ds.overviews(1)):
        with rasterio.open(ds.name, overview_level=i) as ov:
            levels.append((i, ov.width, abs(ds.transform.a) * f))
    best = max(levels, key=lambda lv: lv[2] if lv[2] <= target_res * 1.01 else -1)
    return best[0]


def build_mercator_grid(ds, z, bounds_ll):
    """Reproject one zoom's tile-aligned Mercator window from the COG."""
    west, south, east, north = bounds_ll
    span = 2 * MERCATOR_EXTENT / (1 << z)  # metres per tile
    px = span / TILE
    x0 = math.floor((lon_to_merc_x(west) + MERCATOR_EXTENT) / span) * span - MERCATOR_EXTENT
    y1 = (
        MERCATOR_EXTENT
        - math.floor((MERCATOR_EXTENT - lat_to_merc_y(north)) / span) * span
    )
    x1 = lon_to_merc_x(east)
    y0 = lat_to_merc_y(south)
    ntx = max(1, math.ceil((x1 - x0) / span))
    nty = max(1, math.ceil((y1 - y0) / span))
    tx0 = round((x0 + MERCATOR_EXTENT) / span)
    ty0 = round((MERCATOR_EXTENT - y1) / span)

    dst = np.full((nty * TILE, ntx * TILE), np.nan, dtype="float32")
    dst_transform = Affine(px, 0, x0, 0, -px, y1)

    level = overview_for(ds, px)
    open_opts = {} if level is None else {"overview_level": level}
    with rasterio.open(ds.name, **open_opts) as src:
        src_res = abs(src.transform.a)
        resampling = Resampling.average if px > 2 * src_res else Resampling.bilinear
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            reproject(
                source=rasterio.band(src, 1),
                destination=dst,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=float("nan"),
                dst_transform=dst_transform,
                dst_crs="EPSG:3857",
                dst_nodata=float("nan"),
                resampling=resampling,
            )
    return dst, tx0, ty0, "base" if level is None else f"ov{level}", resampling.name


def encode_tile(block, ext):
    h = np.nan_to_num(block, nan=NODATA_SEA)
    rgb = encode_terrarium(h)
    with rasterio.MemoryFile() as mem:
        with mem.open(
            driver=ext.upper(), width=TILE, height=TILE, count=3, dtype="uint8",
            **({"LOSSLESS": "YES"} if ext == "webp" else {"ZLEVEL": "9"}),
        ) as dst:
            dst.write(rgb)
        return mem.read()


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--cog",
        default=os.path.normpath(
            os.path.join(here, os.pardir, "data", "gem15_singapore", "singapore_dtm.tif")
        ),
    )
    ap.add_argument(
        "--out",
        default=os.path.normpath(os.path.join(here, os.pardir, "data", "gem15_singapore")),
    )
    ap.add_argument("--maxzoom", type=int, default=14)
    ap.add_argument("--format", choices=["png", "webp"], default="webp")
    ap.add_argument("--name", default="singapore_dem")
    ap.add_argument("--keep-mbtiles", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    with rasterio.open(args.cog) as ds:
        bounds_ll = transform_bounds(ds.crs, "EPSG:4326", *ds.bounds, densify_pts=21)
        print(f"COG {ds.width} x {ds.height} @ {abs(ds.transform.a):.0f} m, "
              f"bounds {bounds_ll[0]:.3f},{bounds_ll[1]:.3f} .. {bounds_ll[2]:.3f},{bounds_ll[3]:.3f}")

        tmpdir = tempfile.mkdtemp(prefix="gem15_")
        mbtiles = os.path.join(tmpdir, f"{args.name}.mbtiles")
        con = sqlite3.connect(mbtiles)
        con.executescript(
            "CREATE TABLE metadata (name TEXT, value TEXT);"
            "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER,"
            " tile_row INTEGER, tile_data BLOB);"
            "CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row);"
        )
        con.executemany(
            "INSERT INTO metadata VALUES (?, ?)",
            [
                ("name", args.name),
                ("format", args.format),
                ("type", "raster-dem"),
                ("version", "1"),
                ("encoding", "terrarium"),
                ("description", "GEM-15 v1.1 DTM over Singapore, Terrarium-encoded"),
                ("bounds", ",".join(f"{v:.6f}" for v in bounds_ll)),
                ("minzoom", "0"),
                ("maxzoom", str(args.maxzoom)),
            ],
        )

        total_tiles = 0
        for z in range(args.maxzoom + 1):
            grid, tx0, ty0, level, resampling = build_mercator_grid(ds, z, bounds_ll)
            nty, ntx = grid.shape[0] // TILE, grid.shape[1] // TILE
            valid = int(np.isfinite(grid).sum())
            zbytes = 0
            for ty in range(nty):
                for tx in range(ntx):
                    block = grid[ty * TILE:(ty + 1) * TILE, tx * TILE:(tx + 1) * TILE]
                    blob = encode_tile(block, args.format)
                    zbytes += len(blob)
                    con.execute(
                        "INSERT OR REPLACE INTO tiles VALUES (?, ?, ?, ?)",
                        (z, tx0 + tx, (1 << z) - 1 - (ty0 + ty), sqlite3.Binary(blob)),
                    )
                    total_tiles += 1
            con.commit()
            print(f"  z{z:2d}: {ntx:3d} x {nty:3d} tiles from overview level {level} "
                  f"({resampling}), {valid:9,d} valid px, {zbytes / 1e6:7.3f} MB encoded")
        con.close()

        pmtiles = os.path.join(args.out, f"{args.name}.pmtiles")
        subprocess.run(["pmtiles", "convert", mbtiles, pmtiles], check=True)
        print(f"\n  MBTiles (unique tiles) : {os.path.getsize(mbtiles):10,d} bytes")
        print(f"  PMTiles archive        : {os.path.getsize(pmtiles):10,d} bytes")
        print(f"  COG for comparison     : {os.path.getsize(args.cog):10,d} bytes")
        print(f"  tiles written          : {total_tiles:,}")
        if args.keep_mbtiles:
            kept = os.path.join(args.out, f"{args.name}.mbtiles")
            os.replace(mbtiles, kept)
            print(f"  MBTiles kept at        : {kept}")
        shutil.rmtree(tmpdir)


if __name__ == "__main__":
    main()
