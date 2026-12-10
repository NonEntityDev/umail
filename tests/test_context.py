from pathlib import Path

from umail.context import AppContext


def test_services_are_built_for_the_configured_path(tmp_path: Path) -> None:
    path = tmp_path / "x.yaml"

    assert AppContext(path).services().credentials.config_path == path
