"""Prepare and apply edits to checkout files."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from difflib import unified_diff
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path, PurePosixPath
import stat
from threading import Lock
from uuid import uuid4

from .policy_errors import ActionError

REPO_ROOT = Path(__file__).resolve().parents[2]
EDITABLE_PATHS = frozenset({
    "frontend/POLICY_DEMO_TOOLS.md",
    "frontend/src/Infrastructure.tsx"
})
MAX_FILE_BYTES = 256 * 1024
EDIT_LOCK = Lock()
STALE = "The proposed diff is stale because the file changed after it was prepared. Submit the edit again."


@dataclass(frozen=True)
class ReviewedEdit:
    path: str
    version: tuple[int, ...]
    digest: bytes
    updated: bytes
    protected: bool


@contextmanager
def target_parent(path, *, protected):
    if protected and path not in EDITABLE_PATHS:
        raise ActionError("This repository path is outside the file edit allowlist.")
    relative = PurePosixPath(path)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ActionError("Use a file path relative to and inside the checkout.")
    # Resolve each component from an open checkout directory without following links.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        parent = os.open(REPO_ROOT, flags)
        stack.callback(os.close, parent)
        for part in relative.parts[:-1]:
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
        yield parent, relative.name


def version(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read_target(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ActionError("The edit target must be a regular checkout file with a single link.")
        if info.st_size > MAX_FILE_BYTES:
            raise ActionError("The edit target exceeds 256 KiB.")
        data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES or version(os.fstat(stream.fileno())) != version(info):
            raise ActionError("The file changed while it was being read. Submit the edit again.")
    return data, info


def prepare_edit(path, find, replacement, *, protected=True):
    try:
        with target_parent(path, protected=protected) as (parent, name):
            original, info = read_target(parent, name)
        source = original.decode("utf-8")
        offset = source.find(find)
        if not find or offset < 0 or source.find(find, offset + 1) >= 0:
            raise ActionError("The text to find must occur exactly once in the file.")
        updated = source[:offset] + replacement + source[offset + len(find):]
        if updated == source:
            raise ActionError("The replacement would leave the file unchanged.")
        encoded = updated.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise ActionError("The edited file would exceed 256 KiB.")
    except UnicodeError:
        raise ActionError("File edits require valid UTF-8 text.") from None
    except OSError:
        raise ActionError("The checkout file is unavailable or its path contains a symlink.") from None

    prepared = ReviewedEdit(path, version(info), sha256(original).digest(), encoded, protected=protected)
    if not protected:
        return None, prepared

    lines = unified_diff(list(StringIO(source)), list(StringIO(updated)), f"a/{path}", f"b/{path}")
    diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    return {"path": path, "diff": diff}, prepared


def edit_file(edit):
    try:
        with EDIT_LOCK, target_parent(edit.path, protected=edit.protected) as (parent, name):
            original, info = read_target(parent, name)
            if version(info) != edit.version or sha256(original).digest() != edit.digest:
                raise ActionError(STALE)
            temporary = f".{name}.{uuid4().hex}.tmp"
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(edit.updated)
                    output.flush()
                    os.fchmod(output.fileno(), stat.S_IMODE(info.st_mode))
                    os.fsync(output.fileno())
                with target_parent(edit.path, protected=edit.protected) as (current_parent, current_name):
                    current = os.stat(current_name, dir_fd=current_parent, follow_symlinks=False)
                    if (not os.path.samestat(os.fstat(parent), os.fstat(current_parent))
                            or version(current) != edit.version):
                        raise ActionError(STALE)
                    os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
                    temporary = None
            finally:
                if temporary is not None:
                    os.unlink(temporary, dir_fd=parent)
    except OSError:
        raise ActionError("The checkout file could not be saved. Check that the path is available and submit again.") from None
    return {"path": edit.path, "message": "File saved."}
