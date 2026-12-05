"""The dataset: the rows the generator makes once and every output engine writes.

    model.py     Dataset: a canonical schema + rows for each entity (lists, or streamed)
    values.py    how each type is held in a row, and typed() for Parquet and SQL
    readers.py   read existing JSON / JSON Lines data files into a Dataset
"""
from .model import Dataset, Row, RowSource
from .readers import load_dataset, read_rows
from .values import NotTyped, parse_date, parse_timestamp, typed

__all__ = ["Dataset", "NotTyped", "Row", "RowSource", "load_dataset", "parse_date", "parse_timestamp",
           "read_rows", "typed"]
