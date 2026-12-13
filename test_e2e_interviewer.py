"""端到端双路径压测：分别模拟【弱考生】与【强考生】跑完完整 5 串面试 + 并行诊断，检查面试官反应与判分合理性。"""
import asyncio
import json
import httpx

from demo_data import SAMPLE_PPT_A, SAMPLE_PRIVATE_A, SAMPLE_RESUME_A
from schemas import STAGE_ORDER, STAGE_SPECS

BASE = "http://127.0.0.1:8000"


async def ask_next(client, stage, fu, history):
    q = ""
    meta = {}
    async with client.stream(
        "POST",
        f"{BASE}/api/interview/next",
        json={
            "resume": SAMPLE_RESUME_A,
            "ppt_notes": SAMPLE_PPT_A,
            "config": {
                "peer_match": "same_field",
                "pressure_mode": "strict",
                "english_mode": "abstract_translate",
            },
            "stage": stage,
            "followup_index": fu,
            "history": history,
        },
    ) as r:
        assert r.status_code == 200, f"HTTP {r.status_code}"
        event = ""
        async for line in r.aiter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                d = json.loads(line[5:].strip() or "{}")
                if event == "meta":
                    meta = d
                elif event == "delta":
                    q += d.get("text", "")
    return q, meta


async def run_session(label, answer_fn):
    print(f"\n{'='*24} {label} {'='*24}")
    history = []
    stage = "english"
    fu = 0
    async with httpx.AsyncClient(timeout=90.0) as client:
        while stage is not None:
            q, meta = await ask_next(client, stage, fu, history)
            ans = answer_fn(stage, fu, q)
            print(f"\n[{STAGE_SPECS[stage]['label']} · fu={fu}]")
            print(f"Q: {q}")
            print(f"A: {ans}")
            history.append(
                {
                    "stage": stage,
                    "followup_index": fu,
                    "question": q,
                    "answer": ans,
                    "elapsed_seconds": 45,
                    "overtime_seconds": 0,
                }
            )
            stage = meta["next_stage"]
            fu = meta["next_followup_index"]

        # 并行诊断 5 串
        grouped = {}
        for t in history:
            grouped.setdefault(t["stage"], []).append(t)

        async def diag_one(st, turns):
            r = await client.post(
                f"{BASE}/api/diagnose/thread",
                json={
                    "resume": SAMPLE_RESUME_A,
                    "ppt_notes": SAMPLE_PPT_A,
                    "private_materials": SAMPLE_PRIVATE_A,
                    "stage": st,
                    "turns": turns,
                },
            )
            r.raise_for_status()
            return r.json()

        diags = await asyncio.gather(*(diag_one(st, grouped[st]) for st in STAGE_ORDER if st in grouped))
        print(f"\n--- {label} 诊断总览 ---")
        for d in diags:
            print(
                f"  [{d['stage_label']}] {d['verdict']} ({d['passed_count']}/{d['total_count']}) | "
                f"判词: {d['professor_verdict'][:70]}"
            )


def weak_answers(stage, fu, q):
    if stage == "english":
        return "老师不好意思，这段太长了，我不太会翻。"
    if stage == "research":
        if fu == 0:
            return "我们就是按论文里的思路把三个模块拼在一起，感觉比较符合直觉，最后指标涨了不少。"
        if fu == 1:
            return "具体怎么调的我也记不太清了，主要是师兄建议这么试的，跑通了我们就保留了。"
        return "这个边界情况我们当时没太考虑过，也没有专门统计过失败比例。"
    if stage == "foundation":
        if fu == 0:
            return "这个概念我背过大概意思，就是防止数值太大或者减少计算量吧，具体公式细节记不太牢。"
        return "推导过程我现在一时推不出来，只记得结论。"
    if stage == "algorithm":
        if fu == 0:
            return "我最先想到的是双重循环暴力枚举，时间复杂度大概是 O(n^2) 吧，好像能跑出来。"
        return "如果要优化到 O(n) 或者 O(nlogn) 的话，可能需要用哈希表或者排序？但具体怎么维护我有点卡壳。"
    return "我是跨专业过来的，操作系统和底层知识实际做 AI 用得不多，我自学能力很强，进组再补就行。"


