"""Helpers shared by the output engines. None of them knows about a particular file format.

    layout.py   record shape: schema field order, dotted columns for nested objects, parent-first order
    text.py     text form of values: fixed-scale decimals, true/false, JSON-ready numbers
    files.py    where files go, splitting rows into parts, writing a header after counting rows
"""
