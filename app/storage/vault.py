"""The Obsidian vault's folder: finding the app's notes by their properties, and writing a note whole
or not at all (specs/016-obsidian-vault, research.md R3 and R4).

Every note goes through a hidden temporary file in its own folder, which Obsidian doesn't show, synced
to disk, then renamed into place: a crash leaves the old note or the new one, never part of one.
`create()` takes a name only if it's free, through a hard link, so a note the owner wrote in is never
replaced. Nothing here deletes a note: the only file ever removed is the app's own temporary file.
"""

import codecs
import errno
import os
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from app.errors import ConfigurationError, VaultError

# The property every note the app writes carries, saying which kind it is.
MARKER = "book-rag"

# How much of a note scan() reads: properties come first, and a vault of several thousand notes
# still reads in well under a second.
HEAD_LIMIT = 16 * 1024

TEMPORARY_PREFIX = ".book-rag-"
TEMPORARY_SUFFIX = ".tmp"

# A file system that takes no hard link answers one of these. create() then checks that the name is
# free and renames, which the lock below keeps from racing within the app.
_NO_HARD_LINKS = {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK}
_fallback_lock = threading.Lock()


@dataclass(frozen=True)
class VaultNote:
    """A note of the app's, as scan() finds it.

    Attributes:
        path: where it is, from the vault's root, with `/` separators.
        properties: its frontmatter, which has the `book-rag` property.
    """

    path: PurePosixPath
    properties: dict[str, Any]


