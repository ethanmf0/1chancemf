from strategies.example_dummy import DummyStrategy


def test_dummy_returns_no_signal():
    assert DummyStrategy().on_bar({"close": 100.0}) is None
