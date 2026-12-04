"""从验证分区选择超参数，配置与 run.py --stage select 相同。"""
import sys

from run import main


if __name__ == "__main__":
    if "--stage" in sys.argv or any(a.startswith("--stage=") for a in sys.argv):
        raise SystemExit("该入口固定用于验证选参；其他阶段请使用 run.py。")
    sys.argv[1:1] = ["--stage", "select"]
    main()
