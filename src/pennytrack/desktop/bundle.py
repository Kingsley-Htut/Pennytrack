"""Whether PennyTrack is running inside the built PennyTrack.app.

Briefcase starts a built Mac app by running ``python -m <app name>``. The app
is named ``pennytrack``, so that its bundle identifier is the agreed
``io.github.kingsley-htut.pennytrack``, but ``python -m pennytrack`` is also
the 1.0 menu. ``pennytrack/__main__.py`` therefore asks this module which of
the two to run (ADR 0028). It needs no GUI library.
"""

from pathlib import Path, PurePath

# Where Briefcase puts the app's own code: the package is copied to
# <Name>.app/Contents/Resources/app/pennytrack/.
_CODE_FOLDERS = ("Contents", "Resources", "app", "pennytrack")


def running_in_app_bundle(package_file: str | PurePath) -> bool:
    """Return True if ``package_file`` is a file of the package inside an app.

    ``package_file`` is a module file directly inside the ``pennytrack``
    package, such as its ``__main__.py``. Inside PennyTrack.app that is
    ``<Name>.app/Contents/Resources/app/pennytrack/__main__.py``. Anywhere
    else, such as ``src/pennytrack`` or a virtual environment, it is not.
    The check reads the path only; it never looks at the disk.
    """
    parts = Path(package_file).parts
    if len(parts) < len(_CODE_FOLDERS) + 2:
        return False
    bundle = parts[-len(_CODE_FOLDERS) - 2]
    folders = parts[-len(_CODE_FOLDERS) - 1 : -1]
    return (
        bundle.endswith(".app")
        and len(bundle) > len(".app")
        and tuple(folders) == _CODE_FOLDERS
    )
