"""内置脱敏测试简历与 30 秒直达漏洞卡重答演示场次（对齐 X 同学“卡点→排查→取舍”洞察）。"""

SAMPLE_RESUME_A = """姓名：林知远
教育背景：华东某顶尖高校 · 工学院 · 生物医学工程（2024 级本科生）
学业表现：总 GPA 3.73 / 4.0
数理核心：概率与数理统计 95.5，数学分析 I 89，线性代数与几何 88，数学分析 II 84
计科核心：数据结构与算法（B）95，计算概论（B）92，程序设计实习 83
学术写作：学术英语写作 94，批判性思维与学术写作 94

科研经历与代表性论文：
某计算机研究所 · 视觉与多模态课题组 · 本科科研实习生
代表性工作：Interaction-Aware Pair Proposal and Hallucination-Aware Predicate Inference for Training-Free Dynamic Scene Graph Generation（共同第一作者，排位第一，在投）
- 任务定义：动态场景图生成（DSGG）将视频解析为随时间演化的三元组序列 <subject, predicate, object>。
- 核心问题：Training-Free 范式下直接组合通用检测器与冻结 VLM 存在两大瓶颈：（1）冗余交互对构造；（2）关系幻觉（细粒度视觉线索遗漏 + 语言先验主导的置信度幻觉）。
- 核心创新：提出全无训练三模块框架：
  1. 双层记忆与独立验证机制：情景记忆 + 语义记忆过滤冗余背景物体，不读取记忆的独立验证器做最终剔除判断。
  2. 关系感知多源视觉提示：针对 Attention / Spatial / Contact 三类关系分别注入视线热图、相对深度图与实例掩码。
  3. 反事实推理与 Logits 校验：构造清晰与模糊目标对区域的双分支推理，对 next-token logits 做反事实重加权 l_y = (1 + alpha) * l_clr - alpha * l_deg。
- 实验结果：在 Action Genome 基准上，Training-free 设置下显著超越现有 training-free 基线（RLIP、RLIPv2），并达到与最强弱监督方法相当的性能。

深度学习与大模型理论基础：
- 系统自学 Stanford CS231n 与 CS224n，整理 10,000+ 字笔记。
- 熟悉 Transformer（Self-Attention、位置编码、KV Cache）、VLM 幻觉抑制、对比/反事实解码及 SFT/LoRA/DPO。"""

SAMPLE_PPT_A = """5 分钟 PPT 汇报核心页：
1. 个人背景：工科跨申 CS/AI，数理与算法基础扎实。
2. 代表作 DSGG：重点讲三个模块（双层记忆过滤、多源视觉提示、反事实 Logits 校验）及在 Action Genome 上超越 RLIP/RLIPv2 的主表结果。
3. 未来规划：希望深耕多模态视频理解与 VLM 可靠性推理。"""

SAMPLE_PRIVATE_A = """（仅复盘评审可见的底层实验记录，面试官刚才不可见）
- 实际卡点与排查：最早直接把通用检测器框出的所有物体丢给冻结 VLM，单帧产生 40+ 候选对，不仅推理慢（单帧 >10s），且 VLM 受语言先验影响把大量无交互背景椅子/桌子误判为 sitting on / touching。
- 尝试与取舍：先试过单层记忆直接过滤，发现第 1 帧误判的背景物体会在后续帧持续错误传播导致漏检；因此拆成情景+语义记忆先提候选，再加“不读记忆的独立验证器”做最终把关，牺牲约 15% 耗时换回误杀率下降。
- 未做完的实验：尚未与全局加噪原始 VCD 做单独消融对比；单卡 A100 80G 实测单帧约 2.4 秒。"""

