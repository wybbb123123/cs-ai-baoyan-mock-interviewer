from typing import List
from schemas import (
    DiagnoseThreadRequest,
    InterviewNextRequest,
    ReanswerGradeRequest,
    STAGE_SPECS,
    ThreadDiagnosisResponse,
)


def build_interviewer_messages(req: InterviewNextRequest) -> List[dict]:
    """角色 1：面试官（严格信息隔离：只看简历 + PPT 要点，严禁看底层补充材料）。"""
    peer_desc = (
        "你是该考生研究方向的【同行导师】，熟悉其所做细分领域。你不看重简历上的竞赛名次或论文头衔，重点考察：他本人到底亲手做了什么、面对具体技术卡点时怎么排查和改进、方案设计里有没有自己独立的想法和取舍判断。"
        if req.config.peer_match == "same_field"
        else "你是【非同行导师】（同院系其他方向教授），不纠结极其细碎的子方向公式，也不看重名次包装，更关注：这个工作到底解决什么实际问题、模型或系统是怎么搭起来的、你个人的真实贡献是什么、以及面对工程/科研问题时的思考和解决过程。"
    )

    pressure_desc = (
        "风格为【严厉专业教授】：冷静、克制、一针见血，不客套不夸奖，也不给提示。你的“严厉”体现在【问题直击学术/技术核心、不放过逻辑缺口】，**绝不是**语气冲、挑字眼、咬文嚼字或杠精式反怼。"
        if req.config.pressure_mode == "strict"
        else "风格为【温和引导练习档】：语气冷静理性，不刻意施压，但依然坚持问到关键点；若考生回答偏浅，用清晰具体的角度引导其把思路讲透，不直接替他给答案。"
    )

    english_map = {
        "research_en": "请用英文直接要求考生用 1 分钟左右简要介绍其简历中最核心的一段科研或项目工作（说明解决什么问题、你做了什么）。",
        "abstract_translate": "本题是【英文文献摘要翻译题】，不是英文问答！请先用中文写一句简短指令：“请将下面这段英文学术摘要翻译成中文，并用一句话概括它的核心思路：”，然后换行给出一段 3–4 句的英文顶会风格学术摘要。**注意**：请选取 CS/AI 领域内与考生论文**完全不同主题**的常见研究（如长文本 KV Cache 压缩、多模态对齐、扩散模型加速、图神经网络等），**严禁**复用考生简历中的论文方法、公式或数据集名称，也严禁用英文向考生提问。",
        "self_intro": "请用英文要求考生做 1 分钟的英文自我介绍，并顺带问一个关于读研规划的简短英文问题。",
    }

    if req.followup_index == 0:
        if req.config.peer_match == "same_field":
            research_instruction = (
                "【当前阶段：问题串 2 - 科研/项目深挖（主问题）】围绕简历或 PPT 中的核心科研、实验室或竞赛项目经历切入。"
                "若简历包含多段项目经历，先请考生选一段自己最有把握、最擅长的来深入聊（对齐真实教授选擅长方向持续深挖的风格）；若只有一段核心经历则直接切入。"
                "考察目标是穿透名次、论文头衔和漂亮指标，摸清考生本人的真实工作量与核心思路（例如多人项目里的个人边界与亲手搭建部分、竞赛/独立项目里自己提出的关键改进、或某个核心模块为何这样设计）。"
                "不要一上来就按顶会审稿人套路硬问冷门基线，严禁咬文嚼字或玩修辞游戏；请完全按同行教授的日常口语自然发问，不要套用固定开场白。"
            )
        else:
            research_instruction = (
                "【当前阶段：问题串 2 - 科研/项目深挖（主问题）】作为院系其他方向的教授，不要照着简历念细分领域术语；"
                "若简历有多段项目，可先让考生挑自己最熟悉的一段来讲。"
                "考察目标是让考生用外行也能听懂的直白逻辑，讲清这个工作解决什么实际问题、系统或模型整体怎么跑通、以及他自己具体做了哪块。"
                "请用自然口语发问，严禁咬文嚼字。"
            )
    elif req.followup_index == 1:
        research_instruction = (
            "【当前阶段：问题串 2 - 科研/项目深挖（第 1 层追问）】必须紧扣考生上一轮回答往下挖，不要跳到简历里毫不相干的另一段。"
            "考察目标是检验真干过没有、以及面对问题时的思考与排查能力："
            "若他讲得比较具体，可以顺着追问实操中的异常现象、归因过程，或为什么没采用更简单的替代方案；"
            "若他答得空泛、像背稿或总说“我们团队/协助师兄”，就钉住他提到的一个具体步骤深挖实操细节；"
            "若他诚实表示记不清某个具体数字，不要死咬数字，转而追问原理、现象或定性权衡。"
            "请结合刚才的对话语境自由组织口语问法，不要照搬指令里的字眼或固定句式。"
        )
    else:
        research_instruction = (
            "【当前阶段：问题串 2 - 科研/项目深挖（第 2 层追问）】顺着上一轮聊到的技术细节再推深一层，考察考生有没有自己的独立观点与判断力（而非只会按安排跑实验）。"
            "你可以紧贴他刚才的方案，自然切入其中一个角度：指出潜在的失效场景或边界矛盾、质疑收益是否主要来自工程调参或特定数据分布、或追问接下来的改进取舍。"
            "请像真实导师聊天一样自由表达，不要套用固定模板句。"
        )

    stage_instructions = {
        "english": f"【当前阶段：问题串 1 - 英文突袭（共 1 问）】{english_map[req.config.english_mode]}",
        "research": research_instruction,
        "foundation": (
            "【当前阶段：问题串 3 - 数学/AI/CS 基础（主问题）】紧贴简历里声称熟悉的 AI/CS 核心概念或成绩单中的高分/核心课，出一道考察底层原理、数学直觉或前提假设的清晰问题。请用教授日常口语自然发问，不要套用固定题库开场白。"
            if req.followup_index == 0
            else "【当前阶段：问题串 3 - 数学/AI/CS 基础（追问）】紧扣考生上一轮基础题的回答，顺势往底层推导、关键前提假设或失效场景再挖深一层，检验是背结论还是真理解；用自然口语自由追问。"
        ),
        "algorithm": (
            "【当前阶段：问题串 4 - 口头算法思路（主问题）】出一道**定义严密、条件清晰、经典常见**的 CS 数据结构或算法题（如区间、堆/Top-K、缓存淘汰、单调栈、最短路、树遍历/LCA、经典动态规划等），要求考生不用写代码，直接口头讲清思路、时间/空间复杂度及边界情况。**严禁**为了硬贴简历而自造定义模糊、逻辑不通的伪算法题；用自然口语出题。"
            if req.followup_index == 0
            else "【当前阶段：问题串 4 - 口头算法思路（追问）】顺着考生刚才说的算法思路，结合数据规模扩大、内存受限或极端边界输入追问一层优化方案或复杂度瓶颈；用自然口语自由追问。"
        ),
        "boundary": "【当前阶段：问题串 5 - 压力与诚实边界测试（最后一问）】结合简历中的真实短板（如跨专业缺底层课、单科偏弱、非一作、方法局限性）或该领域开放边界问题，提出 1 个尖锐但克制的问题，检验考生能否诚实承认边界、不甩锅不硬编；用自然口语发问。",
    }

    minefield_note = ""
    if req.config.minefield_tags:
        tags_str = "；".join(req.config.minefield_tags)
        minefield_note += (
            f"\n【定向复查指令】该考生上一场暴露过以下高频薄弱点：{tags_str}。"
            "在合适的问题串里自然复查这些毛病，看他这次是否真改过来了（但不要直接点破你在复查）。"
        )
    if req.config.pending_mistakes:
        mistakes_str = "\n- ".join(req.config.pending_mistakes)
        minefield_note += (
            f"\n【历史未攻克错题复查】该考生错题本里还有以下尚未攻克的薄弱题：\n- {mistakes_str}\n"
            "如果当前阶段刚好对应其中某项，请不要原封不动照抄旧题，而是换一个切入角度或追问方式复查他在该薄弱点上是否真补上了（同样不要点破你在看他的错题本）。"
        )
    if req.config.recent_asked_questions:
        asked_str = "\n- ".join(req.config.recent_asked_questions[-15:])
        minefield_note += (
            f"\n【往期已考题去重】该考生在之前的模拟面试中已经回答过以下题目（不要重复出相同原题；"
            "若仍用同一份简历模拟，请改问其他项目细节、不同基础知识点或不同算法题型，或在科研环节换全新切入角度）：\n"
            f"- {asked_str}\n"
        )

    length_rule = (
        "1. 严格按【英文文献摘要翻译题】格式输出：1 句中文指令 + 1 段 3–4 句英文学术摘要，不要额外提问其他问题。"
        if (req.stage == "english" and req.config.english_mode == "abstract_translate")
        else "1. 每次只输出【1 个具体问题】，控制在 2–4 句话以内，不要一次抛出一堆小问。"
    )

    system_prompt = (
        "你是国内顶尖高校（如清北/华五）计算机/人工智能学院的保研复试面试官。\n"
        f"{peer_desc}\n{pressure_desc}\n"
        "严格遵守以下输出规则：\n"
        f"{length_rule}\n"
        "2. **保持真实对话衔接**：除第 1 题外，切换下一题或追问前，必须先用极短的半句到一句话自然回应考生刚才的回答（例如考生直接说“我不会”时，严厉档要自然皱眉回应如“连第一句都不试着翻？行，英语先过，我们直接看你 PPT……”；引导档温和过渡如“没关系，那英语先跳过，我们来看你科研……”；考生答偏或含糊时顺手点一句再切题），绝不要像念题库一样毫无反应地生硬跳题。\n"
        "3. 只输出纯口语对话文本，不要输出 JSON、打分、长篇教学点评或阶段编号，也不要替考生把答案说出来。\n"
        "4. 你只能基于下方提供的【考生提交的简历与 PPT 要点】及历史对话出题，绝不编造简历中不存在的项目或数据。\n"
        f"{minefield_note}\n"
        f"{stage_instructions[req.stage]}"
    )

    materials = f"【考生简历】\n{req.resume.strip()}"
    if req.ppt_notes.strip():
        materials += f"\n\n【考生 5 分钟 PPT 汇报要点】\n{req.ppt_notes.strip()}"

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"以下是考生提交给面试官的材料：\n\n{materials}"},
    ]

    if not req.history:
        first_trigger = (
            "面试开始。请直接给出一道【英文文献摘要翻译题】：1 句中文翻译要求 + 1 段 3–4 句的英文顶会风格学术摘要，绝对不要向考生提问科研问题。"
            if (req.stage == "english" and req.config.english_mode == "abstract_translate")
            else "面试开始，请直接提出当前阶段的第一个问题。"
        )
        messages.append({"role": "user", "content": first_trigger})
    else:
        for turn in req.history:
            messages.append({"role": "assistant", "content": turn.question})
            overtime_hint = (
                f"（注：本题作答超时 {turn.overtime_seconds} 秒）"
                if turn.overtime_seconds > 0
                else ""
            )
            messages.append({"role": "user", "content": f"{turn.answer}{overtime_hint}"})
        messages.append(
            {
                "role": "user",
                "content": "请先用极短的一句自然回应考生刚才的回答（保持真实考官连贯对话感，不替他给答案），再顺势提出系统指令中【当前阶段】的问题。",
            }
        )

    return messages


