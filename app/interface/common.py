"""What every tab of the interface shares."""

import inspect
import threading
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from functools import wraps
from typing import Any, Literal, Protocol

import gradio as gr

from app.errors import BookRagError
from app.utils.progress import Progress, ProgressView


def reports_errors(handler: Callable[..., Any]) -> Callable[..., Any]:
    """Show a handler's domain errors to the user. Gradio would otherwise report a bare "Error".

    The notification stays until dismissed: most of these tell the user what to do next.
    """

    def report(exc: BookRagError) -> gr.Error:
        return gr.Error(str(exc), duration=None, print_exception=False)

    if inspect.isgeneratorfunction(handler):

        @wraps(handler)
        def stream(*args: Any, **kwargs: Any) -> Any:
            try:
                yield from handler(*args, **kwargs)
            except BookRagError as exc:
                raise report(exc) from exc

        return stream

    @wraps(handler)
    def call(*args: Any, **kwargs: Any) -> Any:
        try:
            return handler(*args, **kwargs)
        except BookRagError as exc:
            raise report(exc) from exc

    return call


def follow[T, R](
    call: Callable[[], T],
    progress: Progress,
    render: Callable[[ProgressView | None], R],
    poll: float = 0.5,
    beat: float = 1.0,
) -> Generator[R, None, T]:
    """Run an operation in a thread of its own, yielding its progress as it goes (research.md, R2, R3).

    The operation holds the library lock and its log context from start to end in that one thread,
    which a Gradio generator, whose steps may each run in a different thread, couldn't. Nothing the
    operation does waits on the page: a page closed midway only stops this generator, and the
    operation runs to its end. The thread is a daemon, as Gradio's own worker threads are, so a
    server that shuts down stops it as it would have stopped the call, and recovery finishes or
    undoes it at the next start.

    Yields:
        `render(snapshot)` when the snapshot changed or `beat` seconds have passed, every `poll`
        seconds, once the progress has begun. If the operation raised, `render` of its last
        snapshot, None for one refused before it began, and then the same exception.

    Returns:
        What the operation returned.
    """
    outcome: dict[str, Any] = {}

    def run() -> None:
        try:
            outcome["result"] = call()
        except BaseException as exc:  # handed to the caller's thread, which raises it
            outcome["error"] = exc

    thread = threading.Thread(target=run, name="library operation", daemon=True)
    thread.start()
    last_view: ProgressView | None = None
    last_yield = 0.0
    while thread.is_alive():
        thread.join(poll)
        view = progress.snapshot()
        if view is None or (not thread.is_alive() and "error" in outcome):
            continue  # nothing begun yet, or a failure, which the last yield shows
        now = time.monotonic()
        if view != last_view or now - last_yield >= beat:
            last_view, last_yield = view, now
            yield render(view)
    if "error" in outcome:
        yield render(progress.snapshot())
        raise outcome["error"]
    return outcome["result"]


# The browser makes the file, from the name and text the service built. Gradio's download button
# serves a file from its cache, which the app sweeps of copies older than 50 minutes, so a summary
# read for an hour would download nothing. Made in the page, the file can't expire, and the click
# reaches no server (specs/011-summary-download, research.md R1 and R2).
DOWNLOAD_JS = """
(name, text) => {
    const url = URL.createObjectURL(new Blob([text], {type: "text/markdown;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
"""


class DownloadableFile(Protocol):
    name: str
    text: str


@dataclass(frozen=True)
class Download:
    """A button that downloads a file, and the file: its name and text sit in two hidden boxes, which
    the JavaScript function reads from the page, where a gr.State never goes."""

    name: gr.Textbox
    text: gr.Textbox
    button: gr.Button

    @property
    def components(self) -> list[Any]:
        return [self.name, self.text, self.button]

    def offer(self, file: DownloadableFile | None) -> tuple[Any, ...]:
        """The updates that offer a file, or withdraw the last one when there is none."""
        if file is None:
            return "", "", gr.Button(interactive=False)
        return file.name, file.text, gr.Button(interactive=True)


def build_download(label: str, size: Literal["sm", "md", "lg"] = "lg") -> Download:
    """A download button, disabled until a handler offers it a file."""
    button = gr.Button(label, interactive=False, size=size)
    download = Download(gr.Textbox(visible=False), gr.Textbox(visible=False), button)
    button.click(None, inputs=[download.name, download.text], js=DOWNLOAD_JS, api_visibility="private")
    return download


@dataclass(frozen=True)
class MemberView:
    """A panel member's place under the final answer or summary: an accordion titled with its model,
    closed until the reader opens it, holding its answer or summary and its download
    (specs/013-llm-ensemble, contracts/interface.md). A Markdown component's label doesn't show in
    Gradio 6, so the model is named in the accordion's title."""

    accordion: gr.Accordion
    box: gr.Markdown
    download: Download

    @property
    def components(self) -> list[Any]:
        return [self.accordion, self.box, *self.download.components]

    def show(self, title: str, text: str, file: DownloadableFile | None = None, close: bool = False) -> tuple[Any, ...]:
        """The updates that show it, titled, with its text and its file, if it has one. `close`
        closes it, for a new request; otherwise it stays as the reader left it."""
        accordion = gr.Accordion(label=title, visible=True, open=False) if close else gr.Accordion(label=title)
        return accordion, text, *self.download.offer(file)

    def write(self, text: str) -> tuple[Any, ...]:
        """The updates that change only its text, as its member writes."""
        return gr.skip(), text, gr.skip(), gr.skip(), gr.skip()

    def hide(self) -> tuple[Any, ...]:
        return gr.Accordion(visible=False), "", *self.download.offer(None)

    @staticmethod
    def skip() -> tuple[Any, ...]:
        return (gr.skip(),) * 5


def build_member_views(count: int, kind: str) -> list[MemberView]:
    """A place for each model a panel may have, hidden until a request to the ensemble shows its
    members'. `kind` is what they write: `answer` or `summary`."""
    views = []
    for _ in range(count):
        with gr.Accordion(open=False, visible=False) as accordion:
            box = gr.Markdown()
            download = build_download(f"Download this {kind}", size="sm")
        views.append(MemberView(accordion, box, download))
    return views
