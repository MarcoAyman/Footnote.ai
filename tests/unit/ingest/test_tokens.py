"""P2-B token counts (P6): the pinned tokenizer, no special tokens, batch == single."""

from footnote.ingest.tokens import count_tokens, count_tokens_many


def test_counts_are_stable_and_batch_matches():
    texts = ["Die Kündigung ist spätestens am dritten Werktag zulässig.", "", "§ 573c Abs. 1 BGB"]
    single = [count_tokens(t) for t in texts]
    assert single == count_tokens_many(texts)
    assert single[1] == 0 and all(n > 0 for n in (single[0], single[2]))