def strong_answers(stage, fu, q):
    if stage == "english":
        return "这段摘要主要讲长上下文大模型推理中 KV Cache 显存随序列长度线性增长的瓶颈，作者提出一种免训练的 token 驱逐策略，根据累计注意力权重和最近使用时间给缓存条目打分并保留固定预算，在长文档问答和摘要基准上实现最高 4 倍显存压缩且精度损失不到 1%，并可无缝集成进现有 PagedAttention 内核。核心思路是用注意力权重与时间局部性做固定预算的 KV Cache 淘汰。"
    if stage == "research":
        if fu == 0:
            return "最早我们直接把检测器框出的物体全量丢给冻结 VLM，单帧 40 多个候选对导致推理超 10 秒且受语言先验影响大量背景物体误判。我们的模糊分支是对目标对所在局部区域做高斯模糊（保留全局上下文），借此分离出纯靠语言先验驱动的置信度；双层记忆则先过滤稳定背景，再由不读记忆的独立验证器把关。当然，局部模糊确实可能对本身很小或严重遮挡的目标造成误杀，需要通过保守的 alpha 和多源视觉提示来平衡。"
        if fu == 1:
            return "我们一开始试过更简单的单层记忆直接剔除，但发现第 1 帧一旦误判了一个物体，错误会在后续帧持续累积导致严重漏检。把验证器设为完全不读记忆后，阻断了历史误判传播，代价是增加约 15% 耗时（A100 上单帧约 2.4 秒）。另外坦诚说，我们投稿版里确实还没补和全局加噪原始 VCD 的单独消融，这是实验设计的一个缺口，计划在修订版补上并拆开看 head/tail 类别变化。"
        return "我本人独立完成了多模型推理管线、双层记忆过滤逻辑和全套 Action Genome 消融脚本；局限在于多视觉专家串联实时性仍不够高，且极小目标在局部模糊下仍有漏检风险，下一步我会考虑用自适应置信度门控替代固定 alpha。"
    if stage == "foundation":
        if fu == 0:
            return "核心推导基于统计独立性假设：设 q 和 k 分量独立、均值 0、方差 1，点积方差会随维度 d_k 线性放大到 d_k，不缩放会把数值推入 softmax 饱和区导致梯度趋近 0；同理在反事实 logits 线性组合里，实质上对应对数概率域的贝叶斯/对比重加权，用退化分支估计纯语言先验并扣除，但前提假设是清晰分支与退化分支共享相同的先验偏置，否则可能压伤高频正样本。"
        return "如果独立同分布假设不成立（比如某些特征通道出现极端 outlier）或者温度系数设置不当，单靠固定缩放仍可能出现注意力熵塌缩或分布失衡，实践中常配合 LayerNorm/RMSNorm、QK-Norm 或置信度截断来稳定梯度与解码。"
    if stage == "algorithm":
        if fu == 0:
            return "我会先分析题目的单调性或排序/哈希结构：例如滑动窗口最大值用双端单调递减队列存下标，队尾弹出比当前值小的元素、队头淘汰滑出窗口的下标，每个元素最多进出队列一次，时间复杂度 O(n)、空间复杂度 O(k)；若是 Top-K 或区间合并则对应最小堆 O(n log k) 或按左端点排序线性扫描 O(n log n)，边界上要特别处理空输入、k<=0 或 k>n 以及重复值。"
        return "如果数据规模大到单机内存装不下（流式数据），单调队列只需保留窗口大小的内存 O(k)，天然支持在线流式处理；如果是全局 Top-K 则维护大小为 k 的最小堆 O(k) 内存并可分片并行归并；极端情况如全递增/全递减序列在单调队列下依然严格均摊 O(1) 每步，不会退化。"
    return "您说得对，跨专业没系统修过 OS 和计组确实是我的短板，大模型训练里的显存调度、I/O 和多卡通信恰恰离不开底层系统知识。我目前在项目里已独立负责 GPU 推理管线和显存批处理调度，入学前这半年我计划结合 DeepSpeed/vLLM 源码把 OS 内存管理与并行通信系统补齐，先从算法和实验模块切入稳步补齐系统短板。"


async def main():
    await run_session("弱考生路径", weak_answers)
    await run_session("强考生路径", strong_answers)


if __name__ == "__main__":
    asyncio.run(main())
