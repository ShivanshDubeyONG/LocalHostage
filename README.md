# LocalHostage

A local developer tool that runs the same user flow against your localhost app and your deployed app, and reports where they behave differently.

Work in progress. Right now only the package skeleton and `localhostage --version` exist.

## Install (development)

```
python -m venv venv
venv\Scripts\activate        # Windows
pip install -e ".[dev]"
python -m pytest -q
```
