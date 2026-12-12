"""The vault's folder: notes written whole or not at all, never clobbered, never outside the vault, and
found by their properties (specs/016-obsidian-vault, research.md R3 and R4)."""

import errno
import os
import re
import stat
import subprocess
import sys
import threading
from pathlib import Path, PurePosixPath

import pytest

from app.errors import ConfigurationError, VaultError
from app.storage import vault as vault_module
from app.storage.vault import HEAD_LIMIT, VaultFolder, VaultNote


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    root.mkdir()
    return root


@pytest.fixture
def folder(root: Path) -> VaultFolder:
    return VaultFolder(root)


def files(root: Path) -> dict[str, bytes]:
    """Every file under the root, hidden ones included, with its bytes."""
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def test_create_writes_a_new_note_and_leaves_no_temporary_file(folder, root):
    written = folder.create(PurePosixPath("Book/Note.md"), "# Note\n")

    assert written == root / "Book" / "Note.md"
    assert files(root) == {"Book/Note.md": b"# Note\n"}


def test_create_ends_the_text_with_a_newline(folder, root):
    folder.create(PurePosixPath("Note.md"), "# Note")

    assert (root / "Note.md").read_text() == "# Note\n"


def test_create_never_replaces_a_note_and_leaves_it_as_it_was(folder, root):
    (root / "Note.md").write_text("the owner's words\n")

    with pytest.raises(FileExistsError):
        folder.create(PurePosixPath("Note.md"), "# Note\n")

    assert files(root) == {"Note.md": b"the owner's words\n"}


@pytest.mark.parametrize("refusal", [errno.EPERM, errno.ENOTSUP, errno.EXDEV])
def test_without_hard_links_create_still_writes_and_still_never_replaces(folder, root, monkeypatch, refusal):
    def no_links(source, target):
        raise OSError(refusal, os.strerror(refusal))

    monkeypatch.setattr(vault_module.os, "link", no_links)
    folder.create(PurePosixPath("New.md"), "new\n")
    (root / "Taken.md").write_text("taken\n")

    with pytest.raises(FileExistsError):
        folder.create(PurePosixPath("Taken.md"), "other\n")

    assert files(root) == {"New.md": b"new\n", "Taken.md": b"taken\n"}


def test_replace_swaps_the_text_through_a_hidden_temporary_file_in_the_same_folder(folder, root, monkeypatch):
    (root / "Book").mkdir()
    (root / "Book" / "Summary.md").write_text("old\n")
    renames = []
    real_replace = os.replace

    def recording_replace(source, target):
        renames.append((Path(source), Path(target)))
        real_replace(source, target)

    monkeypatch.setattr(vault_module.os, "replace", recording_replace)
    folder.replace(PurePosixPath("Book/Summary.md"), "new\n")

    assert files(root) == {"Book/Summary.md": b"new\n"}
    [(source, target)] = renames
    assert source.parent == target.parent == root / "Book"
    assert source.name.startswith(".book-rag-") and source.name.endswith(".tmp")


def test_replace_creates_the_note_when_there_is_none(folder, root):
    folder.replace(PurePosixPath("Summary.md"), "first\n")

    assert files(root) == {"Summary.md": b"first\n"}


def test_a_replace_that_fails_leaves_the_old_note_and_removes_only_its_own_temporary_file(folder, root, monkeypatch):
    (root / "Summary.md").write_text("old\n")
    (root / "Other.md").write_text("other\n")
    (root / ".book-rag-someone-else.tmp").write_text("not ours\n")

    def failing_replace(source, target):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(vault_module.os, "replace", failing_replace)
    with pytest.raises(OSError):
        folder.replace(PurePosixPath("Summary.md"), "new\n")

    assert files(root) == {
        ".book-rag-someone-else.tmp": b"not ours\n",
        "Other.md": b"other\n",
        "Summary.md": b"old\n",
    }


