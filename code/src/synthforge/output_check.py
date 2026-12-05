"""Compare a file we wrote with a reference file (the organisers'), from strictest to loosest:

    identical      the same bytes
    same content   XLSX: every file inside the zip is the same; only the zip compression differs
                   (compressed bytes depend on the zlib build, so they can differ between machines)
    same values    Parquet: the same table, written by a different library version (which the file records)
    different      none of the above
"""
from __future__ import annotations

import io
import zipfile


def compare_files(fmt: str, ours: bytes, reference: bytes) -> str:
    if ours == reference:
        return "identical"
    if fmt == "xlsx" and _same_zip_content(ours, reference):
        return "same content"
    if fmt == "parquet" and _same_table(ours, reference):
        return "same values"
    return "different"


def parquet_writer(data: bytes) -> str:
    """The library that wrote a Parquet file, e.g. 'parquet-cpp-arrow version 26.0.1'."""
    import pyarrow.parquet as pq
    return pq.ParquetFile(io.BytesIO(data)).metadata.created_by


def _same_zip_content(a: bytes, b: bytes) -> bool:
    with zipfile.ZipFile(io.BytesIO(a)) as za, zipfile.ZipFile(io.BytesIO(b)) as zb:
        return za.namelist() == zb.namelist() and all(za.read(n) == zb.read(n) for n in za.namelist())


def _same_table(a: bytes, b: bytes) -> bool:
    import pyarrow.parquet as pq
    return pq.read_table(io.BytesIO(a)).equals(pq.read_table(io.BytesIO(b)), check_metadata=True)
