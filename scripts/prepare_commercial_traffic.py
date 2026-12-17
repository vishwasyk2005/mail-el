"""Aggregate the World Bank commercial ship-density GeoTIFF for offline regional routing."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

import numpy as np
import rasterio
from rasterio.windows import Window

from backend.services.traffic_density import ARCHIVE
from backend.config import PROCESSED


def prepare(archive, output):
    west, south, east, north, step = 54., -6., 101., 31., .05
    rows, cols = round((north-south)/step), round((east-west)/step)
    counts = np.zeros((rows, cols), dtype=np.uint64)
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    with tempfile.TemporaryDirectory() as work, ZipFile(archive) as bundle:
        files = [f for f in bundle.namelist() if f.lower().endswith(('.tif', '.tiff')) and 'commercial' in f.lower()]
        if len(files) != 1:
            raise ValueError('Expected one commercial density GeoTIFF')
        tif = Path(work)/'commercial.tif'
        with bundle.open(files[0]) as src, tif.open('wb') as dst:
            shutil.copyfileobj(src, dst, 1024*1024)
        with rasterio.open(tif) as src:
            transform = src.transform
            if (src.crs != rasterio.crs.CRS.from_epsg(4326) or transform.b or transform.d or
                    transform.a <= 0 or transform.e >= 0 or src.count != 1):
                raise ValueError('Expected a north-up WGS84 single-band raster')
            if not (src.bounds.left <= west < east <= src.bounds.right and src.bounds.bottom <= south < north <= src.bounds.top):
                raise ValueError('Source raster does not cover the routing region')
            # Assign native pixel centres to regional cells, summing the original
            # hourly report counts. No-data cells contribute no observations.
            xx = transform.c + (np.arange(src.width)+.5)*transform.a
            yy = transform.f + (np.arange(src.height)+.5)*transform.e
            x = np.flatnonzero((xx >= west) & (xx < east))
            y = np.flatnonzero((yy <= north) & (yy > south))
            columns = np.floor((xx[x]-west)/step).astype(int)
            for start in range(0, len(y), 128):
                batch = y[start:start+128]
                values = src.read(1, window=Window(x[0], batch[0], len(x), len(batch)), masked=True).filled(0)
                if not np.isfinite(values).all() or (values < 0).any() or (values != np.floor(values)).any():
                    raise ValueError('Invalid AIS report counts')
                for index, line in zip(batch, values):
                    row = int((north-yy[index])/step)
                    counts[row] += np.bincount(columns, weights=line, minlength=cols).astype(np.uint64)
    if not counts.any():
        raise ValueError('Source contains no commercial reports in the region')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix='.npz', delete=False) as f:
        temp = Path(f.name)
    try:
        np.savez_compressed(temp, counts=counts, west_north_step=[west,north,step], format_version=1,
                            source_url=ARCHIVE, archive_sha256=digest)
        os.replace(temp, output)
    finally:
        temp.unlink(missing_ok=True)
    print(f'{output}: {rows} x {cols} cells; {np.count_nonzero(counts):,} cells with commercial traffic')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='World Bank Ship Density - Commercial ZIP')
    parser.add_argument('--output', type=Path, default=PROCESSED/'commercial_traffic.npz')
    args = parser.parse_args()
    prepare(args.archive, args.output)
