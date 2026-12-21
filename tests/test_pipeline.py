from hrcopilot.pipeline import guarantee_uu
from hrcopilot.retrieve import Hit


def _h(doc, pasal):
    return Hit(f"{doc}:{pasal}", doc, "batang_tubuh", pasal, "", "", 1, 1, None, 0.0)


def ids(hits):
    return [f"{h.doc_id}#{h.pasal}" for h in hits]


def test_guarantee_uu_swaps_in_best_uu_below_cutoff():
    ranked = [_h("pp-35-2021", "8"), _h("pp-35-2021", "9"), _h("pp-35-2021", "15"),
              _h("uu-27-2026", "82"), _h("uu-27-2026", "92")]
    assert ids(guarantee_uu(ranked, k=3, min_uu=1)) == ["pp-35-2021#8", "pp-35-2021#9", "uu-27-2026#82"]


def test_guarantee_uu_leaves_result_alone_when_enough_uu():
    ranked = [_h("uu-27-2026", "82"), _h("pp-35-2021", "8"), _h("uu-27-2026", "92")]
    assert ids(guarantee_uu(ranked, k=2, min_uu=1)) == ["uu-27-2026#82", "pp-35-2021#8"]


def test_guarantee_uu_without_minimum_is_plain_cut():
    ranked = [_h("pp-35-2021", str(i)) for i in range(5)] + [_h("uu-27-2026", "1")]
    assert len(guarantee_uu(ranked, k=3, min_uu=0)) == 3