DEMO_SESSION = {
    "resume": SAMPLE_RESUME_A,
    "ppt_notes": SAMPLE_PPT_A,
    "private_materials": SAMPLE_PRIVATE_A,
    "config": {
        "peer_match": "same_field",
        "pressure_mode": "strict",
        "english_mode": "research_en",
        "minefield_tags": [],
    },
    "diagnoses": [
        {
            "stage": "research",
            "stage_label": "科研/项目深挖",
            "professor_verdict": "只背了论文里的漂亮模块名和“符合人类认知直觉”这种空话，完全没讲清实验到底卡在哪、怎么排查以及为什么做这个结构取舍，像在复述别人写好的故事。",
            "key_question": "你在论文里把过滤模块拆成了“双层记忆 + 不读记忆的独立验证器”。别念 PPT 结论，直接讲讲你们最早跑实验时到底卡在什么具体问题上？你当时试过什么更简单的方案、怎么验证它不行的，最后为什么非得做这么复杂的取舍？",
            "key_answer": "老师您好，我们当时觉得如果直接让大模型每帧全量判断计算量太大，而且记忆直接给验证器容易有误差累积。所以我们参考人类先凭经验过滤再仔细核对的认知直觉，拆成了情景记忆、语义记忆和独立验证器，最后在 Action Genome 上指标确实涨了不少。",
            "weak_quotes": [
                "参考人类先凭经验过滤再仔细核对的认知直觉",
                "最后在 Action Genome 上指标确实涨了不少",
            ],
            "rewrite_direction": "去掉“认知直觉”和“涨了不少”。按真科研排查链条口语化讲清四步：① 最早直接全量跑时遇到了什么具体卡点（候选对爆炸、背景物体误判/耗时）；② 先试过什么更简单方案（如单层记忆直接剔除）以及它暴露了什么具体失败现象（误判跨帧累积导致漏检）；③ 为什么把验证器设为“不读记忆”的独立模块来切断传播；④ 诚实交代这个取舍带来的代价（额外推理耗时）。",
            "checklist": [
                {
                    "id": "c1",
                    "category": "具体卡点",
                    "criterion": "明确说出原始方案在实验中的具体失败现象或瓶颈（如候选对过多、背景误判或耗时问题），而非笼统说“计算量大”",
                    "initial_passed": False,
                    "initial_reason": "只笼统提到“计算量太大”，未结合实验说出具体卡点现象",
                },
                {
                    "id": "c2",
                    "category": "排查与假设",
                    "criterion": "说明尝试过或对比过哪种更简单的替代方案，以及该方案为何失效（如历史误判在后续帧累积传播）",
                    "initial_passed": False,
                    "initial_reason": "仅一句带过“容易有误差累积”，未讲清简化方案如何失效",
                },
                {
                    "id": "c3",
                    "category": "设计取舍",
                    "criterion": "讲清“记忆过滤”与“不读记忆的独立验证器”各自解决什么子问题，以及为何隔离记忆能阻断误差传播",
                    "initial_passed": True,
                    "initial_reason": "提到了先筛一遍再由独立验证器把关的大致分工",
                },
                {
                    "id": "c4",
                    "category": "代价与局限",
                    "criterion": "主动交代引入该模块带来的真实代价或局限（如增加额外推理耗时/未完全消除首次漏检），且不编造未验证数据",
                    "initial_passed": False,
                    "initial_reason": "只说“指标确实涨了不少”，回避了该设计的耗时代价与边界局限",
                },
            ],
            "fact_check": {
                "has_private_materials": True,
                "missed_highlights": [
                    "底层实验记录里你实际测出“原始全量单帧 40+ 候选对、耗时 >10s”且对比过“单层记忆直接过滤导致跨帧误判漏检”，这是极强的真实科研思考过程，口头回答完全没讲出来。"
                ],
                "potential_exaggerations": [],
            },
            "passed_count": 1,
            "total_count": 4,
            "verdict": "failed",
            "needs_retry": True,
        },
        {
            "stage": "foundation",
            "stage_label": "数学/AI/CS 基础",
            "professor_verdict": "简历写了熟悉 DPO 且概率统计 95.5，但只背出“不需要 Reward Model”的表层结论，一问去掉 reference model 的后果就拿“过拟合、崩掉”万金油大词糊弄。",
            "key_question": "你简历写了熟悉 DPO。如果不看参考模型 reference model，直接拉大 chosen 和 rejected 的概率差来训练，具体会出现什么问题？",
            "key_answer": "DPO 就是把奖励函数用策略模型和 reference model 表示出来，省掉了单独训练 Reward Model。如果去掉 reference model，模型可能会过拟合到训练数据里，或者生成的句子崩掉吧。",
            "weak_quotes": [
                "模型可能会过拟合到训练数据里，或者生成的句子崩掉吧",
            ],
            "rewrite_direction": "别用“崩掉”这种空词。分两层讲清机制：① 去掉 reference model 等于去掉了 KL 散度约束，模型会剧烈偏离预训练语言分布，破坏通用语言能力；② 只拉大 log P(y_w) - log P(y_l) 时，优化器可以通过同时压低 y_w 和更猛地压低 y_l 来刷低 loss，失去基准锚点导致生成退化。",
            "checklist": [
                {
                    "id": "f1",
                    "category": "KL 约束本质",
                    "criterion": "明确指出 reference model 在 DPO 中承担的是 KL 散度正则约束（防止策略剧烈偏离预训练分布）",
                    "initial_passed": False,
                    "initial_reason": "未提及 KL 约束与偏离预训练分布",
                },
                {
                    "id": "f2",
                    "category": "退化机制",
                    "criterion": "具体解释去掉后为何会退化（如失去基准锚点、可通过同时压低正负样本概率或极端化分布来刷低 loss），而不是只说“过拟合/崩掉”",
                    "initial_passed": False,
                    "initial_reason": "仅用了“过拟合、崩掉”等模糊大词",
                },
                {
                    "id": "f3",
                    "category": "诚实边界",
                    "criterion": "不强行编造不存在的数学定理，表述准确克制",
                    "initial_passed": True,
                    "initial_reason": "没有胡编公式",
                },
            ],
            "fact_check": {
                "has_private_materials": True,
                "missed_highlights": [],
                "potential_exaggerations": [],
            },
            "passed_count": 1,
            "total_count": 3,
            "verdict": "failed",
            "needs_retry": True,
        },
    ],
    "summary": {
        "overall_comment": "科研项目只停留在复述模块名与“直觉”故事，未讲清真实的实验排查与取舍过程；基础题停留在表层背诵，遇深问习惯用空词糊弄。",
        "minefield_tags": [
            "爱用“认知直觉/涨了不少”代替排查过程与代价",
            "基础题深问时用“过拟合/崩掉”万金油大词糊弄",
        ],
    },
}

