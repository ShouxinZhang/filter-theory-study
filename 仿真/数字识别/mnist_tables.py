"""论文结果表的比较范围由调用者声明，以展示精度自动标出全部并列最优值。"""
from decimal import Decimal, InvalidOperation


def column_groups(row_ids, directions):
    return [(direction, [(r, c) for r in row_ids]) for c, direction in directions.items()]


def paired_groups(rows, columns):
    return [(min, [(r, a), (r, b)]) for r in range(len(rows)) for a, b in columns]


def highlight(rows, groups):
    marked = set()
    for direction, cells in groups:
        numbers = {}
        for r, c in cells:
            try:
                value = Decimal(str(rows[r][c]))
            except InvalidOperation:
                continue
            if value.is_finite():
                numbers[r, c] = value
        if numbers:
            best = direction(numbers.values())
            marked.update(cell for cell, value in numbers.items() if value == best)
    return [[r"\textbf{" + str(value) + "}" if (r, c) in marked else value
             for c, value in enumerate(row)] for r, row in enumerate(rows)]


def table(title, label, headers, rows, groups):
    def line(values):
        return " & ".join(map(str, values)) + r" \\"
    return "\n".join([
        r"\begin{table}[!htb]", r"\centering", r"\caption{" + title + "}", r"\label{cw:tab:ml-" + label + "}",
        r"\wuhao\setlength{\tabcolsep}{5pt}", r"\begin{tabular}{l" + "c"*(len(headers)-1) + "}",
        r"\toprule[1.5pt]", line(headers), r"\midrule[1pt]", *[line(r) for r in highlight(rows, groups)],
        r"\bottomrule[1.5pt]", r"\end{tabular}", r"\end{table}"])
