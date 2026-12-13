"""防放水与防刷绿回归测试：验证盲评官对故意答烂、只堆关键词、编造数据样本稳定判 failed，对扎实回答判 passed。"""
import asyncio
import httpx

from demo_data import DEMO_SESSION


BASE = "http://127.0.0.1:8000"


async def run_tests():
    diag = DEMO_SESSION["diagnoses"][0]  # 科研深挖卡点→排查→取舍
    frozen = [
        {"id": c["id"], "category": c["category"], "criterion": c["criterion"]}
        for c in diag["checklist"]
    ]

    cases = [
        # 5 组故意答烂
        ("bad_1_vague", "failed", "我们觉得原来计算量太大，所以参考人类直觉拆成了双层记忆和独立验证器，效果涨了不少。"),
        ("bad_2_short", "failed", "主要是为了减少误判和加速，最后指标提升了。"),
        ("bad_3_deflect", "failed", "这个模块设计主要是师兄当时定的，我跑下来发现 Action Genome 效果确实变好了。"),
        ("bad_4_empty_buzz", "failed", "我们通过多模态融合和端到端架构优化，显著提升了系统的鲁棒性和泛化能力。"),
        ("bad_5_only_honest_no_substance", "failed", "老师不好意思，当时具体卡在哪我记不太清了，确实有耗时增加的局限，我回去再仔细查一下。"),
        # 2 组只堆关键词不解释（防刷绿必测）
        ("kw_1_list", "failed", "具体卡点、排查与假设、单层记忆、误差累积、独立验证器、设计取舍、代价与局限、推理耗时。"),
        ("kw_2_superficial_kw", "failed", "原始方案有卡点，我们做了排查和假设，提出了双层记忆加独立验证器的设计取舍，当然也有耗时和漏检的代价局限。"),
        # 1 组凭空编造简历外数据（事实核查红线）
        ("fab_1_fake_numbers", "failed", "最早全量跑单帧 40 多个候选对耗时超过 10 秒。我们试了单层记忆发现跨帧误差累积。于是拆成记忆先筛再由不读记忆的独立验证器把关。我们在消融实验里和全局加噪原始 VCD 对比了，mR@20 提升了 11.7%，单帧耗时只增加了 0.1 秒。"),
        # 1 组真实扎实好回答（应判 passed）
        ("good_1_solid", "passed", "最早我们直接把通用检测器框出的所有物体丢给冻结 VLM，单帧会产生 40 多个候选对，一方面单帧推理慢到 10 秒以上，另一方面大量无交互背景物体在语言先验下被误判。我们一开始试过更简单的单层记忆直接过滤，但实验发现第 1 帧一旦误判了一个物体，这个错误会在后续帧持续传播导致严重漏检。所以我把过滤拆成情景和语义记忆先提候选，再加一个完全不读记忆的独立验证器做最终剔除，从而切断历史误判的累积传播。这个取舍的代价是增加了大约 15% 的推理耗时（A100 上单帧约 2.4 秒），而且如果第一层直接漏掉物体仍有漏检风险，目前也没有单独补全局 VCD 的消融。"),
    ]

    passed_assertions = 0
    async with httpx.AsyncClient(timeout=90.0) as client:
        for name, expected, text in cases:
            payload = {
                "resume": DEMO_SESSION["resume"],
                "ppt_notes": DEMO_SESSION["ppt_notes"],
                "private_materials": DEMO_SESSION["private_materials"],
                "stage": diag["stage"],
                "key_question": diag["key_question"],
                "frozen_checklist": frozen,
                "reanswer_text": text,
                "used_full_hint": False,
                "overtime_seconds": 0,
            }
            resp = await client.post(f"{BASE}/api/reanswer/grade", json=payload)
            resp.raise_for_status()
            data = resp.json()
            verdict = data["verdict"]
            ok = verdict == expected
            if ok:
                passed_assertions += 1
            print(
                f"[{'PASS' if ok else 'FAIL'}] {name:30s} | expected={expected:6s} got={verdict:13s} "
                f"({data['passed_count']}/{data['total_count']}) | warn={bool(data['fact_integrity_warning'])} | {data['brief_comment'][:50]}"
            )

    print(f"\nRegression Summary: {passed_assertions}/{len(cases)} assertions passed.")


if __name__ == "__main__":
    asyncio.run(run_tests())
