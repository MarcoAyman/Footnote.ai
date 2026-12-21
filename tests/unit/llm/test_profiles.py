"""Profiles and the model-family rule (7.4)."""

from footnote.llm.profiles import family_of, get_profile, pick_judge
from footnote.settings import get_settings
from footnote.types import Provider


def test_profiles_from_settings(make_settings):
    s = make_settings()
    o, n = get_profile(Provider.OLLAMA, s), get_profile(Provider.NVIDIA, s)
    assert o.chat_models == ("qwen3.5:9b-16k",) and o.context_tokens == 16384 and not o.context_assumed
    assert n.chat_models == tuple(s.providers.nvidia.chat_models) and n.context_assumed
    assert o.masked_headers() == {} and n.masked_headers() == {"Authorization": "Bearer ****"}
    assert get_profile(Provider.OLLAMA).chat_models == o.chat_models  # settings=None path


def test_family_longest_prefix(make_settings):
    s = make_settings(overrides={"families": {"qwen/": "qwen", "qwen/special": "other"}})
    assert family_of("qwen/special-1", s) == "other" and family_of("qwen/x", s) == "qwen"
    assert family_of("mystery:1", s) is None
    s = get_settings()
    assert family_of("qwen3.5:9b-16k", s) == "qwen" and family_of("gemma4:12b-it-qat-32k", s) == "gemma"
    assert family_of("nvidia/nemotron-3.5-super-vl-120b-a12b", s) == "nvidia"


def test_judge_differs_from_answerer_and_drafter(make_settings):
    s = make_settings()
    everything = lambda m: True
    # qwen answerer + gemma drafter -> the nvidia candidate
    assert pick_judge("qwen3.5:9b-16k", "gemma4:12b-it-qat-32k", everything, s).startswith("nvidia/")
    # nvidia answerer + gemma drafter -> the qwen candidate
    assert (
        pick_judge("nvidia/nemotron-3.5-super-vl-120b-a12b", "gemma4:12b-it-qat-32k", everything, s)
        == "qwen/qwen4-35b-a3b"
    )
    # qwen + nvidia roles, gemma available only -> gemma
    only_gemma = lambda m: m.startswith("gemma")
    assert pick_judge("qwen3.5:9b-16k", "nvidia/x", only_gemma, s) == "gemma4:12b-it-qat-32k"


def test_judge_none_when_no_family_free(make_settings):
    s = make_settings()
    assert pick_judge("qwen3.5:9b-16k", "gemma4:12b-it-qat-32k", lambda m: m.startswith("gemma"), s) is None
    assert pick_judge("qwen3.5:9b-16k", "nvidia/x", lambda m: False, s) is None
    assert pick_judge("qwen3.5:9b-16k", "unknown-family", lambda m: True, s) is None
