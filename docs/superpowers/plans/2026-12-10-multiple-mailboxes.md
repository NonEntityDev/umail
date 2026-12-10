# Multiple Mailboxes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One configuration file holds several named mailboxes; each command works on one, picked with `--mailbox/-m`, defaulting to the first declared.

**Architecture:** `load_config` parses the nested file and returns the chosen mailbox's `Config` (still `imap` + `smtp`), so nothing below `Credentials` changes. The chosen name travels `cli` → `AppContext` → `build_services` → `Credentials`.

**Tech Stack:** Python 3.14+, Typer, PyYAML, pytest, Poetry (`poetry run poe check`).

**Spec:** `docs/superpowers/specs/2026-12-10-multiple-mailboxes-design.md`

## Global Constraints

- Work on branch `rel0.2.0`. Commit locally; do not push.
- With no `--mailbox`, the first mailbox declared in the file is used.
- Every command that uses a mailbox starts with `Using mailbox NAME.`; with `--output uid` that line goes to stderr.
- The old flat layout is refused, with no compatibility mode.
- No `default:` key, no environment variable, no cross-mailbox commands.
- The `config init` template's mailbox is named `mailbox`.
- Tests assert on information, never layout (colours, alignment, borders, blank lines); use `content()` from `tests/helpers.py`.
- `poetry run poe check` passes at the end of every task (lines ≥ 95%, branches ≥ 92%).
- Commit trailers: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01FabrDK6qywakUe2FNR1PiB`.

## Review Focus

1. The same mailbox name written twice: PyYAML keeps the last one silently. Expected: an error (Task 1).
2. A name YAML does not read as text (`2024:`, `on:`): expected an error that says to quote it (Task 1).
3. `--mailbox ""` or the wrong case (`-m Work` for `work`): expected the unknown-mailbox error, never the default (Task 1).
4. Mailboxes sharing settings with YAML anchors and `<<:` merges: expected to keep working with the duplicate check in place (Task 1).
5. A half-written second mailbox: expected an error naming it, even when another one is chosen (Task 1).

---

### Task 0: Commit what is already on the branch

- [ ] **Step 1:** `git add README.markdown docs/superpowers` and commit as `Document installing from a release; design and plan for multiple mailboxes`.

---

### Task 1: The nested configuration file

**Files:**
- Modify: `src/umail/config/settings.py` (`CONFIG_TEMPLATE`, `Config`, `_require_*`, `_parse_server`, `load_config`)
- Modify: `tests/helpers.py` (`VALID`), `tests/config/test_settings.py`, `tests/config/init_config/test_command.py`, `tests/email/new/test_command.py` (placeholder-sender test)

**Interfaces:**
- Produces: `Config(mailbox: str, imap: ServerConfig, smtp: ServerConfig)` and `load_config(path: Path | None = None, mailbox: str | None = None) -> Config`. Raises `ConfigError`.

**Decisions:**
- Every mailbox in the file is validated, not only the chosen one.
- A mailbox may hold only `imap` and `smtp`.
- The old layout is recognised by a top-level `imap` or `smtp` mapping that has a `host`.
- Exact messages:

| Case | Message |
| --- | --- |
| unknown name | `Unknown mailbox 'x'. The configuration has: protonmail, work` (file order) |
| old layout | `{path} uses the old layout; put its 'imap' and 'smtp' blocks under a mailbox name, e.g. 'mailbox:'` |
| no mailbox (`{}`) | `{path} declares no mailbox` |
| name not text | `Mailbox name {name!r} must be text; put it in quotes` |
| key twice | `Duplicate key 'work' in {path}` |
| mailbox not a mapping | `Mailbox 'work' must be a mapping with 'imap' and 'smtp'` |
| other section | `Unknown section 'work.imapp'; a mailbox has 'imap' and 'smtp'` |
| missing section | `Section 'work.smtp' is required and must be a mapping` |
| bad field | as today, prefixed: `'work.imap.port' must be ...` |

- [ ] **Step 1: Move the shared test config to the new layout**

`VALID` in `tests/helpers.py` becomes today's text indented two spaces under a first line `mailbox:`. Fix the tests that edit it as text:
- `test_load_valid_config` expects `Config(mailbox="mailbox", imap=..., smtp=...)`.
- `test_invalid_fields`: deletions use four-space indented lines; field messages become `'mailbox\.imap\.host'` and so on; the section case replaces `"  smtp:\n"` by `"  smtp: nope\n"` plus nothing else, and so drops the now unknown `ignored:` block (delete the smtp field lines too: build the text as `VALID[: VALID.index("  smtp:")] + "  smtp: nope\n"`, expecting `Section 'mailbox\.smtp'`).
- `test_missing_section`: `VALID[: VALID.index("  smtp:")]`, expecting `Section 'mailbox\.smtp'`.
- In `tests/email/new/test_command.py`, the replaced block uses four-space indentation.

- [ ] **Step 2: Write the failing tests** in `tests/config/test_settings.py`

```python
def mailbox(name: str, host: str) -> str:
    """The VALID mailbox under ``name``, with its own IMAP host."""
    return VALID.replace("mailbox:", f"{name}:", 1).replace("imap.example.com", host)


