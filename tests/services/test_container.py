from pathlib import Path

from tests.helpers import VALID, write_config
from umail.context import AppContext
from umail.services.container import build_services


def test_building_services_does_not_read_the_configuration(tmp_path: Path) -> None:
    services = build_services(tmp_path / "missing.yaml")

    assert services.connections.credentials is services.credentials


def test_app_context_builds_services_for_its_config(tmp_path: Path) -> None:
    path = tmp_path / "x.yaml"

    services = AppContext(path).services()

    assert services.credentials.config_path == path


def test_app_context_passes_the_mailbox_on(tmp_path: Path) -> None:
    path = write_config(tmp_path, VALID + VALID.replace("mailbox:", "work:", 1))

    services = AppContext(path, "work").services()

    assert services.credentials.config().mailbox == "work"
