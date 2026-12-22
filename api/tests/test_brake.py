from concurrent.futures import ThreadPoolExecutor

import pytest

from moneypath_api.brake import DAY_MS, Brake, BrakeError, Rules

A = "acct"


class Clock:
    def __init__(self):
        self.now = 10 * DAY_MS

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def brake(tmp_path, clock):
    b = Brake(tmp_path / "b.db", clock=clock)
    b.reset(A, [("Known", 1000)])
    return b


def rules_of(payout):
    return [r["rule"] for r in payout["reasons"]]


def pay(brake, key, amount=1000, to="Known", by="owner"):
    return brake.request(A, key, to, amount, by)


@pytest.mark.parametrize("amount,to,expected", [
    (2_499_999, "Known", []), (2_500_000, "Known", ["large_amount"]),
    (499_999, "New", []), (500_000, "New", ["new_recipient"]),
    (2_500_000, "New", ["large_amount", "new_recipient"]),
])
def test_amount_and_recipient_edges(brake, amount, to, expected):
    result = pay(brake, "k", amount, to)
    assert rules_of(result) == expected
    assert result["decision"] == ("pause" if expected else "allow")
    assert all(r["text"] for r in result["reasons"])


def test_small_test_payment_does_not_build_trust(brake):
    assert pay(brake, "a", 100, "Thief")["decision"] == "allow"
    assert rules_of(pay(brake, "b", 600_000, "Thief")) == ["new_recipient"]


def test_speed(brake, clock):
    assert [pay(brake, f"k{i}")["decision"] for i in range(6)] == ["allow"] * 5 + ["pause"]
    clock.now += 60_000
    assert pay(brake, "later")["decision"] == "allow"


def test_total_counts_only_money_that_left(brake, clock):
    for i in range(5):
        clock.now += 61_000
        assert pay(brake, f"k{i}", 2_000_000)["decision"] == "allow"
    clock.now += 61_000
    over = pay(brake, "over", 1)
    assert rules_of(over) == ["unusual_total"]
    brake.review(over["id"], "other person", False)
    clock.now += DAY_MS
    assert pay(brake, "tomorrow", 2_000_000)["decision"] == "allow"


@pytest.mark.parametrize("amount", [0, -1, 1.5, True, "100", 10**13])
def test_bad_amounts(brake, amount):
    with pytest.raises(BrakeError):
        pay(brake, "k", amount)


def test_repeat_returns_the_first_answer(brake):
    first, again = pay(brake, "same"), pay(brake, "same")
    assert again["replayed"] and {**again, "replayed": False} == first
    assert len(brake.list(A)) == 2
    with pytest.raises(BrakeError) as error:
        pay(brake, "same", 2000)
    assert error.value.status == 409


def test_repeat_shows_a_later_review(brake):
    paused = pay(brake, "big", 3_000_000)
    brake.review(paused["id"], "reviewer", True)
    assert pay(brake, "big", 3_000_000)["status"] == "approved"


def test_concurrent_duplicates_make_one_payout(brake):
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: pay(brake, "same"), range(40)))
    assert len({r["id"] for r in results}) == 1
    assert sum(not r["replayed"] for r in results) == 1
    assert len(brake.list(A)) == 2


def test_concurrent_requests_cannot_beat_the_total(tmp_path, clock):
    brake = Brake(tmp_path / "c.db", Rules(speed_count=1000), clock)
    brake.reset(A, [("Known", 1000)])
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda i: pay(brake, f"k{i}", 2_000_000), range(30)))
    assert sum(r["decision"] == "allow" for r in results) == 5
    assert sum(r["amount_paise"] for r in results if r["decision"] == "allow") == 10_000_000


def test_concurrent_requests_cannot_beat_the_speed_rule(brake):
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda i: pay(brake, f"k{i}"), range(30)))
    assert sum(r["decision"] == "allow" for r in results) == 5


def test_review(brake):
    paused = pay(brake, "k", 3_000_000, by="Owner")
    with pytest.raises(BrakeError) as error:
        brake.review(paused["id"], "owner", True)
    assert error.value.status == 403
    with ThreadPoolExecutor(8) as pool:
        def attempt(i):
            try:
                return brake.review(paused["id"], "reviewer", i % 2 == 0)["status"]
            except BrakeError as e:
                return e.status
        outcomes = list(pool.map(attempt, range(8)))
    assert outcomes.count(409) == 7, "only one review may count"
    with pytest.raises(BrakeError):
        brake.review(999, "reviewer", True)


def test_accounts_are_separate(brake):
    for i in range(6):
        pay(brake, f"k{i}")
    assert brake.request("other", "k0", "Known", 1000, "x")["decision"] == "allow"