SAMPLE_PRESETS = {
    "vlm_paper": {
        "label": "多模态论文",
        "resume": SAMPLE_RESUME_A,
        "ppt_notes": SAMPLE_PPT_A,
        "private_materials": SAMPLE_PRIVATE_A,
    },
    "embodied_rl": {
        "label": "具身智能",
        "resume": """姓名：陆嘉宁（虚构脱敏）
教育背景：某顶尖 985 高校 · 信息科学技术学院 · 智能科学与技术（2024 级本科生）
学业表现：GPA 3.76 / 4.0（专业排名前 15%）
核心课程：强化学习 93，机器人学导论 90，概率论与数理统计 92，最优化方法 88

科研经历：
具身智能与机器人实验室 · 本科生科研训练（2025.10 – 至今）
项目：基于 Diffusion Policy 的桌面柔性物体抓取与 Sim2Real 迁移（在研，尚无发表论文）
- 在 Isaac Gym 仿真环境中搭建机械臂抓取毛巾与布袋的任务，通过遥操作采集 120 条演示轨迹训练 Diffusion Policy；
- 在真机 Franka 机械臂部署时尝试引入域随机化（光照、摩擦系数、相机外参扰动）缓解仿真到现实的视觉与动力学鸿沟；
- 目前状态：仿真成功率 84%，真机迁移成功率约 52%，仍在排查真机抖动与遮挡失败问题。""",
        "ppt_notes": """5 分钟 PPT 汇报核心页：
1. 展示 Isaac Gym 仿真环境与 Franka 真机抓取对比视频。
2. 介绍遥操作 120 条演示数据采集流程与域随机化尝试。
3. 说明目前真机 52% 成功率的主要失败现象。""",
        "private_materials": """（仅复盘评审可见的底层实验记录，面试官刚才不可见）
- 实际排查：最早盲加光照和摩擦随机化，真机成功率只从 40% 涨到 45%；逐帧回放 30 段失败视频后发现一半以上失败是夹爪逼近毛巾时手腕相机被遮挡，视觉骤变引发 Diffusion Policy 动作块高频抖动。
- 改进与局限：补充相机外参微扰与随机遮挡模拟后提升至 52%，但柔性布料形变动力学差异仍未根本解决。""",
    },
    "ai_systems": {
        "label": "AI Systems",
        "resume": """姓名：赵启明（虚构脱敏）
教育背景：某 985 高校 · 软件学院 · 软件工程（2024 级本科生）
学业表现：GPA 3.69 / 4.0（专业排名前 18%）
核心课程：计算机系统基础 96，编译原理 93，并行与分布式计算 95，操作系统 94，高等数学 82

项目与开源经历：
1. 自主科研/工程项目｜基于 CUDA 的稀疏注意力算子实现与推理加速（2025.11 – 2026.05）
- 从零手写块稀疏 FlashAttention 简化版 CUDA Kernel，结合 Shared Memory 分块缓存与 Warp Shuffle 归约，针对长序列固定窗口+全局 token 稀疏模式做访存合并优化；
- 在 RTX 4090 上实测 16K 序列长度下比 PyTorch 原生实现提速 2.7 倍。
2. 开源社区贡献：向某知名 LLM 推理引擎提交 3 个被合并的 PR，修复了多卡张量并行下 KV Cache 分页内存碎片导致的 OOM 边界问题，并补充对应单元测试。""",
        "ppt_notes": """5 分钟 PPT 汇报核心页：
1. Nsight Compute 性能分析图：展示算子优化前后全局显存带宽利用率变化（40%+ → 75%+）。
2. 演示开源推理引擎 PR 修复的多卡 KV Cache OOM 边界场景。""",
        "private_materials": """（仅复盘评审可见的底层实验记录，面试官刚才不可见）
- 实际卡点：初版块稀疏索引表计算量减半但 4090 延迟几乎未降、SM 占用率掉到 25% 以下；用 Nsight Compute 定位到寄存器溢写（Register Spilling）和全局 token 块负载不均。
- 权衡代价：将局部/全局 tile 拆成统一粒度任务队列并压缩部分 softmax 中间变量，提速 2.7x，但尚未对 32K+ 超长序列做极端数值精度漂移压测。""",
    },
}
