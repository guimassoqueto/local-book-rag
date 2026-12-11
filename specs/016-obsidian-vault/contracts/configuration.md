# Contract: configuration

## `.env` (the owner's), and `devtools/.env.sample`

```dotenv
# The Obsidian vault: a folder on this machine where the Chat and Summarization tabs, and
# `ask --vault` and `summarize --vault`, save answers and summaries. Empty: no vault, and the tabs
# offer downloads. The folder must exist and belong to APP_UID: the stack refuses to start
# otherwise. Setting or changing it takes `make up`, which recreates the app container and empties
# the library; the vault itself is never emptied.
OBSIDIAN_VAULT=

# The time zone of the dates in the vault's note names and properties, such as
# America/Sao_Paulo. Empty is UTC. Logs and the catalog stay in UTC.
TZ=
```

## `docker-compose.yml`

The app's `environment` gains one line:

```yaml
      TZ: ${TZ:-}
```

The vault is not mentioned there.

## `docker-compose.vault.yml` (new)

```yaml
# The Obsidian vault, mounted only when OBSIDIAN_VAULT is set: `make up` adds this file then
# (specs/016-obsidian-vault, research.md R1). The one host folder the constitution allows
# (Principle II). A missing folder is refused, not created.
services:
  app:
    volumes:
      - type: bind
        source: "${OBSIDIAN_VAULT:?OBSIDIAN_VAULT is empty: set it in .env, or run make up without the vault}"
        target: /app/vault
        bind:
          create_host_path: false
    environment:
      VAULT_DIR: /app/vault
```

## `Makefile`

`up` adds the file when the setting, as Compose resolves it, holds more than blanks:

```make
up:
	@files="-f docker-compose.yml"; \
	if docker compose config --environment 2>/dev/null | grep -qE '^OBSIDIAN_VAULT=.*[^[:space:]]'; then \
		files="$$files -f docker-compose.vault.yml"; \
	fi; \
	docker compose $$files up -d --build --wait
```

Nothing of `config --environment`'s output is printed: it holds the keys too.

## Startup (every command, `serve` included)

| `VAULT_DIR` | `TZ` | Result |
| --- | --- | --- |
| unset, empty or blank | any valid | no vault: `container.vault.enabled` is false |
| a directory the app can write to and enter | any valid | the vault |
| missing, or not a directory | — | `ConfigurationError`: `The vault, VAULT_DIR=<path>, isn't a folder. Set OBSIDIAN_VAULT in .env to an existing folder, and run make up.` |
| a directory without write or execute permission for the app, or read-only | — | `ConfigurationError`: `The vault, VAULT_DIR=<path>, can't be written to by the app's user (uid <n>). Give that user the folder on the host (chown), or set APP_UID and APP_GID in .env to its owner's, and run make up.` |
| — | names no zone | `ConfigurationError`: `TZ=<value> names no time zone. Use a name such as America/Sao_Paulo, or leave it empty for UTC.` |

On the host, a missing `OBSIDIAN_VAULT` folder stops `make up` before the app starts, with Compose's
own message: `bind source path does not exist: <path>`.

## `doctor`

A row after `ensemble`'s:

| State | Row |
| --- | --- |
| vault set | `vault  ok  writable at /app/vault (OBSIDIAN_VAULT on the host); times in <zone>` |
| no vault | `vault  ok  not set: the Chat and Summarization tabs offer downloads` |

A vault that can't be written to stops `doctor` at startup with the refusal above, as it stops every
command.
