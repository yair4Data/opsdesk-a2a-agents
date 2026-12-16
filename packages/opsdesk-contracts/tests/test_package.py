import opsdesk_contracts


def test_package_is_installed_with_its_version() -> None:
    assert opsdesk_contracts.__version__ == "0.1.0"
