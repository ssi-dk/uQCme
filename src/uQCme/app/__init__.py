"""Streamlit app module for uQCme.

Note: This module requires the 'app' or 'all' extras to be installed:
    pip install ".[app]"   # from a source checkout
"""

__all__ = ["QCDashboard", "main"]


# Load dashboard objects lazily so app extras stay optional.
def __getattr__(name):
    if name in __all__:
        from uQCme.app.main import QCDashboard, main

        return {"main": main, "QCDashboard": QCDashboard}[name]
    raise AttributeError(name)
