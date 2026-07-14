from cafecaster.operations import _training_allowed


def test_training_is_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("CAFECASTER_ALLOW_TRAINING", raising=False)

    assert _training_allowed(False) is False


def test_training_requires_explicit_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("CAFECASTER_ALLOW_TRAINING", "true")

    assert _training_allowed(False) is True


def test_force_retrain_is_an_explicit_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("CAFECASTER_ALLOW_TRAINING", "false")

    assert _training_allowed(True) is True
