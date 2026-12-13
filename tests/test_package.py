import pennytrack


def test_package_exposes_version() -> None:
    assert isinstance(pennytrack.__version__, str)
    assert pennytrack.__version__


def test_version_is_a_three_part_release_number() -> None:
    parts = pennytrack.__version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)
