"""The answer request reserves room for thinking tokens when thinking is on."""

from footnote.memory import window
from footnote.types import Provider


def test_thinking_reserve_is_added_to_max_tokens(settings):
    off = window.budget(Provider.NVIDIA, thinking=False, settings=settings)
    on = window.budget(Provider.NVIDIA, thinking=True, settings=settings)
    assert window.request_max_tokens(off) == settings.providers.nvidia.max_tokens
    assert (
        window.request_max_tokens(on)
        == settings.providers.nvidia.max_tokens + settings.providers.nvidia.thinking_reserve
    )
    assert on.thinking_reserve > 0
