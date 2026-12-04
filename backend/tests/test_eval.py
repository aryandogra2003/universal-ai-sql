import decimal
from pathlib import Path

from eval.compare import results_match
from eval.run import main
from tests.conftest import requires_chinook


def test_results_match_is_order_and_type_insensitive():
    assert results_match(
        [["USA", decimal.Decimal("523.06")], ["Canada", 303.96]], [["Canada", 303.96], ["USA", 523.06]]
    )
    assert results_match([[12]], [[12.0]])
    assert not results_match([["USA", 1]], [["USA", 2]])
    assert not results_match([[1], [2]], [[1]])


def test_results_match_allows_extra_predicted_columns():
    gold = [["Iron Maiden", 21], ["Led Zeppelin", 14]]
    pred = [[90, "Iron Maiden", 21], [22, "Led Zeppelin", 14]]  # artist_id added
    assert results_match(gold, pred)
    assert not results_match(gold, [[90, "Iron Maiden", 99], [22, "Led Zeppelin", 14]])


@requires_chinook
async def test_oracle_scores_100_percent(capsys, monkeypatch, tmp_path):
    """The harness is only trustworthy if a perfect model gets a perfect score."""
    monkeypatch.setattr("eval.run.HERE", tmp_path)
    source = Path(__file__).parent.parent / "eval" / "questions_v1.json"
    (tmp_path / "q.json").write_bytes(source.read_bytes())
    assert await main(["--oracle", "--modes", "v1,pipeline", "--questions", str(tmp_path / "q.json")]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out
    assert out.count("100.0%") == 2
