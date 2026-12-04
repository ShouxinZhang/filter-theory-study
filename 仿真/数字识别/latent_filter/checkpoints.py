"""按冻结实验记录的内容标识只读加载检查点。"""
import torch


def exact_weights(run_dir, stage, content_id, *, verify=False):
    """按正式单元的内容摘要选取权重，重放时可逐张量复核。"""
    for file in sorted((run_dir / "checkpoints").glob(f"{stage}-*.pt")):
        state = torch.load(file, map_location="cpu", weights_only=True)
        if state["content_id"] == content_id and state["spec"]["stage"] == stage:
            if verify:
                from .protocol import _json_digest, _tensor_digest
                actual = _json_digest({k: _tensor_digest(v) for k, v in state["weights"].items()})
                if actual != content_id:
                    raise ValueError(f"检查点参数与冻结摘要不符：{file}")
            return state["weights"]
    raise FileNotFoundError(f"正式运行的 {stage} 检查点不存在：{content_id}")
