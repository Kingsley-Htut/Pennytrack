"""The Mac app: PennyTrack in its own window (ADR 0024, ADR 0026).

``shell`` starts everything in order, shows the window and stops it all
again. ``window`` is the real window. It is the only module that imports
pywebview or PyObjC, and only when it is used, so the rest of PennyTrack and
its tests run without them (ADR 0027).

Run the app from ``.venv`` with ``python -m pennytrack.desktop``.
"""
