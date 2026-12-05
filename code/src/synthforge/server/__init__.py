"""The web backend: the web app's API on top of the same pipeline as the command line.

    adapter.py  the web app's request (its config, profile and schema) -> our pipeline's input
    jobs.py     background generation jobs, their files, summary, report sections and bundle
    app.py      the FastAPI app: /api/v1/generation-jobs..., and the web app itself at /

    python -m synthforge serve            then open http://127.0.0.1:8000
"""
from .adapter import RequestError, Translation, translate

__all__ = ["RequestError", "Translation", "create_app", "translate"]


def create_app(*args, **kwargs):
    from .app import create_app as _create          # FastAPI is only needed when serving
    return _create(*args, **kwargs)
