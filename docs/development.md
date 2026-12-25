# Checking the core

Check the catalogue and the core from the repository's root (Python 3.11 or later; the tests that apply operations need
IfcOpenShell and are skipped without it):

    python -I tools/check_catalogue.py
    python -I tools/operation_fields.py
    python -I tools/conformance.py
    python -I -m unittest discover -s tests

`tests/test_readme.py` keeps the README true: the version, the number of operations, the catalogue's version, the links and the
example. After a new version or operation, let the tool write the numbers:

    python -I tools/readme_facts.py --write

`python tools/try_readme.py` does what the README says, block by block, in an empty folder; GitHub runs it on Windows, Linux and Mac.