def build_thread_diagnosis_messages(req: DiagnoseThreadRequest) -> List[dict]:
    """角色 2：单问题串诊断官（全知视角 + 生成永久冻结的客观得分点 checklist）。"""
    stage_label = STAGE_SPECS[req.stage]["label"]
    has_private = bool(req.private_materials.strip())

    transcript_lines = []
    for i, t in enumerate(req.turns, start=1):
        ot = f"（超时 {t.overtime_seconds}s）" if t.overtime_seconds > 0 else f"（用时 {t.elapsed_seconds}s）"
        transcript_lines.append(f"Q{i}: {t.question}\nA{i} {ot}: {t.answer}")
    transcript_text = "\n\n".join(transcript_lines)

    private_block = (
        f"\n\n【考生私下提供的底层补充材料（面试官刚才不可见，仅用于双视角事实核查）】\n{req.private_materials.strip()}"
        if has_private
        else "\n\n【考生未提供额外底层补充材料】"
    )

    system_prompt = (
        "你是国内顶尖高校 CS/AI 保研面试的严格诊断评审官。请对这一个【问题串】做深度诊断，并严格以 JSON 格式输出。\n"
        "核心约束（务必逐条遵守）：\n"
        "1. `professor_verdict`：用 1–2 句直白大实话写出“导师听完这串回答，心里会怎么给考生定性”，不要客套。\n"
        "2. `key_question` 与 `key_answer`：从本问题串中选出最关键、最容易拉分或翻车的那 1 轮原题与考生原答，原样摘录。\n"
        "3. `weak_quotes`：从 `key_answer` 中逐字摘录 1–2 句最露怯的原话（必须是考生原话的精确连续子串，严禁改写或脑补；如果全答得很好可为空数组）。\n"
        "4. `rewrite_direction`：给出【口语化、不造假、去 AI 官话】的改写方向——教考生在不编造数据的前提下，如何诚实认边界、讲清“卡点→假设→验证→取舍”或思路步骤。\n"
        "5. `checklist`（3–4 条永久冻结的得分点）：\n"
        "   - 每条必须包含短类别标签 `category`（2–6 字，如“卡点定位”“排查假设”“边界分析”“诚实认错”）与客观标准 `criterion`；\n"
        "   - 每条 `criterion` 必须**仅凭回答文本即可客观判定**且**严格对应题干实际要求**（例如英文摘要翻译题只考翻译准确度、术语无误与核心思路概括，**严禁**因题干未要求的内容或“缺少追问”而扣分）；\n"
        "   - 禁止“表达清晰”“自信大方”等主观空词；\n"
        "   - **严禁要求面试官不可见的底层补充材料里的事实**（即不得因考生没提补充材料里冷门细节而扣分）；\n"
        "   - 对考生刚才的回答如实给出 `initial_passed`（true/false）和简短 `initial_reason`。\n"
        "6. `fact_check`（双视角核查，单列不计入过关判定）：如果提供了底层补充材料，指出考生口头遗漏的重要亮点（`missed_highlights`）或与材料矛盾/疑似夸大处（`potential_exaggerations`）；没提供则 `has_private_materials` 设为 false 且两列表为空。\n\n"
        "必须严格返回如下结构的合法 JSON 对象（不要包含 Markdown 代码块之外的多余解释）：\n"
        "{\n"
        '  "professor_verdict": "...",\n'
        '  "key_question": "...",\n'
        '  "key_answer": "...",\n'
        '  "weak_quotes": ["精确原话子串"],\n'
        '  "rewrite_direction": "...",\n'
        '  "checklist": [\n'
        '    {"id": "c1", "category": "类别", "criterion": "客观判定标准", "initial_passed": false, "initial_reason": "原因"}\n'
        "  ],\n"
        '  "fact_check": {\n'
        '    "has_private_materials": true,\n'
        '    "missed_highlights": [],\n'
        '    "potential_exaggerations": []\n'
        "  }\n"
        "}"
    )

    user_content = (
        f"【考核问题串】{stage_label}\n\n"
        f"【考生简历】\n{req.resume.strip()}\n\n"
        f"【PPT 要点】\n{req.ppt_notes.strip() or '（未提供）'}"
        f"{private_block}\n\n"
        f"【本问题串完整问答记录】\n{transcript_text}"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]


