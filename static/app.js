(() => {
  "use strict";

  const STORAGE_MINEFIELDS_KEY = "baoyan_mock_minefields_v1";
  const STORAGE_MISTAKES_KEY = "baoyan_mock_mistakes_v1";
  const STORAGE_ASKED_KEY = "baoyan_mock_asked_v1";
  const MAX_MISTAKES = 30;
  const MAX_ASKED = 20;

  const state = {
    view: "setup",
    resume: "",
    ppt_notes: "",
    private_materials: "",
    presets: null,
    activePresetKey: "vlm_paper",
    config: {
      peer_match: "same_field",
      pressure_mode: "strict",
      english_mode: "research_en",
      minefield_tags: [],
    },
    // Interview state
    currentStage: "english",
    currentFollowup: 0,
    nextStage: null,
    nextFollowup: null,
    isLastQuestion: false,
    recommendedSeconds: 150,
    currentQuestionText: "",
    isStreaming: false,
    history: [], // [{stage, followup_index, question, answer, elapsed_seconds, overtime_seconds}]
    // Timers
    interviewTimerId: null,
    interviewElapsed: 0,
    reanswerTimerId: null,
    reanswerElapsed: 0,
    reanswerLimit: 150,
    // Diagnosis, Reanswer & Mistake Book
    diagnoses: [], // array of ThreadDiagnosisResponse
    summary: null,
    activeDiagIndex: 0,
    usedFullHint: false,
    mistakes: [],
    mistakeFilter: "all",
    activeReanswerSource: "diagnosis", // "diagnosis" | "mistake"
    activeMistakeId: null,
    sessionPriorAsked: [],
    // Voice recording
    mediaRecorder: null,
    mediaStream: null,
    audioChunks: [],
    recordingBtnId: null,
    recordingTargetId: null,
    recordingTimerId: null,
    recordingSeconds: 0,
  };

  // ---------------- DOM Helpers (Strict textContent to prevent XSS) ----------------
  const $ = (id) => document.getElementById(id);

  function showToast(msg, duration = 2800) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._tid);
    showToast._tid = setTimeout(() => el.classList.add("hidden"), duration);
  }

  function switchView(viewName) {
    state.view = viewName;
    ["setup", "interview", "diagnosis", "reanswer", "mistakes"].forEach((v) => {
      $(`view-${v}`).classList.toggle("hidden", v !== viewName);
    });
    document.querySelectorAll(".nav-step").forEach((el) => {
      el.classList.toggle("active", el.dataset.view === viewName);
    });
    const mistakeNav = $("btn-open-mistakes");
    if (mistakeNav) {
      mistakeNav.classList.toggle("active", viewName === "mistakes");
    }
    if (viewName !== "interview") stopInterviewTimer();
    if (viewName !== "reanswer") stopReanswerTimer();
    if (viewName === "mistakes") renderMistakesView();
  }

  function formatSec(sec) {
    const abs = Math.abs(sec);
    const m = String(Math.floor(abs / 60)).padStart(2, "0");
    const s = String(abs % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  // 安全高亮原话：仅用 DOM textNode 切分，绝不用 innerHTML
  function renderTextWithHighlights(container, text, quotes) {
    container.textContent = "";
    if (!quotes || quotes.length === 0) {
      container.textContent = text;
      return;
    }
    const validQuotes = quotes.filter((q) => q && text.includes(q));
    if (validQuotes.length === 0) {
      container.textContent = text;
      return;
    }
    // 简单非重叠切分
    let remaining = text;
    while (remaining.length > 0) {
      let bestIdx = -1;
      let bestQuote = "";
      for (const q of validQuotes) {
        const idx = remaining.indexOf(q);
        if (idx !== -1 && (bestIdx === -1 || idx < bestIdx)) {
          bestIdx = idx;
          bestQuote = q;
        }
      }
      if (bestIdx === -1) {
        container.appendChild(document.createTextNode(remaining));
        break;
      }
      if (bestIdx > 0) {
        container.appendChild(document.createTextNode(remaining.slice(0, bestIdx)));
      }
      const mark = document.createElement("span");
      mark.className = "weak-hl";
      mark.textContent = bestQuote;
      container.appendChild(mark);
      remaining = remaining.slice(bestIdx + bestQuote.length);
    }
  }

  // ---------------- Minefield Persistence ----------------
  function loadMinefields() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_MINEFIELDS_KEY) || "[]");
      if (Array.isArray(saved) && saved.length > 0) {
        state.config.minefield_tags = saved;
      }
    } catch (_) {
      state.config.minefield_tags = [];
    }
    renderMinefieldBanner();
  }

  function saveMinefields(tags) {
    state.config.minefield_tags = tags || [];
    try {
      localStorage.setItem(STORAGE_MINEFIELDS_KEY, JSON.stringify(state.config.minefield_tags));
    } catch (_) {}
    renderMinefieldBanner();
  }

  function renderMinefieldBanner() {
    const banner = $("minefield-banner");
    const box = $("minefield-banner-tags");
    box.textContent = "";
    if (!state.config.minefield_tags.length) {
      banner.classList.add("hidden");
      return;
    }
    banner.classList.remove("hidden");
    state.config.minefield_tags.forEach((t) => {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = t;
      box.appendChild(span);
    });
  }

  // ---------------- Recent Asked Questions Persistence ----------------
  const STAGE_LABEL_MAP = {
    english: "英文",
    research: "科研",
    foundation: "基础",
    algorithm: "算法",
    boundary: "边界",
  };

  function loadAskedQuestions() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_ASKED_KEY) || "[]");
      return Array.isArray(saved) ? saved.filter((s) => typeof s === "string").slice(-MAX_ASKED) : [];
    } catch (_) {
      return [];
    }
  }

  function recordAskedQuestion(stage, question) {
    const clean = (question || "").replace(/\s+/g, " ").trim().slice(0, 110);
    if (!clean) return;
    const entry = `[${STAGE_LABEL_MAP[stage] || stage}] ${clean}`;
    const list = loadAskedQuestions().filter((item) => item !== entry);
    list.push(entry);
    try {
      localStorage.setItem(STORAGE_ASKED_KEY, JSON.stringify(list.slice(-MAX_ASKED)));
    } catch (_) {}
  }

  // ---------------- Mistake Book Persistence ----------------
  function mistakeDedupKey(stage, keyQuestion) {
    return `${stage}::${(keyQuestion || "").trim().slice(0, 80)}`;
  }

  function loadMistakes() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_MISTAKES_KEY) || "[]");
      state.mistakes = Array.isArray(saved) ? saved : [];
    } catch (_) {
      state.mistakes = [];
    }
    updateMistakeBadge();
  }

  function saveMistakes() {
    try {
      localStorage.setItem(STORAGE_MISTAKES_KEY, JSON.stringify(state.mistakes.slice(0, MAX_MISTAKES)));
    } catch (_) {}
    updateMistakeBadge();
  }

  function updateMistakeBadge() {
    const badge = $("mistake-count-badge");
    if (!badge) return;
    const pendingCount = state.mistakes.filter((m) => m.status !== "passed").length;
    if (pendingCount > 0) {
      badge.textContent = String(pendingCount);
      badge.classList.remove("hidden");
    } else {
      badge.textContent = "0";
      badge.classList.add("hidden");
    }
  }

  function extractPrecedingTurns(turns, keyQuestion) {
    if (!Array.isArray(turns) || turns.length <= 1) return [];
    const target = (keyQuestion || "").trim();
    let matchIdx = -1;
    for (let i = 0; i < turns.length; i++) {
      const q = (turns[i].question || "").trim();
      if (q === target || (target && (q.includes(target.slice(0, 24)) || target.includes(q.slice(0, 24))))) {
        matchIdx = i;
        break;
      }
    }
    if (matchIdx <= 0) return [];
    return turns.slice(0, matchIdx).map((t) => ({
      question: t.question || "",
      answer: t.answer || "",
    }));
  }

  function buildContextDetailsEl(contextTurns, openByDefault = false) {
    const details = document.createElement("details");
    details.className = "context-details";
    if (openByDefault) details.open = true;
    const summary = document.createElement("summary");
    summary.textContent = `前情对话（共 ${contextTurns.length} 轮，帮助还原追问上下文）`;
    details.appendChild(summary);

    const list = document.createElement("div");
    list.className = "context-turns-list";
    contextTurns.forEach((t, i) => {
      const item = document.createElement("div");
      item.className = "context-turn-item";
      const q = document.createElement("div");
      q.className = "context-turn-q";
      q.textContent = `面试官（前第 ${i + 1} 轮）：${t.question}`;
      const a = document.createElement("div");
      a.className = "context-turn-a";
      a.textContent = `你的回答：${t.answer}`;
      item.appendChild(q);
      item.appendChild(a);
      list.appendChild(item);
    });
    details.appendChild(list);
    return details;
  }

  function getPendingMistakesForConfig() {
    return state.mistakes
      .filter((m) => m.status !== "passed")
      .slice(0, 3)
      .map((m) => {
        const failedCats = (m.checklist || [])
          .filter((c) => !c.initial_passed)
          .map((c) => c.category)
          .join("、");
        const qBrief = (m.key_question || "").replace(/\s+/g, " ").slice(0, 70);
        return `[${m.stage_label}] 曾未过关点：${qBrief}${failedCats ? `（未过：${failedCats}）` : ""}`;
      });
  }

  function upsertMistakeFromDiag(diag, snapshot) {
    if (!diag || diag.verdict === "passed") return;
    const dedup = mistakeDedupKey(diag.stage, diag.key_question);
    const existing = state.mistakes.find((m) => mistakeDedupKey(m.stage, m.key_question) === dedup);
    if (existing) {
      existing.updated_at = new Date().toISOString();
      if (diag.context_turns && diag.context_turns.length > 0) {
        existing.context_turns = diag.context_turns;
      }
      if (snapshot && snapshot.resume) existing.snapshot = snapshot;
      saveMistakes();
      return;
    }
    const item = {
      id: `m_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      stage: diag.stage,
      stage_label: diag.stage_label,
      key_question: diag.key_question,
      key_answer: diag.key_answer,
      context_turns: diag.context_turns || [],
      weak_quotes: diag.weak_quotes || [],
      professor_verdict: diag.professor_verdict,
      rewrite_direction: diag.rewrite_direction || "",
      checklist: diag.checklist || [],
      passed_count: diag.passed_count,
      total_count: diag.total_count,
      verdict: diag.verdict,
      status: "pending", // "pending" | "barely_passed" | "passed"
      retry_count: 0,
      best_answer: "",
      snapshot: snapshot || {
        resume: state.resume,
        ppt_notes: state.ppt_notes,
        private_materials: state.private_materials,
      },
    };
    state.mistakes.unshift(item);
    if (state.mistakes.length > MAX_MISTAKES) {
      state.mistakes = state.mistakes.slice(0, MAX_MISTAKES);
    }
    saveMistakes();
  }

  function updateMistakeAfterGrade(stage, keyQuestion, reanswerText, graded) {
    const dedup = mistakeDedupKey(stage, keyQuestion);
    const target = state.activeMistakeId
      ? state.mistakes.find((m) => m.id === state.activeMistakeId)
      : state.mistakes.find((m) => mistakeDedupKey(m.stage, m.key_question) === dedup);
    if (!target) return;

    target.retry_count = (target.retry_count || 0) + 1;
    target.updated_at = new Date().toISOString();
    if (graded.verdict === "passed") {
      target.status = "passed";
      target.best_answer = reanswerText;
    } else if (graded.verdict === "barely_passed" && target.status !== "passed") {
      target.status = "barely_passed";
      target.best_answer = reanswerText;
    }
    saveMistakes();
  }

  function formatShortTime(isoStr) {
    try {
      const d = new Date(isoStr);
      const mm = String(d.getMonth() + 1).padStart(2, "0");
      const dd = String(d.getDate()).padStart(2, "0");
      const hh = String(d.getHours()).padStart(2, "0");
      const mi = String(d.getMinutes()).padStart(2, "0");
      return `${mm}-${dd} ${hh}:${mi}`;
    } catch (_) {
      return "";
    }
  }

  function renderMistakesView() {
    const listEl = $("mistakes-list");
    const emptyEl = $("mistakes-empty");
    const summaryEl = $("mistakes-summary-text");
    listEl.textContent = "";

    const pendingCount = state.mistakes.filter((m) => m.status !== "passed").length;
    const passedCount = state.mistakes.filter((m) => m.status === "passed").length;
    summaryEl.textContent = `共 ${state.mistakes.length} 条记录 · 待攻克 ${pendingCount} 题 · 已攻克 ${passedCount} 题`;

    const filtered = state.mistakes.filter((m) => {
      if (state.mistakeFilter === "pending") return m.status !== "passed";
      if (state.mistakeFilter === "passed") return m.status === "passed";
      return true;
    });

    if (filtered.length === 0) {
      emptyEl.classList.remove("hidden");
      return;
    }
    emptyEl.classList.add("hidden");

    filtered.forEach((m) => {
      const card = document.createElement("div");
      card.className = "card mistake-card";

      const head = document.createElement("div");
      head.className = "mistake-card-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "mistake-card-title";
      const stagePill = document.createElement("span");
      stagePill.className = "pill pill-blue";
      stagePill.textContent = m.stage_label;
      titleWrap.appendChild(stagePill);

      const badge = document.createElement("span");
      if (m.status === "passed") {
        badge.className = "verdict-badge verdict-passed";
        badge.textContent = "✓ 已攻克";
      } else if (m.status === "barely_passed") {
        badge.className = "verdict-badge verdict-barely";
        badge.textContent = "△ 勉强过关（建议脱稿再练）";
      } else {
        badge.className = "verdict-badge verdict-failed";
        badge.textContent = "✗ 待攻克";
      }
      titleWrap.appendChild(badge);

      const meta = document.createElement("span");
      meta.className = "mistake-meta";
      meta.textContent = `${formatShortTime(m.updated_at || m.created_at)} · 重练 ${m.retry_count || 0} 次`;

      head.appendChild(titleWrap);
      head.appendChild(meta);
      card.appendChild(head);

      if (m.context_turns && m.context_turns.length > 0) {
        card.appendChild(buildContextDetailsEl(m.context_turns, false));
      }

      const qEl = document.createElement("div");
      qEl.className = "mistake-question";
      qEl.textContent = m.key_question;
      card.appendChild(qEl);

      const verdictBox = document.createElement("div");
      verdictBox.className = "verdict-quote-box";
      const vp = document.createElement("p");
      vp.textContent = m.professor_verdict;
      verdictBox.appendChild(vp);
      card.appendChild(verdictBox);

      if (m.best_answer) {
        const compare = document.createElement("div");
        compare.className = "mistake-compare";

        const origWrap = document.createElement("div");
        const origLabel = document.createElement("div");
        origLabel.className = "muted";
        origLabel.style.marginBottom = "4px";
        origLabel.textContent = "当时原答";
        const origBox = document.createElement("div");
        origBox.className = "answer-display";
        renderTextWithHighlights(origBox, m.key_answer, m.weak_quotes);
        origWrap.appendChild(origLabel);
        origWrap.appendChild(origBox);

        const bestWrap = document.createElement("div");
        const bestLabel = document.createElement("div");
        bestLabel.className = "mistake-best-label";
        bestLabel.textContent = m.status === "passed" ? "最近过关回答" : "最近重答（勉强过关）";
        const bestBox = document.createElement("div");
        bestBox.className = "mistake-best-box";
        bestBox.textContent = m.best_answer;
        bestWrap.appendChild(bestLabel);
        bestWrap.appendChild(bestBox);

        compare.appendChild(origWrap);
        compare.appendChild(bestWrap);
        card.appendChild(compare);
      } else {
        const origBox = document.createElement("div");
        origBox.className = "answer-display";
        renderTextWithHighlights(origBox, m.key_answer, m.weak_quotes);
        card.appendChild(origBox);
      }

      const failedCats = (m.checklist || []).filter((c) => !c.initial_passed);
      if (failedCats.length > 0) {
        const tagList = document.createElement("div");
        tagList.className = "tag-list";
        failedCats.forEach((c) => {
          const sp = document.createElement("span");
          sp.className = "tag-cat";
          sp.textContent = `未过点：${c.category}`;
          tagList.appendChild(sp);
        });
        card.appendChild(tagList);
      }

      const actions = document.createElement("div");
      actions.className = "mistake-card-actions";

      const retryBtn = document.createElement("button");
      retryBtn.className = "btn btn-primary btn-sm";
      retryBtn.textContent = m.status === "passed" ? "再练一次巩固" : "去重练这一题 →";
      retryBtn.addEventListener("click", () => openMistakeReanswer(m.id));

      const delBtn = document.createElement("button");
      delBtn.className = "btn-link";
      delBtn.textContent = "移除";
      delBtn.addEventListener("click", () => {
        state.mistakes = state.mistakes.filter((x) => x.id !== m.id);
        saveMistakes();
        renderMistakesView();
        showToast("已从错题本移除");
      });

      actions.appendChild(retryBtn);
      actions.appendChild(delBtn);
      card.appendChild(actions);

      listEl.appendChild(card);
    });
  }

  // ---------------- Setup Controls ----------------
  // ---------------- Voice Recording -> Server ASR ----------------
  function stopActiveRecordingCleanup() {
    if (state.recordingTimerId) {
      clearInterval(state.recordingTimerId);
      state.recordingTimerId = null;
    }
    if (state.mediaStream) {
      state.mediaStream.getTracks().forEach((t) => t.stop());
      state.mediaStream = null;
    }
    if (state.recordingBtnId) {
      const btn = $(state.recordingBtnId);
      if (btn) {
        btn.classList.remove("recording");
        btn.textContent = "🎙 语音输入";
        btn.disabled = false;
      }
    }
    state.mediaRecorder = null;
    state.recordingBtnId = null;
    state.recordingTargetId = null;
    state.recordingSeconds = 0;
  }

  async function toggleVoiceRecording(btnId, textareaId) {
    // 若正在录音，点一下则停止并上传转写
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      const activeBtn = $(state.recordingBtnId);
      if (activeBtn) {
        activeBtn.classList.remove("recording");
        activeBtn.textContent = "转写中...";
        activeBtn.disabled = true;
      }
      if (state.recordingTimerId) {
        clearInterval(state.recordingTimerId);
        state.recordingTimerId = null;
      }
      state.mediaRecorder.stop();
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("当前浏览器或非 HTTPS 页面禁止调用麦克风，请使用 HTTPS 链接访问", 4500);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredTypes = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4",
        "audio/ogg;codecs=opus",
      ];
      let mimeType = "";
      if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported) {
        mimeType = preferredTypes.find((t) => MediaRecorder.isTypeSupported(t)) || "";
      }

      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      state.mediaStream = stream;
      state.mediaRecorder = recorder;
      state.audioChunks = [];
      state.recordingBtnId = btnId;
      state.recordingTargetId = textareaId;
      state.recordingSeconds = 0;

      const btn = $(btnId);
      btn.classList.add("recording");
      btn.textContent = "⏹ 停止录音 00:00";

      state.recordingTimerId = setInterval(() => {
        state.recordingSeconds += 1;
        btn.textContent = `⏹ 停止录音 ${formatSec(state.recordingSeconds)}`;
        if (state.recordingSeconds >= 180 && recorder.state === "recording") {
          toggleVoiceRecording(btnId, textareaId);
        }
      }, 1000);

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) state.audioChunks.push(e.data);
      };

      recorder.onstop = async () => {
        const finalMime = recorder.mimeType || mimeType || "audio/webm";
        const ext = finalMime.includes("mp4") ? "m4a" : finalMime.includes("ogg") ? "ogg" : "webm";
        const blob = new Blob(state.audioChunks, { type: finalMime });
        const targetEl = $(textareaId);

        try {
          const fd = new FormData();
          fd.append("audio", blob, `speech.${ext}`);
          const res = await fetch("/api/asr", { method: "POST", body: fd });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
          }
          if (targetEl && data.text) {
            const sep = targetEl.value.trim() ? "\n" : "";
            targetEl.value = targetEl.value.trim() + sep + data.text;
            targetEl.focus();
            showToast("语音已转写填入，可直接微调或提交");
          }
        } catch (err) {
          showToast("语音转写失败：" + err.message, 4500);
        } finally {
          stopActiveRecordingCleanup();
        }
      };

      recorder.start();
    } catch (err) {
      stopActiveRecordingCleanup();
      showToast("无法开启麦克风：" + (err.message || "请检查浏览器麦克风权限"), 4500);
    }
  }

  function bindSegGroup(groupId, key) {
    const group = $(groupId);
    group.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        group.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.config[key] = btn.dataset.val;
      });
    });
  }

  async function handleFileUpload(fileInputId, textareaId, target) {
    const input = $(fileInputId);
    const file = input && input.files && input.files[0];
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) {
      showToast("文件超过 10MB 限制，请压缩后再试");
      input.value = "";
      return;
    }

    const labelEl = document.querySelector(`label[for="${fileInputId}"]`);
    const origLabel = labelEl ? labelEl.textContent : "";
    if (labelEl) labelEl.textContent = "解析中...";

    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("target", target);
      const res = await fetch("/api/parse-file", { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      $(textareaId).value = data.text;
      const truncNote = data.truncated ? "（超长部分已自动截断）" : "";
      showToast(`已导入 ${data.filename}（${data.chars} 字）${truncNote}`);
    } catch (e) {
      showToast("文件解析失败：" + e.message, 4500);
    } finally {
      if (labelEl) labelEl.textContent = origLabel;
      input.value = "";
    }
  }

  function applyPreset(presetKey, silent = false) {
    if (!state.presets || !state.presets[presetKey]) return;
    state.activePresetKey = presetKey;
    const p = state.presets[presetKey];
    $("input-resume").value = p.resume;
    $("input-ppt").value = p.ppt_notes;
    $("input-private").value = p.private_materials;
    document.querySelectorAll(".preset-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.preset === presetKey);
    });
    if (!silent) showToast(`已切换示例：${p.label}`);
  }

  async function fillSampleResume(silent = false) {
    try {
      const res = await fetch("/api/samples");
      const data = await res.json();
      if (data.presets) {
        state.presets = data.presets;
        applyPreset(state.activePresetKey, silent);
      } else {
        $("input-resume").value = data.resume;
        $("input-ppt").value = data.ppt_notes;
        $("input-private").value = data.private_materials;
        if (!silent) showToast("已填入脱敏示例简历、PPT 要点与底层实验记录");
      }
    } catch (e) {
      if (!silent) showToast("加载示例失败：" + e.message);
    }
  }

  async function loadQuickDemo() {
    try {
      const res = await fetch("/api/demo-session");
      const data = await res.json();
      state.resume = data.resume;
      state.ppt_notes = data.ppt_notes;
      state.private_materials = data.private_materials;
      state.config = { ...state.config, ...data.config };
      state.diagnoses = data.diagnoses;
      state.summary = data.summary;
      const snap = {
        resume: data.resume,
        ppt_notes: data.ppt_notes,
        private_materials: data.private_materials,
      };
      if (data.diagnoses && data.diagnoses.length > 0) {
        upsertMistakeFromDiag(data.diagnoses[0], snap);
      }
      renderDiagnosisView();
      openReanswerView(0);
      showToast("已加载示例错题（并自动收入错题本）：直接体验脱稿盲评重答");
    } catch (e) {
      showToast("加载演示场次失败：" + e.message);
    }
  }

  // ---------------- Interview Timer (never locks input) ----------------
  function startInterviewTimer(limitSec) {
    stopInterviewTimer();
    state.interviewElapsed = 0;
    const box = $("interview-timer");
    const val = $("interview-timer-val");
    box.classList.remove("overtime");
    val.textContent = formatSec(limitSec);

    state.interviewTimerId = setInterval(() => {
      state.interviewElapsed += 1;
      const remain = limitSec - state.interviewElapsed;
      if (remain >= 0) {
        box.classList.remove("overtime");
        val.textContent = formatSec(remain);
      } else {
        box.classList.add("overtime");
        val.textContent = `超时 +${formatSec(Math.abs(remain))}`;
      }
    }, 1000);
  }

  function stopInterviewTimer() {
    if (state.interviewTimerId) {
      clearInterval(state.interviewTimerId);
      state.interviewTimerId = null;
    }
  }

  function updateStageBar(activeStage) {
    const order = ["english", "research", "foundation", "algorithm", "boundary"];
    const activeIdx = order.indexOf(activeStage);
    document.querySelectorAll("#stage-bar .stage-pill").forEach((el) => {
      const idx = order.indexOf(el.dataset.stage);
      el.classList.toggle("active", idx === activeIdx);
      el.classList.toggle("done", idx < activeIdx);
    });
  }

  function appendChatBubble(role, label, text) {
    const historyEl = $("chat-history");
    const wrap = document.createElement("div");
    wrap.className = `msg ${role === "interviewer" ? "msg-interviewer" : "msg-candidate"}`;
    const roleEl = document.createElement("div");
    roleEl.className = "msg-role";
    roleEl.textContent = label;
    const bodyEl = document.createElement("div");
    bodyEl.className = "msg-body";
    bodyEl.textContent = text;
    wrap.appendChild(roleEl);
    wrap.appendChild(bodyEl);
    historyEl.appendChild(wrap);
    historyEl.scrollTop = historyEl.scrollHeight;
    return bodyEl;
  }

  async function startInterview() {
    const resume = $("input-resume").value.trim();
    if (resume.length < 20) {
      showToast("请先粘贴简历内容（至少 20 字），或点击「一键填入脱敏示例简历」");
      return;
    }
    state.resume = resume;
    state.ppt_notes = $("input-ppt").value.trim();
    state.private_materials = $("input-private").value.trim();
    state.history = [];
    state.diagnoses = [];
    state.summary = null;
    state.currentStage = "english";
    state.currentFollowup = 0;
    state.sessionPriorAsked = loadAskedQuestions();

    $("chat-history").textContent = "";
    $("interview-answer").value = "";
    $("btn-early-finish").classList.add("hidden");
    updateGuidedButtonText();
    switchView("interview");
    await requestNextQuestion("english", 0);
  }

  function updateGuidedButtonText() {
    const btn = $("btn-toggle-guided");
    btn.textContent =
      state.config.pressure_mode === "strict" ? "切引导档" : "切严厉档";
  }

  async function requestNextQuestion(stage, followupIndex) {
    state.isStreaming = true;
    state.currentStage = stage;
    state.currentFollowup = followupIndex;
    state.currentQuestionText = "";
    $("btn-submit-answer").disabled = true;
    $("current-turn-hint").textContent = "面试官正在思考提问...";
    updateStageBar(stage);

    const bodyEl = appendChatBubble("interviewer", "面试官", "");
    const bubbleWrap = bodyEl.parentElement;
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 45000);

    try {
      const resp = await fetch("/api/interview/next", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          resume: state.resume,
          ppt_notes: state.ppt_notes,
          config: {
            ...state.config,
            pending_mistakes: getPendingMistakesForConfig(),
            recent_asked_questions: state.sessionPriorAsked || [],
          },
          stage,
          followup_index: followupIndex,
          history: state.history,
        }),
      });

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let currentEvent = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (line.startsWith("event:")) {
            currentEvent = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            const payloadStr = line.slice(5).trim();
            if (!payloadStr) continue;
            const payload = JSON.parse(payloadStr);
            if (currentEvent === "meta") {
              state.nextStage = payload.next_stage;
              state.nextFollowup = payload.next_followup_index;
              state.isLastQuestion = payload.is_last_question;
              state.recommendedSeconds = payload.recommended_seconds || 150;
              const fuLabel =
                payload.current_followup_index === 0
                  ? "主问题"
                  : `追问第 ${payload.current_followup_index} 层`;
              $("current-turn-hint").textContent = `当前：${payload.current_stage_label} · ${fuLabel}`;
            } else if (currentEvent === "delta") {
              state.currentQuestionText += payload.text;
              bodyEl.textContent = state.currentQuestionText;
              $("chat-history").scrollTop = $("chat-history").scrollHeight;
            } else if (currentEvent === "error") {
              throw new Error(payload.detail || "流式输出出错");
            }
          }
        }
      }

      clearTimeout(timeoutId);
      if (!state.currentQuestionText.trim()) {
        throw new Error("连接意外中断，未收到提问内容");
      }

      recordAskedQuestion(stage, state.currentQuestionText);
      state.isStreaming = false;
      $("btn-submit-answer").disabled = false;
      $("interview-answer").focus();
      startInterviewTimer(state.recommendedSeconds);
    } catch (err) {
      clearTimeout(timeoutId);
      state.isStreaming = false;
      const msg = err.name === "AbortError" ? "网络等待超时（45 秒）" : err.message;
      bodyEl.textContent = `（出题中断：${msg}） `;
      const retryBtn = document.createElement("button");
      retryBtn.className = "btn btn-outline btn-sm";
      retryBtn.style.marginLeft = "8px";
      retryBtn.textContent = "重新获取本题";
      retryBtn.addEventListener("click", () => {
        if (bubbleWrap && bubbleWrap.parentElement) {
          bubbleWrap.parentElement.removeChild(bubbleWrap);
        }
        requestNextQuestion(stage, followupIndex);
      });
      bodyEl.appendChild(retryBtn);
      $("current-turn-hint").textContent = "连接中断，请点击上方「重新获取本题」继续";
      showToast("出题中断：" + msg, 4000);
    }
  }

  async function submitInterviewAnswer() {
    if (state.isStreaming) return;
    const ans = $("interview-answer").value.trim();
    if (!ans) {
      showToast("请先输入你的回答");
      return;
    }

    stopInterviewTimer();
    const elapsed = state.interviewElapsed;
    const overtime = Math.max(0, elapsed - state.recommendedSeconds);

    state.history.push({
      stage: state.currentStage,
      followup_index: state.currentFollowup,
      question: state.currentQuestionText,
      answer: ans,
      elapsed_seconds: elapsed,
      overtime_seconds: overtime,
    });

    const timeNote = overtime > 0 ? `（超时 ${overtime}s）` : `（用时 ${elapsed}s）`;
    appendChatBubble("candidate", `考生 ${timeNote}`, ans);
    $("interview-answer").value = "";

    // 满 2 个不同问题串后解锁“提前交卷看诊断”
    const distinctStages = new Set(state.history.map((t) => t.stage));
    if (distinctStages.size >= 2) {
      $("btn-early-finish").classList.remove("hidden");
    }

    if (state.isLastQuestion || !state.nextStage) {
      await runParallelDiagnosis();
    } else {
      await requestNextQuestion(state.nextStage, state.nextFollowup);
    }
  }

  // ---------------- Parallel Diagnosis (per thread, render as each arrives) ----------------
  async function runParallelDiagnosis() {
    stopInterviewTimer();
    switchView("diagnosis");
    state.diagnoses = [];
    state.summary = null;
    $("summary-card").classList.add("hidden");
    $("diagnosis-list").textContent = "";

    // 按 stage 分组为问题串
    const grouped = new Map();
    for (const turn of state.history) {
      if (!grouped.has(turn.stage)) grouped.set(turn.stage, []);
      grouped.get(turn.stage).push(turn);
    }
    const entries = Array.from(grouped.entries());
    const total = entries.length;
    let completed = 0;

    $("diag-status-text").textContent = `诊断中（0 / ${total}）...`;

    const promises = entries.map(async ([stage, turns], idx) => {
      if (idx > 0) await new Promise((r) => setTimeout(r, idx * 300));
      const controller = new AbortController();
      const tid = setTimeout(() => controller.abort(), 90000);
      try {
        const res = await fetch("/api/diagnose/thread", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            resume: state.resume,
            ppt_notes: state.ppt_notes,
            private_materials: state.private_materials,
            stage,
            turns,
          }),
        });
        clearTimeout(tid);
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || `HTTP ${res.status}`);
        }
        const diag = await res.json();
        diag.context_turns = extractPrecedingTurns(turns, diag.key_question);
        state.diagnoses.push(diag);
        upsertMistakeFromDiag(diag, {
          resume: state.resume,
          ppt_notes: state.ppt_notes,
          private_materials: state.private_materials,
        });
        completed += 1;
        $("diag-status-text").textContent =
          completed < total
            ? `诊断中（${completed} / ${total}）...`
            : `诊断完成（${total} 项）`;
        renderDiagnosisView();
      } catch (e) {
        clearTimeout(tid);
        completed += 1;
        showToast(`问题串 ${stage} 诊断失败：${e.message}`, 4000);
      }
    });

    await Promise.all(promises);

    if (state.diagnoses.length > 0) {
      const sumCtrl = new AbortController();
      const sumTid = setTimeout(() => sumCtrl.abort(), 35000);
      try {
        const sumRes = await fetch("/api/diagnose/summary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: sumCtrl.signal,
          body: JSON.stringify({ diagnoses: state.diagnoses }),
        });
        clearTimeout(sumTid);
        if (sumRes.ok) {
          state.summary = await sumRes.json();
          if (state.summary.minefield_tags && state.summary.minefield_tags.length > 0) {
            saveMinefields(state.summary.minefield_tags);
          }
          renderSummaryCard();
        }
      } catch (_) {
        clearTimeout(sumTid);
      }
    }
  }

  function renderSummaryCard() {
    if (!state.summary) return;
    $("summary-card").classList.remove("hidden");
    $("summary-overall").textContent = state.summary.overall_comment;
    const tagsEl = $("summary-tags");
    tagsEl.textContent = "";
    state.summary.minefield_tags.forEach((t) => {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = t;
      tagsEl.appendChild(span);
    });
  }

  function renderDiagnosisView() {
    const listEl = $("diagnosis-list");
    listEl.textContent = "";
    renderSummaryCard();

    state.diagnoses.forEach((diag, idx) => {
      const card = document.createElement("div");
      card.className = `diag-card ${diag.verdict === "passed" ? "is-passed" : "is-failed"}`;

      const top = document.createElement("div");
      top.className = "diag-card-top";
      const h3 = document.createElement("h3");
      h3.style.margin = "0";
      h3.textContent = diag.stage_label;
      const badge = document.createElement("span");
      badge.className = `verdict-badge ${diag.verdict === "passed" ? "verdict-passed" : "verdict-failed"}`;
      badge.textContent =
        diag.verdict === "passed"
          ? `✓ 过关 (${diag.passed_count}/${diag.total_count})`
          : `✗ 未过关 (${diag.passed_count}/${diag.total_count})`;
      top.appendChild(h3);
      top.appendChild(badge);
      card.appendChild(top);

      // 导师判词
      const vBox = document.createElement("div");
      vBox.className = "verdict-quote-box";
      const vP = document.createElement("p");
      vP.style.margin = "0";
      vP.textContent = diag.professor_verdict;
      vBox.appendChild(vP);
      card.appendChild(vBox);

      // 关键原题与原答
      const qDiv = document.createElement("div");
      qDiv.style.fontWeight = "600";
      qDiv.style.margin = "12px 0 8px";
      qDiv.textContent = diag.key_question;
      card.appendChild(qDiv);

      const aDiv = document.createElement("div");
      aDiv.className = "answer-display";
      renderTextWithHighlights(aDiv, diag.key_answer, diag.weak_quotes);
      card.appendChild(aDiv);

      // 冻结得分点
      const ul = document.createElement("ul");
      ul.className = "checklist-ul";
      diag.checklist.forEach((c) => {
        ul.appendChild(buildChecklistRow(c.category, c.criterion, c.initial_passed, c.initial_reason));
      });
      card.appendChild(ul);

      // 改写方向
      const rLbl = document.createElement("div");
      rLbl.className = "mini-label";
      rLbl.textContent = "改写思路";
      const rDiv = document.createElement("div");
      rDiv.textContent = diag.rewrite_direction;
      card.appendChild(rLbl);
      card.appendChild(rDiv);

      // 双视角事实核查
      if (
        diag.fact_check &&
        diag.fact_check.has_private_materials &&
        (diag.fact_check.missed_highlights.length || diag.fact_check.potential_exaggerations.length)
      ) {
        const fBox = document.createElement("div");
        fBox.className = "fact-box";
        const fTitle = document.createElement("strong");
        fTitle.textContent = "事实核查";
        fBox.appendChild(fTitle);
        diag.fact_check.missed_highlights.forEach((m) => {
          const p = document.createElement("div");
          p.textContent = `• 遗漏：${m}`;
          fBox.appendChild(p);
        });
        diag.fact_check.potential_exaggerations.forEach((ex) => {
          const p = document.createElement("div");
          p.textContent = `• 出入：${ex}`;
          fBox.appendChild(p);
        });
        card.appendChild(fBox);
      }

      // 进入重答按钮
      const footer = document.createElement("div");
      footer.className = "diag-card-footer";
      const retryBtn = document.createElement("button");
      retryBtn.className = diag.needs_retry ? "btn btn-primary" : "btn btn-secondary";
      retryBtn.textContent = diag.needs_retry ? "重答这题 →" : "再练一遍 →";
      retryBtn.addEventListener("click", () => openReanswerView(idx));
      footer.appendChild(retryBtn);
      card.appendChild(footer);

      listEl.appendChild(card);
    });
  }

  function buildChecklistRow(category, criterion, passed, reason) {
    const li = document.createElement("li");
    li.className = `checklist-li ${passed ? "pass" : "fail"}`;
    const icon = document.createElement("span");
    icon.className = "check-icon";
    icon.textContent = passed ? "✓" : "✗";
    const body = document.createElement("div");
    const title = document.createElement("div");
    title.textContent = `[${category}] ${criterion}`;
    const r = document.createElement("div");
    r.className = "check-reason";
    r.textContent = reason;
    body.appendChild(title);
    body.appendChild(r);
    li.appendChild(icon);
    li.appendChild(body);
    return li;
  }

  // ---------------- Reanswer View (Anti-Gaming + Side-by-Side Red-to-Green) ----------------
  function startReanswerTimer(limitSec = 150) {
    stopReanswerTimer();
    state.reanswerLimit = limitSec;
    state.reanswerElapsed = 0;
    const box = $("reanswer-timer");
    const val = $("reanswer-timer-val");
    box.classList.remove("overtime");
    val.textContent = formatSec(limitSec);

    state.reanswerTimerId = setInterval(() => {
      state.reanswerElapsed += 1;
      const remain = limitSec - state.reanswerElapsed;
      if (remain >= 0) {
        box.classList.remove("overtime");
        val.textContent = formatSec(remain);
      } else {
        box.classList.add("overtime");
        val.textContent = `超时 +${formatSec(Math.abs(remain))}`;
      }
    }, 1000);
  }

  function stopReanswerTimer() {
    if (state.reanswerTimerId) {
      clearInterval(state.reanswerTimerId);
      state.reanswerTimerId = null;
    }
  }

  function openReanswerView(idx) {
    const diag = state.diagnoses[idx];
    if (!diag) return;
    state.activeDiagIndex = idx;
    state.activeReanswerSource = "diagnosis";
    state.activeMistakeId = null;
    populateReanswerView(diag);
  }

  function openMistakeReanswer(mistakeId) {
    const m = state.mistakes.find((x) => x.id === mistakeId);
    if (!m) return;
    state.activeReanswerSource = "mistake";
    state.activeMistakeId = mistakeId;
    populateReanswerView(m);
  }

  function getActiveReanswerTarget() {
    if (state.activeReanswerSource === "mistake" && state.activeMistakeId) {
      const m = state.mistakes.find((x) => x.id === state.activeMistakeId);
      if (m) {
        return {
          diag: m,
          snapshot: m.snapshot || {
            resume: state.resume,
            ppt_notes: state.ppt_notes,
            private_materials: state.private_materials,
          },
        };
      }
    }
    return {
      diag: state.diagnoses[state.activeDiagIndex],
      snapshot: {
        resume: state.resume,
        ppt_notes: state.ppt_notes,
        private_materials: state.private_materials,
      },
    };
  }

  function populateReanswerView(diag) {
    state.usedFullHint = false;

    $("reanswer-stage-title").textContent =
      state.activeReanswerSource === "mistake"
        ? `错题重练 · ${diag.stage_label}`
        : `错题重答 · ${diag.stage_label}`;

    const ctxBox = $("reanswer-context-box");
    ctxBox.textContent = "";
    if (diag.context_turns && diag.context_turns.length > 0) {
      ctxBox.appendChild(buildContextDetailsEl(diag.context_turns, true));
      ctxBox.classList.remove("hidden");
    } else {
      ctxBox.classList.add("hidden");
    }

    $("reanswer-question").textContent = diag.key_question;

    // 左栏：第 1 遍
    const bBadge = $("before-badge");
    bBadge.className = `verdict-badge ${diag.verdict === "passed" ? "verdict-passed" : "verdict-failed"}`;
    bBadge.textContent =
      diag.verdict === "passed"
        ? `✓ 过关 (${diag.passed_count}/${diag.total_count})`
        : `✗ 未过关 (${diag.passed_count}/${diag.total_count})`;
    $("before-professor-verdict").textContent = diag.professor_verdict;
    renderTextWithHighlights($("before-answer-box"), diag.key_answer, diag.weak_quotes);

    const beforeUl = $("before-checklist");
    beforeUl.textContent = "";
    diag.checklist.forEach((c) => {
      beforeUl.appendChild(buildChecklistRow(c.category, c.criterion, c.initial_passed, c.initial_reason));
    });

    // 右栏：默认仅类别提示
    const catBox = $("reanswer-category-tags");
    catBox.textContent = "";
    const fullHints = $("reanswer-full-hints");
    fullHints.textContent = "";
    fullHints.classList.add("hidden");
    $("btn-reveal-hint").classList.remove("hidden");

    diag.checklist.forEach((c) => {
      const tag = document.createElement("span");
      tag.className = "tag-cat";
      tag.textContent = c.category;
      catBox.appendChild(tag);

      const li = document.createElement("li");
      li.textContent = `[${c.category}] ${c.criterion}`;
      fullHints.appendChild(li);
    });

    $("reanswer-input").value = "";
    $("reanswer-result-box").classList.add("hidden");
    const aBadge = $("after-badge");
    aBadge.className = "verdict-badge verdict-pending";
    aBadge.textContent = "待重答";

    switchView("reanswer");
    startReanswerTimer(150);
  }

  async function submitReanswer() {
    const { diag, snapshot } = getActiveReanswerTarget();
    if (!diag) return;
    const text = $("reanswer-input").value.trim();
    if (text.length < 5) {
      showToast("请先输入你的重答内容");
      return;
    }

    stopReanswerTimer();
    const overtime = Math.max(0, state.reanswerElapsed - state.reanswerLimit);
    const btn = $("btn-submit-reanswer");
    const loadingBar = $("reanswer-loading-bar");
    const loadingText = $("reanswer-loading-text");
    const aBadge = $("after-badge");
    btn.disabled = true;
    btn.textContent = "独立盲评中...";
    aBadge.className = "verdict-badge verdict-pending";
    aBadge.textContent = "独立盲评中...";
    $("reanswer-result-box").classList.add("hidden");
    let waitSec = 0;
    if (loadingBar && loadingText) {
      loadingText.textContent = "独立盲评中（已用时 0s），正在逐条核验冻结得分点与事实锚点...";
      loadingBar.classList.remove("hidden");
    }
    const waitTimer = setInterval(() => {
      waitSec += 1;
      if (loadingText) {
        loadingText.textContent = `独立盲评中（已用时 ${waitSec}s），正在逐条核验冻结得分点与事实锚点...`;
      }
    }, 1000);

    try {
      const res = await fetch("/api/reanswer/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          resume: snapshot.resume,
          ppt_notes: snapshot.ppt_notes || "",
          private_materials: snapshot.private_materials || "",
          stage: diag.stage,
          key_question: diag.key_question,
          frozen_checklist: diag.checklist.map((c) => ({
            id: c.id,
            category: c.category,
            criterion: c.criterion,
          })),
          reanswer_text: text,
          used_full_hint: state.usedFullHint,
          overtime_seconds: overtime,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const graded = await res.json();
      updateMistakeAfterGrade(diag.stage, diag.key_question, text, graded);
      renderReanswerResult(diag, graded);
      if (graded.verdict === "passed") {
        showToast("已通过！错题本已自动标记为已攻克");
      }
    } catch (e) {
      aBadge.className = "verdict-badge verdict-failed";
      aBadge.textContent = "盲评中断，请重试";
      showToast("盲评失败：" + e.message, 4000);
    } finally {
      clearInterval(waitTimer);
      if (loadingBar) loadingBar.classList.add("hidden");
      btn.disabled = false;
      $("btn-submit-reanswer").textContent = "提交验收";
    }
  }

  function renderReanswerResult(diag, graded) {
    const aBadge = $("after-badge");
    if (graded.verdict === "passed") {
      aBadge.className = "verdict-badge verdict-passed";
      aBadge.textContent = `✓ 过关 (${graded.passed_count}/${graded.total_count})`;
    } else if (graded.verdict === "barely_passed") {
      aBadge.className = "verdict-badge verdict-barely";
      aBadge.textContent = `△ 勉强过关 (${graded.passed_count}/${graded.total_count} · 已看完整提示)`;
    } else {
      aBadge.className = "verdict-badge verdict-failed";
      aBadge.textContent = `✗ 未过关 (${graded.passed_count}/${graded.total_count})`;
    }

    const warnEl = $("reanswer-fact-warning");
    if (graded.fact_integrity_warning) {
      warnEl.textContent = `⚠ 事实核查警告（已一票否决）：${graded.fact_integrity_warning}`;
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    $("reanswer-brief-comment").textContent = graded.brief_comment;

    const ul = $("after-checklist");
    ul.textContent = "";
    const metaMap = new Map(diag.checklist.map((c) => [c.id, c]));
    graded.items.forEach((item) => {
      const orig = metaMap.get(item.id) || { category: item.id, criterion: "" };
      ul.appendChild(buildChecklistRow(orig.category, orig.criterion, item.passed, item.reason));
    });

    $("reanswer-result-box").classList.remove("hidden");
  }

  // ---------------- Init & Events ----------------
  function init() {
    loadMinefields();
    loadMistakes();
    bindSegGroup("cfg-peer", "peer_match");
    bindSegGroup("cfg-pressure", "pressure_mode");
    bindSegGroup("cfg-english", "english_mode");

    $("btn-home").addEventListener("click", () => switchView("setup"));
    $("btn-back-setup").addEventListener("click", () => switchView("setup"));
    $("btn-back-diagnosis").addEventListener("click", () => {
      if (state.activeReanswerSource === "mistake") {
        switchView("mistakes");
      } else {
        switchView("diagnosis");
      }
    });

    $("btn-open-mistakes").addEventListener("click", () => switchView("mistakes"));
    $("btn-mistakes-back").addEventListener("click", () => switchView("setup"));
    $("btn-clear-mistakes").addEventListener("click", () => {
      state.mistakes = [];
      saveMistakes();
      renderMistakesView();
      showToast("已清空错题本");
    });

    const filterGroup = $("mistake-filter-group");
    if (filterGroup) {
      filterGroup.querySelectorAll(".seg-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          filterGroup.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          state.mistakeFilter = btn.dataset.filter;
          renderMistakesView();
        });
      });
    }

    document.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyPreset(btn.dataset.preset, false));
    });

    $("file-resume").addEventListener("change", () =>
      handleFileUpload("file-resume", "input-resume", "resume")
    );
    $("file-ppt").addEventListener("change", () =>
      handleFileUpload("file-ppt", "input-ppt", "ppt")
    );
    $("file-private").addEventListener("change", () =>
      handleFileUpload("file-private", "input-private", "private")
    );

    fillSampleResume(true);
    $("btn-quick-demo").addEventListener("click", loadQuickDemo);
    $("btn-start-interview").addEventListener("click", startInterview);
    $("btn-submit-answer").addEventListener("click", submitInterviewAnswer);
    $("btn-early-finish").addEventListener("click", runParallelDiagnosis);

    $("btn-toggle-guided").addEventListener("click", () => {
      state.config.pressure_mode =
        state.config.pressure_mode === "strict" ? "guided" : "strict";
      updateGuidedButtonText();
      showToast(
        state.config.pressure_mode === "guided"
          ? "已切换为「温和引导档」，下一题生效"
          : "已切回「严厉真实压力档」，下一题生效"
      );
    });

    $("interview-answer").addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        submitInterviewAnswer();
      }
    });

    $("btn-clear-minefield").addEventListener("click", () => {
      saveMinefields([]);
      showToast("已清除待复查薄弱点");
    });

    $("btn-review-minefields").addEventListener("click", () => {
      if (state.summary && state.summary.minefield_tags) {
        saveMinefields(state.summary.minefield_tags);
      }
      $("input-resume").value = state.resume;
      $("input-ppt").value = state.ppt_notes;
      $("input-private").value = state.private_materials;
      switchView("setup");
      showToast("已将本场薄弱点带入配置页，点击开始即可定向复查");
    });

    $("btn-reveal-hint").addEventListener("click", () => {
      state.usedFullHint = true;
      $("reanswer-full-hints").classList.remove("hidden");
      $("btn-reveal-hint").classList.add("hidden");
      showToast("已显示完整得分点，本题通过后最高评为「勉强过关」");
    });

    // 禁止在重答框粘贴（防刷绿）
    $("reanswer-input").addEventListener("paste", (e) => {
      e.preventDefault();
      showToast("重答框禁止粘贴，请用自己的话重新组织作答");
    });

    $("btn-submit-reanswer").addEventListener("click", submitReanswer);
    $("btn-voice-interview").addEventListener("click", () =>
      toggleVoiceRecording("btn-voice-interview", "interview-answer")
    );
    $("btn-voice-reanswer").addEventListener("click", () =>
      toggleVoiceRecording("btn-voice-reanswer", "reanswer-input")
    );
  }

  init();
})();