TWO = mailbox("protonmail", "imap.proton.test") + mailbox("work", "imap.work.test")


def test_the_first_mailbox_is_the_default(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path, TWO))

    assert (config.mailbox, config.imap.host) == ("protonmail", "imap.proton.test")


def test_a_mailbox_is_chosen_by_name(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path, TWO), "work")

    assert (config.mailbox, config.imap.host) == ("work", "imap.work.test")


@pytest.mark.parametrize("name", ["home", "Work", ""])
def test_an_unknown_mailbox_lists_the_ones_there_are(tmp_path: Path, name: str) -> None:
    with pytest.raises(ConfigError, match="has: protonmail, work$"):
        load_config(write_config(tmp_path, TWO), name)


def test_the_old_layout_says_how_to_migrate(tmp_path: Path) -> None:
    old = textwrap.dedent(VALID.removeprefix("mailbox:\n"))

    with pytest.raises(ConfigError, match="old layout.*'mailbox:'"):
        load_config(write_config(tmp_path, old))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{}\n", "declares no mailbox"),
        (VALID + VALID, "Duplicate key 'mailbox'"),
        (VALID.replace("mailbox:", "2024:", 1), "2024 must be text; put it in quotes"),
        (VALID.replace("mailbox:", "on:", 1), "True must be text; put it in quotes"),
        ("work: nope\n", "Mailbox 'work' must be a mapping"),
        (VALID + "  imapp: {}\n", r"Unknown section 'mailbox\.imapp'"),
        (VALID + "work:\n  imap: {}\n", r"'work\.imap\.host'"),
    ],
)
def test_files_that_are_refused(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_config(write_config(tmp_path, text), "mailbox")


def test_mailboxes_can_share_settings_with_a_yaml_merge(tmp_path: Path) -> None:
    text = VALID.replace("mailbox:", "mailbox: &base", 1) + "work:\n  <<: *base\n"

    assert load_config(write_config(tmp_path, text), "work").imap.username == "andre"


def test_a_mailbox_named_imap_is_not_the_old_layout(tmp_path: Path) -> None:
    text = VALID.replace("mailbox:", "imap:", 1)

    assert load_config(write_config(tmp_path, text)).mailbox == "imap"
```

And in `tests/config/init_config/test_command.py`:

```python
def test_the_template_loads_as_one_mailbox_and_explains_the_default(
    tmp_path: Path,
) -> None:
    target = tmp_path / "c.yaml"

    runner.invoke(app, ["config", "init", str(target)])

    assert load_config(target).mailbox == "mailbox"
    text = target.read_text(encoding="utf-8")
    assert "first mailbox" in text and "--mailbox" in text
```

- [ ] **Step 3: Run** `poetry run pytest tests/config -p no:randomly -q`. Expected: FAIL (`Config` has no `mailbox`; `load_config` takes one argument).

- [ ] **Step 4: Implement** in `settings.py`. Duplicate keys: load with a `yaml.SafeLoader` subclass whose `construct_mapping` checks the node's own keys (skipping the `tag:yaml.org,2002:merge` tag) before calling the base method. The template gains the comment `# Rename "mailbox" to anything you like. The first mailbox in this file is the one used when you don't pass --mailbox.` (wrapped), and its two blocks move under `mailbox:`. The debug "Loaded configuration" line also names the mailbox.

- [ ] **Step 5: Run** `poetry run poe check`. Expected: PASS. Golden files need no change.

- [ ] **Step 6: Commit** `Hold several named mailboxes in the configuration file`.

---

### Task 2: The `--mailbox` option

**Files:**
- Modify: `src/umail/cli.py`, `src/umail/context.py`, `src/umail/services/container.py`, `src/umail/services/credentials.py`
- Test: `tests/services/test_credentials.py`, `tests/services/test_container.py`, `tests/golden/harness.py`, `tests/golden/test_cli_output.py`
- Modify: the four `build(_path)` fakes in `tests/{email,folder,attachment}/test_commands_with_a_fake_service.py`, which become `build(_path: Path, _mailbox: str | None = None)`

**Interfaces:**
- Consumes: `load_config(path, mailbox)`.
- Produces: `Credentials(config_path: Path, mailbox: str | None = None)`, `build_services(config_path: Path, mailbox: str | None = None)`, `AppContext(config_path: Path, mailbox: str | None = None)`; global option `--mailbox`, `-m` (help: `Mailbox of the configuration file to use.`, shown default: `the first one`).

- [ ] **Step 1: Write the failing tests**

`tests/services/test_credentials.py`:

```python
def test_passwords_are_those_of_the_chosen_mailbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = count_runs(monkeypatch)
    work = VALID.replace("mailbox:", "work:", 1).replace(
        "username: andre\n", "username: boss\n"
    )
    path = write_config(tmp_path, VALID + work)

    assert Credentials(path, "work").imap_password() == "pw-boss"
    assert Credentials(path).imap_password() == "pw-andre"
    assert runs == ["boss", "andre"]
```

`tests/services/test_container.py`:

```python
def test_app_context_passes_the_mailbox_on(tmp_path: Path) -> None:
    path = write_config(tmp_path, VALID + VALID.replace("mailbox:", "work:", 1))

    services = AppContext(path, "work").services()

    assert services.credentials.config().mailbox == "work"
```

Golden: give `run_scenario` a `config="two-mailboxes"` value (`VALID` plus a `work:` copy with `imap.work.test` as IMAP host), make the fake `connect` log the host only when it is not `imap.example.com` (so the other golden files stay as they are), and add the scenarios:
- `mailbox_default`: `("email", "list")` with two mailboxes: no `imap.work.test` in the log.
- `mailbox_by_name`: `("--mailbox", "work", "email", "list")`: the log has `connect imap.work.test`.
- `mailbox_short_option_unknown`: `("-m", "home", "folder", "list")`: exit 1, `Unknown mailbox 'home'. The configuration has: mailbox, work`.

- [ ] **Step 2: Run** `poetry run pytest tests/services tests/golden -q`. Expected: FAIL (unexpected argument; no such option `--mailbox`; missing golden files).

- [ ] **Step 3: Implement** the signatures above.

- [ ] **Step 4: Run** `UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden -q`, read the three new files against the list above, and check `git diff --stat tests/golden/expected` shows no changed old file. Then `poetry run poe check`. Expected: PASS.

- [ ] **Step 5: Commit** `Choose the mailbox with --mailbox`.

---

### Task 3: Say which mailbox is used

**Files:**
- Create: `src/umail/views/mailbox.py`, `tests/views/test_mailbox.py`
- Modify: the 14 commands under `src/umail/{email,folder,attachment}/*/command.py`
- Test: the three `test_commands_with_a_fake_service.py` files (their fake `Services` gains `credentials`), `tests/golden/expected/*.txt`, and any command test that asserts the whole output

**Interfaces:**
- Consumes: `Services.credentials.config().mailbox`.
- Produces: `show_mailbox(name: str, *, to_stderr: bool = False) -> None`, printing `Using mailbox {name}.` with the name literal (no markup) in `purple`.

**Decisions:**
- Each command calls it once, after validating its arguments and before its first output, editor, prompt or service call that connects.
- `email list` and `email search` pass `to_stderr=output is Output.UID`.
- `version` and `config init` do not call it.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_mailbox_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_mailbox("[bold]work[/]")

    assert content(capsys.readouterr().out) == ["Using mailbox [bold]work[/]."]


def test_it_can_be_kept_out_of_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_mailbox("work", to_stderr=True)

    captured = capsys.readouterr()
    assert (captured.out, content(captured.err)) == ("", ["Using mailbox work."])
```

In the fake-service tests, the fake credentials answer `mailbox="work"`, and:
- one parametrised test over all 14 commands asserts `content(stdout)[0] == "Using mailbox work."`;
- the two `--output uid` tests expect `stdout` as before (`"7\n"`, `"7\n8\n"`) and `content(stderr) == ["Using mailbox work."]`;
- the refused-date-range test still expects an empty `stdout`.

- [ ] **Step 2: Run** `poetry run pytest tests -q`. Expected: FAIL (no module `umail.views.mailbox`).

- [ ] **Step 3: Implement** the view and the calls.

- [ ] **Step 4: Run** `UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden -q` and read the diff: each changed file only gains `Using mailbox mailbox.` (on stderr for the `*_output_uid` files); `version` and `config` files are unchanged. Then `poetry run poe check`. Expected: PASS.

- [ ] **Step 5: Commit** `Say which mailbox each command uses`.

---

### Task 4: Documentation and version 0.2.0

**Files:**
- Modify: `README.markdown`, `pyproject.toml`

- [ ] **Step 1:** README: section 1 shows the nested layout and says the first mailbox is the default; add a subsection "More than one mailbox" with a two-mailbox example, `umail -m work email list`, and that the option goes before the command; show the `Using mailbox NAME.` line in the sample outputs; warn that UIDs belong to a mailbox, so both sides of a pipe need the same `-m`; add "Upgrading from 0.1" (indent the old `imap:`/`smtp:` blocks under a name such as `mailbox:`); mention `-m` beside `-c/--config` under "Commands at a glance"; release examples use `0.2.0`.

- [ ] **Step 2:** `poetry version 0.2.0 && poetry install` (the reinstall refreshes the metadata that `umail version` reads).

- [ ] **Step 3: Run** `poetry run umail version` → `umail 0.2.0`; `python scripts/next_version.py` → `0.2.0`; `poetry run poe check` → PASS.

- [ ] **Step 4:** Extract the README's two-mailbox example to a scratch file, `chmod 600` it, and load it with `load_config(path, "work")`. Expected: no error.

- [ ] **Step 5: Commit** `Document multiple mailboxes; version 0.2.0`.
