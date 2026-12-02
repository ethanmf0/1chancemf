from types import SimpleNamespace

from strategies.example_dummy import DummyStrategy


def test_dummy_returns_no_signal():
    # entry_prob=0 never enters; same check as before the interface change
    ctx = SimpleNamespace(pos_side=0, ct_minute=600)
    assert DummyStrategy(entry_prob=0.0).on_bar(ctx) is None
