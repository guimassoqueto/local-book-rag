# Contract: the tabs and the commands

## The Summarization tab

| Vault | Under the final summary |
| --- | --- |
| not set | "Download the summary", as `specs/011` defines it |
| set | "Save to vault", and a status line under it |

With a vault:
- **Before a summary**, and after a failed synthesis (`specs/013` FR-025), the button is disabled.
- **After a summary**, it's enabled. A click saves the final summary the tab shows.
- **After a save**, the status line shows the service's message, and the button is disabled until
  the next summary:
  - `Saved to the vault: <path>`, the new summary note's path;
  - `Replaced chapter <n>'s summary in the vault: <path>`, the path of the note it replaced,
    whatever its type.
- **After a refusal**, the tab shows the refusal as an error, as other errors show
  (`reports_errors`). The button stays enabled, so the owner can save again once the cause is
  fixed.

A panel member's accordion keeps "Download this summary".

## The Chat tab

| Vault | Under the final answer, single model or ensemble |
| --- | --- |
| not set | "Download the answer", the file from `answer_file()` |
| set | "Save to vault", and a status line under it |

Either button:
- is disabled while a question runs;
- is disabled when nothing was retrieved, or when the ensemble's synthesizer failed;
- is enabled once a model's answer is shown, including an abstention.

The save files the answer with the filters it was asked with: the books and the chapter chosen when
"Ask" was clicked, kept beside the answer. It adds the answer at the end of the questions file that
filing picks (contracts/vault.md), and its status line names that file: `Saved to the vault:
<path>`.

A panel member's accordion keeps "Download this answer".

## The HTTP API

- `/ask` and `/summarize` keep their names and inputs.
- Their outputs end with the keeper's components:
  - **no vault**: the download's two hidden boxes and its button, as today;
  - **with a vault**: the button and the status line. The `gr.State` isn't an API output.
- The save's click is `api_visibility="private"`. No endpoint saves to the vault (FR-029), and none
  appears in `view_api()`.

## The commands

`book-rag ask … --vault` and `book-rag summarize … --vault`:

| Case | Behavior |
| --- | --- |
| vault not set | Before any notice or model call: `error: The vault isn't set: set OBSIDIAN_VAULT in .env and run make up.`, status 1 |
| answer or summary made | Standard output as today. Then on standard error the tab's status line: `Saved to the vault: <path>`, or `Replaced chapter <n>'s summary in the vault: <path>` |
| no final answer or summary (nothing retrieved, synthesizer failed) | As today. Then on standard error `Nothing was saved to the vault: no model wrote an answer.`, and status 1 |
| a refusal | `error: <the refusal>`, status 1, after the answer or summary was printed |
| `summarize --save --vault` | `--save` as today, under the library lock, then the vault save |

The `--help` lines:
- `ask`: `save the final answer to the Obsidian vault (OBSIDIAN_VAULT)`
- `summarize`: `save the final summary to the Obsidian vault (OBSIDIAN_VAULT)`
