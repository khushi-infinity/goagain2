"""SynthForge (UC08): configurable synthetic data generator.

Stage 1 lives here today: read a schema written in any supported format and turn
it into one common format, the organisers' canonical JSON (canonical_version 1.0).

    from synthforge.converters import convert_file

    result = convert_file("retail_orders.sql")
    print(result.schema.to_json())   # the common format
    for note in result.notes:        # what was guessed, what the source could not say
        print(note)

Package layout:
    canonical/    the common format (Pydantic models) and its consistency checks
    converters/   one module per input format, all producing the common format
    compare.py    compares two canonical schemas (ours vs the organisers')
    samples.py    reads the organisers' sample files straight from their zip
    cli.py        command line: python -m synthforge --help
"""

__version__ = "0.1.0"
