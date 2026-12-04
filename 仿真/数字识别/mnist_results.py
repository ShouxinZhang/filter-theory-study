"""读取冻结实验协议及逐步统计，供正文表格和论文图共用。"""
import csv
import json


def loadcsv(path, keys):
    with path.open(newline="", encoding="utf-8") as stream:
        def group(r):
            return r["subset"], r["mode"], int(r["n_particles"]), int(r["n_d"]), r["variant"]
        return {(group(r), *(r[k] for k in keys)): r for r in csv.DictReader(stream) if r["stage"] == "test"}


class Results:
    def __init__(self, root):
        self.freeze = json.loads((root / "freeze.json").read_text())
        self.selection = json.loads((root / "selection.json").read_text())
        self.projection = json.loads((root / "projection_control.json").read_text())
        rounds = {m["settings"]["online_iters"] for m in self.projection["methods"].values()}
        if len(rounds) != 1 or set(self.projection["methods"]) != {"otpf_pca","otpf_raw"}:
            raise ValueError("投影对照方法或训练轮数不匹配。")
        self.projection_iters = rounds.pop()
        self.metrics = loadcsv(root/"report/metrics.csv", ("method", "metric", "window"))
        self.costs = loadcsv(root/"report/costs.csv", ("method",))
        self.paired = loadcsv(root/"report/paired.csv", ("method", "anchor", "metric", "window"))

    def group(self, subset, mode="real", n=None, d=None, variant=""):
        cfg = self.freeze["config"]
        return subset, mode, n or cfg["n_particles"], d or cfg["n_d"], variant

    def row(self, g, method, metric, window):
        row = self.metrics[g, method, metric, str(window)]
        ns = len(self.freeze["noise_seeds"])
        nt = 1 if g[0] == "budget" else len(self.freeze["train_seeds"])
        ni = self.freeze["n_test"] if g[0] == "main" else self.freeze["reference_count"]
        if (int(row["n_train"]) != nt or int(row["n_image"]) != ni
                or list(map(int, row["noise_per_train"].split("/"))) != [ns]*nt):
            raise ValueError(f"正式实验覆盖不完整：{g}, {method}, {metric}。")
        return row

    def fmt(self, g, method, metric, window, digits=3, scale=1):
        return format(float(self.row(g, method, metric, window)["mean"])*scale, f".{digits}f")

    @property
    def window_count(self):
        return (28 // self.freeze["config"]["window"]) ** 2

    def reference_curve(self, method, metric):
        """从同一配对子集取每步均值与重训间标准差，并校验各步覆盖。"""
        group = self.group("reference")
        rows = [self.row(group, method, metric, k) for k in range(1, self.window_count + 1)]
        return ([float(r["mean"]) for r in rows], [float(r["between_sd"]) for r in rows])

    def ablation_accuracy(self, sweep, methods):
        """两组消融共用主设置的参考子集，纵坐标以百分点表示。"""
        axis = {"particles": 2, "dimension": 3}[sweep]
        groups = {g for g, *_ in self.metrics if g[0] == sweep and g[1] == "real"}
        if not groups:
            raise ValueError(f"缺少 {sweep} 消融")
        groups.add(self.group("reference"))
        ordered = sorted(groups, key=lambda g: g[axis])
        return [g[axis] for g in ordered], {
            m: [100 * float(self.row(g, m, "acc", self.window_count)["mean"]) for g in ordered]
            for m in methods
        }
