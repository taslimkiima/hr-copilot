import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from eval_retrieval import ranked_pasal, score  # noqa: E402
from hrcopilot.retrieve import Hit  # noqa: E402


def _hit(doc, pasal, section="batang_tubuh"):
    return Hit(f"{doc}:{pasal}", doc, section, pasal, "", "", 1, 1, None, 0.0)


def test_ranked_pasal_merges_parts_and_separates_penjelasan():
    hits = [_hit("uu", "1"), _hit("uu", "1"), _hit("uu", "2", "penjelasan"), _hit("uu", "3")]
    assert ranked_pasal(hits) == ["uu#1", "uu#penjelasan-2", "uu#3"]


def test_score():
    ranking = ["a#1", "a#2", "a#3", "a#4", "a#5", "a#6"]
    s = score(ranking, ["a#3", "a#9"])
    assert s["hit@1"] == 0 and s["hit@5"] == 1
    assert s["recall@5"] == 0.5
    assert abs(s["mrr@10"] - 1 / 3) < 1e-9 and s["first_rank"] == 3
    assert score(ranking, ["a#1"])["hit@1"] == 1
    assert score(ranking, ["z#1"])["mrr@10"] == 0


def test_answer_summary():
    from eval_answers import summarize

    def row(cat, correctness, abstains=False, outdated=False):
        return {"category": cat, "grade": {"correctness": correctness, "abstains": abstains,
                                           "uses_outdated_rule": outdated, "cites_correct_pasal": True}}
    s = summarize([row("fakta", "benar"), row("konflik", "sebagian", outdated=True),
                   row("tidak-terjawab", "benar", abstains=True), row("tidak-terjawab", "salah")])
    assert s["accuracy"] == 0.75 and s["fully_correct"] == 0.5
    assert s["outdated_rule_rate"] == 0.5 and s["abstains_when_unanswerable"] == 0.5
