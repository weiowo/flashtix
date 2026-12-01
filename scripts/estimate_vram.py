"""GPU VRAM 估算與「地端 vs 雲端」成本比較。

用法：
  uv run python -m scripts.estimate_vram
  uv run python -m scripts.estimate_vram --model llama-3.1-8b --quant fp8 --max-num-seqs 16

VRAM 由三部分組成：
  1. 模型權重 = 參數量 × 每個參數的 bytes（FP16=2、FP8=1、AWQ 4-bit≈0.5 + 量化參數開銷）
  2. KV Cache = 2(K 和 V) × 層數 × KV heads × head_dim × bytes × 序列長度 × 同時處理的序列數
     （這是最壞情況；vLLM 的 PagedAttention 按實際用量分配，平常用不到這麼多）
  3. CUDA context、activation 等固定開銷（經驗值約 1.5 GB）

GPU 時薪、請求量等都是「假設值」，可以用參數改成你查到的實際報價。
"""

import argparse
from dataclasses import dataclass

GIB = 1024**3


@dataclass(frozen=True)
class ModelSpec:
    params_billion: float
    num_layers: int
    num_kv_heads: int  # GQA：KV heads 比 attention heads 少，KV cache 因此小很多
    head_dim: int


MODELS = {
    # 數字取自各模型公開的 config.json
    "qwen2.5-7b": ModelSpec(params_billion=7.6, num_layers=28, num_kv_heads=4, head_dim=128),
    "llama-3.1-8b": ModelSpec(params_billion=8.0, num_layers=32, num_kv_heads=8, head_dim=128),
    "qwen2.5-3b": ModelSpec(params_billion=3.1, num_layers=36, num_kv_heads=2, head_dim=128),
}

BYTES_PER_PARAM = {"fp16": 2.0, "fp8": 1.0, "awq": 0.5 * 1.1}  # AWQ：4-bit + 約 10% scale/zero 開銷
CUDA_OVERHEAD_GIB = 1.5

# 雲端 API 價格（每百萬 token，美元）
CLOUD_PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}


def estimate(
    spec: ModelSpec, quant: str, max_model_len: int, max_num_seqs: int, kv_bytes: float = 2.0
) -> dict[str, float]:
    weights = spec.params_billion * 1e9 * BYTES_PER_PARAM[quant] / GIB
    kv_per_token = 2 * spec.num_layers * spec.num_kv_heads * spec.head_dim * kv_bytes
    kv_cache = kv_per_token * max_model_len * max_num_seqs / GIB
    return {
        "weights_gib": weights,
        "kv_per_token_kib": kv_per_token / 1024,
        "kv_cache_gib": kv_cache,
        "overhead_gib": CUDA_OVERHEAD_GIB,
        "total_gib": weights + kv_cache + CUDA_OVERHEAD_GIB,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", choices=MODELS, default="qwen2.5-7b")
    ap.add_argument("--quant", choices=BYTES_PER_PARAM, default="awq")
    ap.add_argument("--max-model-len", type=int, default=8192)
    ap.add_argument("--max-num-seqs", type=int, default=32)
    ap.add_argument("--gpu-mem-gib", type=float, default=24.0, help="例如 L4 / A10G = 24")
    ap.add_argument("--gpu-memory-utilization", type=float, default=0.85)
    ap.add_argument("--gpu-hourly-usd", type=float, default=0.80, help="假設的 GPU 時薪")
    ap.add_argument("--prompt-tokens", type=int, default=800, help="每次請求平均輸入 token")
    ap.add_argument("--completion-tokens", type=int, default=150, help="每次請求平均輸出 token")
    args = ap.parse_args()

    spec = MODELS[args.model]
    est = estimate(spec, args.quant, args.max_model_len, args.max_num_seqs)
    usable = args.gpu_mem_gib * args.gpu_memory_utilization

    print(
        f"\n== VRAM 估算：{args.model} ({args.quant}), max_model_len={args.max_model_len}, "
        f"max_num_seqs={args.max_num_seqs}"
    )
    print(f"  模型權重          {est['weights_gib']:6.2f} GiB")
    print(
        f"  KV cache（最壞）  {est['kv_cache_gib']:6.2f} GiB   "
        f"（每個 token {est['kv_per_token_kib']:.0f} KiB）"
    )
    print(f"  CUDA 等開銷       {est['overhead_gib']:6.2f} GiB")
    print(f"  合計              {est['total_gib']:6.2f} GiB")
    print(
        f"  GPU 可用          {usable:6.2f} GiB  "
        f"({args.gpu_mem_gib:.0f} GiB × {args.gpu_memory_utilization})"
    )
    if est["total_gib"] <= usable:
        print("  ✅ 放得下")
    else:
        # 權重放得下時，算出最多能同時處理幾個滿長度序列
        room = usable - est["weights_gib"] - est["overhead_gib"]
        per_seq = est["kv_cache_gib"] / args.max_num_seqs
        fit = int(room / per_seq) if room > 0 else 0
        print(
            f"  ⚠️  最壞情況放不下：滿長度序列最多同時 {fit} 個"
            "（實務上多數請求很短，PagedAttention 仍可服務更多）"
        )

    monthly_gpu = args.gpu_hourly_usd * 24 * 30
    print(f"\n== 成本比較（GPU 24 小時開機：每月 ${monthly_gpu:,.0f}）")
    print(f"  每次請求約 {args.prompt_tokens} 輸入 + {args.completion_tokens} 輸出 token")
    print(
        f"  {'每月請求數':>10} | {'地端 GPU':>10} | " + " | ".join(f"{m:>18}" for m in CLOUD_PRICES)
    )
    for monthly_requests in (10_000, 100_000, 1_000_000, 10_000_000):
        row = []
        for price_in, price_out in CLOUD_PRICES.values():
            cost = (
                monthly_requests
                * (args.prompt_tokens * price_in + args.completion_tokens * price_out)
                / 1e6
            )
            row.append(f"${cost:>17,.0f}")
        print(f"  {monthly_requests:>10,} | ${monthly_gpu:>9,.0f} | " + " | ".join(row))
    for name, (price_in, price_out) in CLOUD_PRICES.items():
        per_request = (args.prompt_tokens * price_in + args.completion_tokens * price_out) / 1e6
        print(f"  損益兩平（對 {name}）：每月約 {monthly_gpu / per_request:,.0f} 次請求")
    print("\n  註：地端還要算維運人力、閒置浪費與擴充彈性；低流量時雲端幾乎一定比較划算。\n")


if __name__ == "__main__":
    main()