def test_a_write_that_fails_before_the_rename_leaves_nothing_behind(folder, root, monkeypatch):
    (root / "Summary.md").write_text("old\n")

    def failing_fsync(descriptor):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(vault_module.os, "fsync", failing_fsync)
    with pytest.raises(OSError):
        folder.replace(PurePosixPath("Summary.md"), "new\n")
    with pytest.raises(OSError):
        folder.create(PurePosixPath("New.md"), "new\n")

    assert files(root) == {"Summary.md": b"old\n"}


def test_folder_makes_the_folders_it_needs_and_keeps_those_that_exist(folder, root):
    (root / "Book").mkdir()
    (root / "Book" / "kept.md").write_text("kept\n")

    made = folder.folder(PurePosixPath("Book/02 Chapter"))

    assert made == root / "Book" / "02 Chapter" and made.is_dir()
    assert files(root) == {"Book/kept.md": b"kept\n"}


@pytest.mark.parametrize("path", ["../outside.md", "Book/../../outside.md", "/etc/outside.md", ""])
def test_a_path_that_could_leave_the_vault_is_refused(folder, path):
    with pytest.raises(VaultError) as raised:
        folder.inside(PurePosixPath(path))

    assert "leads outside the vault: the note wasn't saved." in str(raised.value)


def test_a_folder_that_links_outside_the_vault_is_refused(folder, root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "Linked").symlink_to(outside)

    with pytest.raises(VaultError):
        folder.create(PurePosixPath("Linked/Note.md"), "# Note\n")
    with pytest.raises(VaultError):
        folder.folder(PurePosixPath("Linked/Chapter"))

    assert list(outside.iterdir()) == []


