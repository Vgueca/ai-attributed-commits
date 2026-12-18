"""Path components used by the diffusion and historical metrics."""
import os


def subsystem_name(path: str) -> str:
    """Top-level directory or root for files with no parent directory."""
    # PyDriller returns native separators. Preserve literal backslashes in POSIX filenames.
    first, sep, _ = path.replace(os.sep, "/").partition("/")
    return first if sep else "root"
