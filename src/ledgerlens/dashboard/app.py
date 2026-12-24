"""What ``ledgerlens dashboard`` has Streamlit run: the page, on the paths it was given.

A file beside no other module: Streamlit puts its script's folder first on the import path,
where the package's own ``model``, ``schema`` or ``report`` would answer for another's.
"""

import sys

from ledgerlens.dashboard import page

if __name__ == "__main__":  # as Streamlit runs it, and nothing that only imports it does
    page(*sys.argv[1:4])
