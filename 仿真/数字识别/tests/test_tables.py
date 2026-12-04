"""确认标优基于显示值、比较方向和声明的组。"""
import unittest

from mnist_tables import column_groups, paired_groups, highlight


class TableHighlights(unittest.TestCase):
    def test_displayed_ties_and_nonfinite(self):
        rows = [["A", "9.0", "", "0.001"], ["B", "9.00", "NaN", "0.002"],
                ["C", "8.9", None, "inf"], ["参照", "10", "-inf", "0"]]
        groups = column_groups(range(3), {1: max, 2: min, 3: min})
        expected = [[r"\textbf{9.0}", "", r"\textbf{0.001}"],
                    [r"\textbf{9.00}", "NaN", "0.002"], ["8.9", None, "inf"]]
        actual = highlight(rows, groups)
        self.assertEqual([line[1:] for line in actual[:3]], expected)
        self.assertEqual(actual[-1], rows[-1])

    def test_budget_pairs_and_new_winner(self):
        rows = [["设置", "0.6", "0.5", "0.2", "0.2"], ["另一档", "3", "8", "", "nan"]]
        groups = paired_groups(rows, [(1, 2), (3, 4)])
        self.assertEqual(highlight(rows, groups), [
            ["设置", "0.6", r"\textbf{0.5}", r"\textbf{0.2}", r"\textbf{0.2}"],
            ["另一档", r"\textbf{3}", "8", "", "nan"]])
        rows[0][1] = "0.4"
        self.assertEqual(highlight(rows[::-1], groups)[1][1:3], [r"\textbf{0.4}", "0.5"])
