# --- Exercise 2.5 (new idea: an atomic-write context manager) ------------------------------------
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, TextIO

@contextmanager
def atomic_write(path: str | Path) -> Iterator[TextIO]:
    """Write to a temp file and move it over `path` only if the block finishes without error.

    Readers never see a half-written file, and a crash leaves the old file untouched.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)  # Make sure the folder exists
    # The temp file must be in the SAME folder: os.replace is only atomic within one filesystem.
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:  # Wrap the OS-level handle
            yield file  # The caller writes inside the with-block
        os.replace(tmp_path, path)  # Success: swap the new file in, in one step
    except BaseException:  # Any failure (including Ctrl+C): throw the temp file away
        tmp_path.unlink(missing_ok=True)
        raise  # Re-raise the original exception unchanged