class VaultFolder:
    """The vault's folder on disk.

    Args:
        root: the vault, which must exist.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    @classmethod
    def open(cls, root: Path) -> "VaultFolder":
        """The vault, once startup has checked that the app can write there. It checks the mode and the
        mount, and writes nothing: the app writes into the vault only when the owner saves.

        Raises:
            ConfigurationError: it isn't a folder, or the app's user can't write to it or enter it.
        """
        if not root.is_dir():
            raise ConfigurationError(
                f"The vault, VAULT_DIR={root}, isn't a folder. Set OBSIDIAN_VAULT in .env to an existing folder, "
                "and run make up."
            )
        if not os.access(root, os.W_OK | os.X_OK):
            raise ConfigurationError(
                f"The vault, VAULT_DIR={root}, can't be written to by the app's user (uid {os.getuid()}). Give that "
                "user the folder on the host (chown), or set APP_UID and APP_GID in .env to its owner's, and run "
                "make up."
            )
        return cls(root)

    def scan(self) -> list[VaultNote]:
        """Every note with a `book-rag` property, in path order.

        Hidden folders are skipped, `.obsidian` and `.trash` among them, and so are folders and files
        that are links: they may lead outside the vault. A note whose properties can't be read is the
        owner's, and is skipped too.
        """
        root = self.root.resolve()
        notes = []
        for folder, subfolders, names in os.walk(root):
            subfolders[:] = sorted(name for name in subfolders if not name.startswith("."))
            for name in sorted(names):
                path = Path(folder) / name
                if name.startswith(".") or not name.endswith(".md") or path.is_symlink():
                    continue
                properties = read_properties(path)
                if properties is not None and MARKER in properties:
                    notes.append(VaultNote(PurePosixPath(path.relative_to(root).as_posix()), properties))
        return sorted(notes, key=lambda note: note.path)

    def create(self, path: PurePosixPath, text: str) -> Path:
        """Write a new note, whole, making its folder if it's missing.

        Raises:
            FileExistsError: the name is taken; the file there is left as it was.
            VaultError: the path leads outside the vault.
            OSError: the note couldn't be written; nothing was.
        """
        target = self.inside(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = self._write_temporary(target.parent, text)
        try:
            try:
                os.link(temporary, target)
            except FileExistsError:
                raise
            except OSError as exc:
                if exc.errno not in _NO_HARD_LINKS:
                    raise
                with _fallback_lock:
                    if os.path.lexists(target):
                        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target)) from None
                    os.replace(temporary, target)
                    temporary = None
            _sync_folder(target.parent)
        finally:
            if temporary is not None:
                _remove(temporary)
        return target

    def replace(self, path: PurePosixPath, text: str) -> Path:
        """Write a note whole in place of the one there, or as a new note when there is none, making its
        folder if it's missing.

        Raises:
            VaultError: the path leads outside the vault.
            OSError: the note couldn't be written; the one there is as it was.
        """
        target = self.inside(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = self._write_temporary(target.parent, text)
        try:
            os.replace(temporary, target)
            temporary = None
            _sync_folder(target.parent)
        finally:
            if temporary is not None:
                _remove(temporary)
        return target

    def folder(self, path: PurePosixPath) -> Path:
        """Make a folder and the parents it needs, keeping those that exist.

        Raises:
            VaultError: the path leads outside the vault.
        """
        target = self.inside(path)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def new_folder(self, path: PurePosixPath) -> Path:
        """Make a folder that doesn't exist yet, in a folder that does: the way to claim a name that
        another process may be claiming too.

        Raises:
            FileExistsError: something already has that name.
            VaultError: the path leads outside the vault.
        """
        target = self.inside(path)
        target.mkdir()
        return target

    def exists(self, path: PurePosixPath) -> bool:
        """Whether anything, a link included, has that name."""
        return os.path.lexists(self.inside(path))

    def inside(self, path: PurePosixPath) -> Path:
        """Where a path from the vault's root is on disk.

        Raises:
            VaultError: it is absolute, empty or has a `..` part, or it resolves outside the vault,
                through a link.
        """
        parts = path.parts
        if not parts or path.is_absolute() or ".." in parts:
            raise VaultError(f"{path} leads outside the vault: the note wasn't saved.")
        target = self.root.joinpath(*parts)
        if not target.resolve().is_relative_to(self.root.resolve()):
            raise VaultError(f"{path} leads outside the vault: the note wasn't saved.")
        return target

    def _write_temporary(self, folder: Path, text: str) -> Path:
        """The text in a new hidden file of the folder, synced to disk."""
        data = (text if text.endswith("\n") else text + "\n").encode("utf-8")
        temporary = folder / f"{TEMPORARY_PREFIX}{secrets.token_hex(8)}{TEMPORARY_SUFFIX}"
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
        except BaseException:
            _remove(temporary)
            raise
        return temporary


def read_properties(path: Path) -> dict[str, Any] | None:
    """A note's frontmatter, between the `---` that opens the file and the next `---` line, within
    the first HEAD_LIMIT bytes. None when there is none, or it isn't a mapping YAML can read.

    A note longer than that is cut, and the cut may fall inside a character, as it does in a long
    summary or book note in Portuguese: only that character's first bytes are dropped. A byte that
    isn't UTF-8 anywhere else makes the note the owner's."""
    try:
        with path.open("rb") as file:
            data = file.read(HEAD_LIMIT + 1)
        cut = len(data) > HEAD_LIMIT
        head = codecs.getincrementaldecoder("utf-8")("strict").decode(data[:HEAD_LIMIT], final=not cut)
    except (OSError, UnicodeDecodeError):
        return None
    lines = head.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.rstrip("\r\n") == "---" and line.endswith(("\n", "\r")):
            try:
                properties = yaml.safe_load("".join(lines[1:index]))
            except yaml.YAMLError:
                return None
            return properties if isinstance(properties, dict) else None
    return None


def _sync_folder(folder: Path) -> None:
    """Sync a folder's entries to disk, so a rename survives a crash. A file system that can't sync a
    folder still keeps the note whole."""
    try:
        descriptor = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _remove(temporary: Path) -> None:
    """Remove one of the app's own temporary files, if it's still there."""
    try:
        temporary.unlink()
    except FileNotFoundError:
        pass