def note(root: Path, path: str, text: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def test_scan_finds_the_apps_notes_by_their_properties(folder, root):
    note(root, "Renamed/Book.md", "---\nbook-rag: book\nchecksum: abc\n---\n# Book\n")
    note(root, "Renamed/01 One/01 One.md", "---\nbook-rag: chapter\nnumber: 1\n---\n")
    note(root, "Mine.md", "---\ntags: [reading]\n---\nmy own note\n")
    note(root, "Plain.md", "no properties at all\n")

    assert folder.scan() == [
        VaultNote(PurePosixPath("Renamed/01 One/01 One.md"), {"book-rag": "chapter", "number": 1}),
        VaultNote(PurePosixPath("Renamed/Book.md"), {"book-rag": "book", "checksum": "abc"}),
    ]


def test_scan_skips_obsidians_folders_hidden_folders_and_folders_linking_elsewhere(folder, root, tmp_path):
    book = "---\nbook-rag: book\nchecksum: abc\n---\n"
    note(root, ".obsidian/Book.md", book)
    note(root, ".trash/Book.md", book)
    note(root, "Books/.hidden/Book.md", book)
    elsewhere = tmp_path / "elsewhere"
    note(elsewhere, "Book.md", book)
    (root / "Linked").symlink_to(elsewhere)

    assert folder.scan() == []


@pytest.mark.parametrize(
    "text",
    [
        "---\nbook-rag: [unclosed\n---\n",  # YAML that doesn't parse
        "---\n- a list\n- not a mapping\n---\n",
        "---\nbook-rag: book\n",  # never closed
        "\n---\nbook-rag: book\n---\n",  # not at the start
        "---\nbook-rag: book\n" + "x: y\n" * (HEAD_LIMIT // 5) + "---\n",  # closed past the limit
    ],
)
def test_scan_ignores_properties_it_cant_read(folder, root, text):
    note(root, "Odd.md", text)

    assert folder.scan() == []


@pytest.mark.parametrize("character", ["ç", "—"])
def test_scan_finds_a_note_longer_than_it_reads_wherever_its_head_is_cut(folder, root, character):
    """The cut at HEAD_LIMIT may fall inside a character: a long summary, or the owner's writing in a
    book card, in Portuguese, say. The note is still found, or its book would get a new folder and its
    summary a second note of its type (FR-020, FR-011)."""
    head = b"---\nbook-rag: summary\nsummary-type: standard\n---\n"
    size = len(character.encode())
    for offset in range(size + 1):
        body = b"x" * (HEAD_LIMIT - len(head) - offset) + character.encode() * 100
        (root / f"Long {offset}.md").write_bytes(head + body)

    assert [note.path.name for note in folder.scan()] == [f"Long {offset}.md" for offset in range(size + 1)]


@pytest.mark.parametrize(
    "data",
    [
        b"---\nbook-rag: book\ntitle: \xffx\n---\n" + b"y" * HEAD_LIMIT,  # a byte UTF-8 never has
        b"---\nbook-rag: book\ntitle: \xc3x\n---\n" + b"y" * HEAD_LIMIT,  # a character cut short inside
        b"---\nbook-rag: book\n---\na short note cut short at its end \xc3",  # nothing cut it but itself
    ],
)
def test_scan_still_ignores_a_note_that_isnt_utf8_before_the_cut(folder, root, data):
    (root / "Odd.md").write_bytes(data)

    assert folder.scan() == []


def test_scan_ignores_files_that_arent_notes_and_its_own_temporary_files(folder, root):
    book = "---\nbook-rag: book\nchecksum: abc\n---\n"
    note(root, "Book.txt", book)
    note(root, ".book-rag-1234.tmp", book)

    assert folder.scan() == []


def test_new_folder_claims_a_free_name_only(folder, root):
    assert folder.new_folder(PurePosixPath("Book")) == root / "Book"

    with pytest.raises(FileExistsError):
        folder.new_folder(PurePosixPath("Book"))


def test_exists_sees_folders_notes_and_broken_links(folder, root, tmp_path):
    (root / "Folder").mkdir()
    (root / "Note.md").write_text("note\n")
    (root / "Broken").symlink_to(root / "nowhere")

    assert [folder.exists(PurePosixPath(name)) for name in ("Folder", "Note.md", "Broken", "Free")] == [
        True,
        True,
        True,
        False,
    ]


def test_opening_the_vault_checks_it_and_writes_nothing(root):
    assert VaultFolder.open(root).root == root
    assert list(root.iterdir()) == []


def test_a_vault_that_isnt_a_folder_stops_the_app(tmp_path):
    for path in (tmp_path / "missing", tmp_path / "file"):
        if path.name == "file":
            path.write_text("")
        with pytest.raises(ConfigurationError) as raised:
            VaultFolder.open(path)

        assert str(raised.value) == (
            f"The vault, VAULT_DIR={path}, isn't a folder. Set OBSIDIAN_VAULT in .env to an existing folder, "
            "and run make up."
        )


@pytest.mark.skipif(os.getuid() == 0, reason="root writes whatever the mode says")
def test_a_vault_the_app_cant_write_to_stops_the_app_naming_its_user(root):
    root.chmod(0o555)
    try:
        with pytest.raises(ConfigurationError) as raised:
            VaultFolder.open(root)
    finally:
        root.chmod(0o755)

    assert str(raised.value).startswith(f"The vault, VAULT_DIR={root}, can't be written to by the app's user (uid ")
    assert "set APP_UID and APP_GID in .env" in str(raised.value)


# The vault's lock and adding at the end of a questions file (research.md R12).

HOLDER = """
import sys
from pathlib import Path
from app.storage.vault import VaultFolder

with VaultFolder(Path(sys.argv[1])).lock():
    print("locked", flush=True)
    sys.stdin.readline()
"""


def take_lock_in_a_thread(folder: VaultFolder) -> tuple[threading.Thread, threading.Event]:
    """A thread that takes the lock, says so, and lets it go at once."""
    acquired = threading.Event()

    def take() -> None:
        with folder.lock():
            acquired.set()

    thread = threading.Thread(target=take, daemon=True)
    thread.start()
    return thread, acquired


def listing(root: Path) -> list[str]:
    """Every name under the root, hidden ones and folders included."""
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def test_the_lock_holds_off_another_process_until_it_lets_go(folder, root):
    (root / "Book").mkdir()
    before = listing(root)
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(root)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        cwd=Path(__file__).resolve().parents[2],
    )
    try:
        assert holder.stdout.readline().strip() == "locked"
        thread, acquired = take_lock_in_a_thread(folder)
        assert not acquired.wait(0.3)
        holder.stdin.write("\n")
        holder.stdin.flush()
        assert acquired.wait(10)
        thread.join(10)
    finally:
        holder.kill()
        holder.wait(10)
    assert listing(root) == before


APPENDER = """
import sys
from pathlib import Path, PurePosixPath
from app.storage.vault import VaultFolder

folder, name, count = VaultFolder(Path(sys.argv[1])), sys.argv[2], int(sys.argv[3])
print("ready", flush=True)
sys.stdin.readline()
for index in range(count):
    with folder.lock():
        folder.append(PurePosixPath("Book/Questions and answers.md"), f"## {name} {index}\\n\\nThe answer, whole.\\n")
print("done", flush=True)
"""


def test_two_processes_adding_entries_to_one_questions_file_at_once_keep_every_entry_whole(folder, root):
    """What two saves do to one questions file, from the tabs' server and a command run beside it
    (research.md R11, R12): each takes the vault's lock, then adds its entry."""
    (root / "Book").mkdir()
    opening = '---\nbook-rag: "questions"\n---\nThe questions saved about the book, oldest first.\n'
    (root / "Book" / "Questions and answers.md").write_text(opening, encoding="utf-8")
    count = 200  # enough overlap that, without the lock, entries are lost on every run
    appenders = [
        subprocess.Popen(
            [sys.executable, "-c", APPENDER, str(root), name, str(count)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=Path(__file__).resolve().parents[2],
        )
        for name in ("tab", "command")
    ]
    try:
        assert [appender.stdout.readline().strip() for appender in appenders] == ["ready", "ready"]
        for appender in appenders:  # both start at once
            appender.stdin.write("\n")
            appender.stdin.flush()
        assert [appender.stdout.readline().strip() for appender in appenders] == ["done", "done"]
        assert [appender.wait(30) for appender in appenders] == [0, 0]
    finally:
        for appender in appenders:
            appender.kill()
            appender.wait(10)

    text = (root / "Book" / "Questions and answers.md").read_text(encoding="utf-8")
    assert text.startswith(opening)
    entries = re.findall(r"^## (\w+) (\d+)\n\nThe answer, whole\.\n", text, flags=re.MULTILINE)
    assert sorted(entries) == sorted((name, str(index)) for name in ("tab", "command") for index in range(count))
    assert text.count("## ") == 2 * count
    for name in ("tab", "command"):  # each process's entries in the order it added them
        assert [int(index) for who, index in entries if who == name] == list(range(count))
    assert listing(root) == ["Book", "Book/Questions and answers.md"]


def test_the_lock_holds_off_another_thread_and_writes_nothing(folder, root):
    before = listing(root)
    with folder.lock():
        thread, acquired = take_lock_in_a_thread(folder)
        assert not acquired.wait(0.3)
    assert acquired.wait(10)
    thread.join(10)
    assert listing(root) == before


def test_the_lock_is_let_go_when_the_save_inside_it_fails(folder):
    with pytest.raises(RuntimeError), folder.lock():
        raise RuntimeError("the save failed")

    thread, acquired = take_lock_in_a_thread(folder)
    assert acquired.wait(10)
    thread.join(10)


@pytest.mark.parametrize(
    ("held", "added"),
    [
        (b"---\nbook-rag: questions\n---\nFirst.\n", b"---\nbook-rag: questions\n---\nFirst.\n\n## Next\n"),
        (b"the owner's last line, without a break", b"the owner's last line, without a break\n\n## Next\n"),
        (b"", b"## Next\n"),
    ],
)
def test_append_adds_the_text_after_a_blank_line_and_keeps_every_byte_before_it(folder, root, held, added):
    (root / "Questions.md").write_bytes(held)

    folder.append(PurePosixPath("Questions.md"), "## Next")

    assert files(root) == {"Questions.md": added}


def test_append_keeps_bytes_that_arent_utf8_as_they_are(folder, root):
    held = b"Notas do dono: " + b"\xe9\xff\xfe caf\xe9\n"
    (root / "Questions.md").write_bytes(held)

    folder.append(PurePosixPath("Questions.md"), "## Próxima pergunta\n")

    assert (root / "Questions.md").read_bytes() == held + "\n## Próxima pergunta\n".encode()


def test_append_keeps_the_files_mode(folder, root):
    (root / "Questions.md").write_text("first\n")
    (root / "Questions.md").chmod(0o640)

    folder.append(PurePosixPath("Questions.md"), "second\n")

    assert stat.S_IMODE((root / "Questions.md").stat().st_mode) == 0o640


def test_append_reads_again_a_file_saved_meanwhile_and_adds_after_what_was_saved(folder, root, monkeypatch):
    path = root / "Questions.md"
    path.write_text("first\n")
    real_write = VaultFolder._write_temporary
    calls = []

    def obsidian_saves_meanwhile(self, target_folder, data, mode=None):
        calls.append(data)
        if len(calls) == 1:
            path.write_text("first\nthe owner's line, saved by Obsidian\n")
        return real_write(self, target_folder, data, mode)

    monkeypatch.setattr(VaultFolder, "_write_temporary", obsidian_saves_meanwhile)
    folder.append(PurePosixPath("Questions.md"), "## Next\n")

    assert len(calls) == 2
    assert files(root) == {"Questions.md": b"first\nthe owner's line, saved by Obsidian\n\n## Next\n"}


def test_append_refuses_a_file_that_keeps_changing_and_leaves_it_as_it_was_last_saved(folder, root, monkeypatch):
    path = root / "Questions.md"
    path.write_text("first\n")
    real_write = VaultFolder._write_temporary
    saves = []

    def obsidian_saves_every_time(self, target_folder, data, mode=None):
        written = real_write(self, target_folder, data, mode)
        saves.append(f"save {len(saves) + 1}\n")
        path.write_text("first\n" + "".join(saves))
        return written

    monkeypatch.setattr(VaultFolder, "_write_temporary", obsidian_saves_every_time)
    with pytest.raises(VaultError, match="Questions.md kept changing while the answer was added"):
        folder.append(PurePosixPath("Questions.md"), "## Next\n")

    assert len(saves) == 3
    assert files(root) == {"Questions.md": b"first\nsave 1\nsave 2\nsave 3\n"}


def test_append_to_a_file_thats_gone_raises_and_writes_nothing(folder, root):
    with pytest.raises(FileNotFoundError):
        folder.append(PurePosixPath("Questions.md"), "## Next\n")

    assert files(root) == {}


def test_an_append_that_fails_leaves_the_file_and_removes_only_its_own_temporary_file(folder, root, monkeypatch):
    (root / "Questions.md").write_text("first\n")

    def full_disk(source, target):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(vault_module.os, "replace", full_disk)
    with pytest.raises(OSError, match="No space left"):
        folder.append(PurePosixPath("Questions.md"), "## Next\n")

    assert files(root) == {"Questions.md": b"first\n"}


@pytest.mark.parametrize("path", ["../outside.md", "/etc/outside.md"])
def test_append_refuses_a_path_that_could_leave_the_vault(folder, path):
    with pytest.raises(VaultError, match="leads outside the vault"):
        folder.append(PurePosixPath(path), "## Next\n")


def test_on_a_file_system_without_folder_locks_the_lock_still_holds_off_another_thread(folder, monkeypatch):
    def no_folder_locks(descriptor, operation):
        raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))

    monkeypatch.setattr(vault_module.fcntl, "flock", no_folder_locks)
    with folder.lock():
        thread, acquired = take_lock_in_a_thread(folder)
        assert not acquired.wait(0.3)
    assert acquired.wait(10)
    thread.join(10)