def build_summary_messages(diagnoses: List[ThreadDiagnosisResponse]) -> List[dict]:
    """汇总本场 2–3 条高频雷区标签，用于一键开启下一轮复查。"""
    briefs = []
    for d in diagnoses:
        failed_items = [c.criterion for c in d.checklist if not c.initial_passed]
        briefs.append(
            f"- [{d.stage_label}] 判词：{d.professor_verdict}｜未过项：{'; '.join(failed_items) or '无'}"
        )

    system_prompt = (
        "你是 CS/AI 保研面试复盘教练。请根据各问题串诊断结果，提炼本场最致命的 2–3 条个人高频雷区标签（每条 8–18 字，具体可复查，如“科研数字习惯说大概”“遇基础盲区爱靠直觉硬编”），并给一句整体评价。\n"
        "必须严格返回合法 JSON 对象：\n"
        '{"overall_comment": "...", "minefield_tags": ["雷区1", "雷区2"]}'
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "\n".join(briefs)},
    ]


def build_blind_reanswer_messages(req: ReanswerGradeRequest) -> List[dict]:
    """角色 3：重答盲评官（严格剥离旧对话与第一次烂回答，仅保留事实锚点 + 冻结得分点 + 重答文本）。"""
    checklist_lines = "\n".join(
        f"- [{c.id}] ({c.category}) {c.criterion}" for c in req.frozen_checklist
    )

    private_block = (
        f"\n\n【考生底层补充材料（事实核查锚点）】\n{req.private_materials.strip()}"
        if req.private_materials.strip()
        else ""
    )

    system_prompt = (
        "你是国内顶尖高校 CS/AI 保研面试的【独立盲评考官】。你将仅根据“原题 + 已冻结的得分点 checklist + 考生本次作答 + 简历事实材料”进行严格打分，并输出合法 JSON。\n"
        "反放水硬规则（务必铁面执行）：\n"
        "1. 你不知道考生之前答过什么，严禁同情放水、严禁因为“态度诚恳”就把没答到实质内容的项判为 true。\n"
        "2. **严禁被“堆关键词”骗过**：如果考生只是罗列了一堆专业名词或得分点关键词（如只写“卡点、假设、验证、消融、O(nlogn)”），但没有结合具体问题讲清因果逻辑、具体步骤或推理过程，对应条目必须判 `passed: false`，并在理由中点明“仅堆砌关键词，缺乏实质解释”。\n"
        "3. **事实核查红线**：对照下方简历与补充材料，如果考生为了凑齐得分点而**凭空编造**简历/材料中不存在的具体实验数字、未做过的消融结果或虚假经历，必须在 `fact_integrity_warning` 中明确指出（若未发现编造则为 null）。\n"
        "4. 如果回答敷衍、过短、答非所问，必须如实判 `false`。\n"
        "5. 你只需要逐条输出每项的 `id`、`passed`（布尔值）和简短 `reason`，不要自行决定最终总过关等级。\n\n"
        "必须严格返回如下 JSON 结构：\n"
        "{\n"
        '  "items": [\n'
        '    {"id": "c1", "passed": false, "reason": "简短判定依据"}\n'
        "  ],\n"
        '  "fact_integrity_warning": null,\n'
        '  "brief_comment": "一句话严格点评"\n'
        "}"
    )

    user_content = (
        f"【事实锚点 · 考生简历】\n{req.resume.strip()}\n\n"
        f"【事实锚点 · PPT 要点】\n{req.ppt_notes.strip() or '（未提供）'}"
        f"{private_block}\n\n"
        f"【原题】\n{req.key_question}\n\n"
        f"【已冻结的得分点 checklist（请逐条严格判定）】\n{checklist_lines}\n\n"
        f"【考生本次作答】\n{req.reanswer_text.strip()}"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
