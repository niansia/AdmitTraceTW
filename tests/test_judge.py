"""超篩回報判讀的檢查邏輯：分數換算、門檻範圍、說法合併、官方矛盾。"""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "reports"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "official"))
import judge as J  # noqa: E402
import over_order as OO  # noqa: E402

F = frozenset


class TestValue(unittest.TestCase):
    def test_singles_and_sums(self):
        own = J.parse_own("國15 英14 社12")
        self.assertEqual(J.value(own, F({"國", "英", "社"})), 41)
        self.assertEqual(J.value(own, F({"英"})), 14)
        self.assertIsNone(J.value(own, F({"數A"})))

    def test_sum_minus_known(self):
        own = J.parse_own("國+英+社=41 英14")
        self.assertEqual(J.value(own, F({"國", "社"})), 27)

    def test_sum_plus_known(self):
        own = J.parse_own("英+數A=27 國13")
        self.assertEqual(J.value(own, F({"國", "英", "數A"})), 40)

    def test_bad_token(self):
        with self.assertRaises(ValueError):
            J.parse_own("國英社41")


class TestVectors(unittest.TestCase):
    def test_pad_stops_at_first_unknown(self):
        self.assertEqual(J.pad({1: 51, 3: 13}, 4, J.INF), (51, J.INF, J.INF, J.INF))
        self.assertEqual(J.pad({}, 2, -J.INF), (-J.INF, -J.INF))

    def test_lexicographic_bracket(self):
        # 電機：(44, 數A15, 自14, 英15) 通過、(44, 數A14) 沒過 → 不矛盾
        p = J.pad({1: 44, 2: 15, 3: 14, 4: 15}, 4, J.INF)
        f = J.pad({1: 44, 2: 14}, 4, -J.INF)
        self.assertLess(f, p)

    def test_consensus_merges_compatible(self):
        best, n, others = J.consensus(Counter({"1=43": 5, "2=15": 4, "1=43;2=15": 3}))
        self.assertEqual(best, {1: 43, 2: 15})
        self.assertEqual(n, 12)
        self.assertEqual(others, [])

    def test_consensus_reports_conflict(self):
        best, n, others = J.consensus(Counter({"1=52": 3, "1=50": 1}))
        self.assertEqual(best, {1: 52})
        self.assertEqual(others, ["1=50"])


class TestOverOrder(unittest.TestCase):
    def test_parse_item(self):
        self.assertEqual(OO.parse_item("學測國文、英文、社會之級分總和"), "國+英+社")
        self.assertEqual(OO.parse_item("學測數學A級分"), "數A")
        self.assertIsNone(OO.parse_item("術科成績"))

    def test_split_items(self):
        self.assertEqual(OO.split_items("一、學測國文、英文之級分總和 二、學測國文級分"),
                         ["學測國文、英文之級分總和", "學測國文級分"])


class TestCheck(unittest.TestCase):
    OFF = {"001572": [{"code": "001572", "name": "電機工程學系", "school": "國立臺灣大學",
                       "steps": "英+數A+自=44", "over": "1"}]}
    OO = {"001572": ["英+數A+自", "數A", "自", "英"]}

    def judged(self, **kw):
        base = {"id": "x", "school": "國立臺灣大學", "dept": "電機工程學系", "codes": ["001572"],
                "own": "", "outcome": "?", "route": "?", "over": "", "claim": "", "flags": "", "note": ""}
        return [{**base, **kw}]

    def test_route_contradiction(self):
        w = J.check(115, self.judged(own="英14 數A15 自14", route="above", outcome="過"), self.OFF, self.OO)
        self.assertTrue(any("below" in x for x in w))

    def test_over_mismatch(self):
        w = J.check(115, self.judged(own="英15 數A15 自14", route="at", outcome="過", over="1=44;2=14"),
                    self.OFF, self.OO)
        self.assertTrue(any("超篩2" in x for x in w))

    def test_consistent(self):
        w = J.check(115, self.judged(own="英15 數A15 自14", route="at", outcome="過", over="1=44;2=15;3=14;4=15"),
                    self.OFF, self.OO)
        self.assertEqual(w, [])


if __name__ == "__main__":
    unittest.main()
