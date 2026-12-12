import pennytrack


def test_package_exposes_version() -> None:
    assert isinstance(pennytrack.__version__, str)
    assert pennytrack.__version__
