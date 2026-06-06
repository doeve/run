"""Catalog of supported languages, shared shape between api and worker.

The worker imports its own copy (worker/src/run_worker/languages.py) so the two
services stay decoupled; keep them in sync when adding a language.
"""

LANGUAGES = [
    {"id": "python", "version": "3.12", "image": "run/runtime-python:latest", "ext": ".py"},
    {"id": "node", "version": "20", "image": "run/runtime-node:latest", "ext": ".js"},
    {"id": "go", "version": "1.22", "image": "run/runtime-go:latest", "ext": ".go"},
    {"id": "c", "version": "gcc", "image": "run/runtime-c:latest", "ext": ".c"},
]

LANGUAGE_IDS = {lang["id"] for lang in LANGUAGES}
