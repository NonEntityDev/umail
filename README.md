# umail

A simple CLI utility to read, reply and forward emails from IMAP accounts.

```sh
poetry install
poetry run python -m umail config init      # create ~/.umail.yaml, then edit it
poetry run python -m umail folder list      # list the IMAP folders
poetry run poe check                        # lint, mypy, basedpyright, bandit, tests
```

Use `-c/--config PATH` before the command to use another configuration file, and
`UMAIL_LOGGING_LEVEL=DEBUG` to see diagnostic logs.
