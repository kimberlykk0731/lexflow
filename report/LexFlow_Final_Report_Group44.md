<div class="titleblock">
  <hr class="rule-thick">
  <h1 class="title">LexFlow: A Stateful Multi-Agent System for Evidence-Grounded Legal Research</h1>
  <hr class="rule-thin">
  <div class="authors">
    <div class="author"><div class="name">Wang Yunuo</div><div class="id">3036793691</div><div class="email">u3679369@connect.hku.hk</div></div>
    <div class="author"><div class="name">Kong Ziyan</div><div class="id">3036790596</div><div class="email">u3679059@connect.hku.hk</div></div>
    <div class="author"><div class="name">Zhong Haoxiang</div><div class="id">3036790182</div><div class="email">u3679018@connect.hku.hk</div></div>
    <div class="author"><div class="name">Wang Xuanyu</div><div class="id">3036837148</div><div class="email">u3683714@connect.hku.hk</div></div>
    <div class="author"><div class="name">Cui Lanyue</div><div class="id">3036807600</div><div class="email">u3680760@connect.hku.hk</div></div>
  </div>
  <div class="course">COMP7607 Natural Language Processing Final Project Report, Group 44</div>
  <div class="date">15 December 2026</div>
</div>

## Abstract

Legal consultation rarely starts with a complete case. A client says that the company fired them, but omits the dismissal date, whether the employee handbook was publicised, and whether the union was notified; each answer can move the conclusion between a 2N unlawful-dismissal claim, a lawful no-compensation dismissal, and a claim already barred by the one-year arbitration limitation period. LexFlow is a stateful multi-agent system for this setting. Six role-specialised agents — router, intake, gate, research, verifier, and memo — share one typed turn state and a versioned case record. A deterministic supervisor sequences them and records every stage in an auditable trace. The language model is deliberately confined to fact extraction, optional routing hints, question phrasing, and plain-language explanation; the legal structure, citations, and arithmetic remain symbolic and checkable. The gate traverses a claim → element → fact → proof tree, suppresses branches whose conditions are not met, and ranks the next one or two questions by how many distinct outcomes they can distinguish. The research agent retrieves the statute version valid on the case date, composes multiple claims, and computes compensation with executable rules. The verifier checks source existence, temporal validity, quote match, number consistency, and fact freshness, with a bounded repair loop. Facts are versioned: a correction invalidates only dependent cache entries and recomputes the conclusion instead of reusing the old one.

On a 26-case labour benchmark, the model-free ablation isolates the gate — coverage 6.6% → 65.5%, formula agreement 4.4% → 71.1% on the 15 formula-computable cases (paired +0.54 [0.47, 0.60] and +0.67 [0.42, 0.89]). All 20 injected citation and fact defects are detected. An earlier model-backed run (26 cases, three expression variants, November 2026) reached 99.3% coverage but predates the current pipeline; a three-variant replication on source commit `13154cf` reaches 98.0% coverage and 97.8% formula agreement under `full` (Table 6). With a shared eight-question budget over the same 26 cases, LexFlow elicits 90.96% of answerable critical facts (Coverage@8) versus 78.23% for DeepSeek and 77.45% for DeepSeek with statute retrieval; disabling VOI changes coverage by 0.16 points. On an adapted DLawBench slice of 30 cases (only 2 labour cases), a nine-question checklist raises fact coverage from 0.016 to 0.687, and provenance/verification add +0.009 [0, 0.021] beyond it. Every number comes from a repository artifact or command except the author-reported κ = 0.96, whose raw sheets are not in the repository.

## 1. Users, requirements, and proposal continuity

LexFlow is built for workers, union advisers, and legal-aid volunteers who need to understand a labour dispute before they decide whether to negotiate, complain, or file for arbitration. Their first message is usually unstructured and incomplete: "the company fired me for serious misconduct, how much can I get?" A useful system must first decide whether that question is answerable. The answer depends on the dismissal date, the basis for dismissal, whether the rule was publicised, whether the union was notified, the employee's tenure and wage, and the procedural history. A system that answers the first message with a confident number is not helping; it is guessing at the missing facts.

The project therefore treats the consultation as a sequence of explicit decisions: which claim is at stake, which elements are required, which facts are missing, which question should be asked next, which version of the law applies, what can be concluded now, and what must remain an information gap. The delivered application supports twelve labour claims — dismissal, wages, overtime, double pay, work injury, social insurance, annual leave, non-compete, maternity, dispatch, contract, and procedure. Each claim has its own element tree, calculators, and evidence checklist. This report evaluates that labour-law scope.

<p class="caption">Table 1: Requirements, delivered mechanisms, and the evidence used to check them.</p>

| Requirement | Delivered mechanism | Evidence |
|---|---|---|
| R1 Ask before answering when critical facts are missing | Element gate with conditional branches, VOI-ranked questions, per-turn question budget | Coverage 6.6% → 65.5%; 8.96 questions per session |
| R2 Every conclusion traceable to a fact and a source | Claim → element → fact → proof chain, versioned statute citations, mechanical verifier | 100% support on the demo memo; 20/20 injected defects detected |
| R3 A correction changes the conclusion, not only a sentence | Versioned facts, supersession chain, dependency-aware cache invalidation, recomputation | Correction demo: 150,000 → 120,000 yuan; revision success 41.7% → 75.0% (12 cases), unaffected facts preserved 1/1 |
| R4 Several claims can be active in one consultation | Multi-label router, merged analyses, per-claim calculators | 12 claims covered by the evaluation suite; 8 multi-claim cases |
| R5 A worker can leave with usable artefacts | Memo plus seven editable document types, DOCX/PDF export, bilingual presentation | Demo and Streamlit workflow checked end to end |

The proposal continuity is straightforward. The first iteration established the ask-first loop with two flat schemas and one active cause of action. The second iteration generalizes it: an explicit router that can say "clarify" or "out of scope", a twelve-claim element tree with conditional branches, and a versioned case record. The scope of this report is Chinese labour law. That focus lets the project specify the legal structure, test the gate, and verify citations against a finite corpus; other domains are a schema and corpus extension rather than a redesign.

**Contributions.** LexFlow makes five contributions: (1) a stateful six-agent pipeline with typed stage contracts and a shared turn state; (2) an element-gated question policy that combines a claim → element → fact → proof tree with value-of-information ranking; (3) versioned truth maintenance that recomputes a conclusion when a fact is corrected instead of reusing the old one; (4) temporal statute retrieval and a mechanical verifier with bounded repair; and (5) a reproducible benchmark, a shared-budget question-policy study, and a public-benchmark transfer study. Each contribution is implemented, testable, and visible in the demo.

### 1.1 Relation to existing work

Existing legal benchmarks measure knowledge, retrieval, or consultation quality rather than the gate-and-revise loop. CLC-UKET is a UK employment-tribunal outcome-prediction dataset with about 19,090 cases [11]. LeCoDe collects 3,696 real multi-turn consultations and shows that strong models elicit only a fraction of annotated key facts before advising [1]; DLawBench adds client beliefs, four personas, and consultation-grounded rubrics [2]; LexRAG evaluates multi-turn retrieval of legal articles [7]. These are close in setting, but none is labour-specific and centred on correcting a fact mid-consultation.

Hallucination and verification work motivates mechanical checks: LexAgentHallu profiles hallucinations along agent trajectories [3], and Harvey's Legal Agent Benchmark and its independent reimplementation add hallucination checks and a judge panel [6, 9]. LegalSearch-R1 studies temporal bias in legal-agent search [4]; LegalAgentBench [8] provides Chinese legal-agent tasks and tools, while LegalWorld [5] models civil litigation as a state chain. We share their tool/state orientation but evaluate a narrower consultation protocol; the statute corpus is derived from LawRefBook [10].

## 2. System design: a stateful multi-agent pipeline

### 2.1 Six agents and one shared state

LexFlow is a multi-agent system in the engineering sense: six role-specialised agents, each with a narrow responsibility, a typed input/output contract, and a shared case state. The agents are not free-roaming chat personalities. A deterministic supervisor runs them in a fixed order — route → intake → gate → research → verify → memo — and stops early when an agent decides that the turn should ask, clarify, explain, or fail. Each stage returns a `StageResult(action, reply, payload, error)`, where `action` is one of `proceed | asked | answered | clarify | out_of_scope | explained | error`. The shared `TurnContext` carries the session, turn, request id, text, case state, trace, budgets, extracted facts, frontier, analysis, verification, and metrics. This is the "stateful" part of the title: an agent does not reconstruct the case from a prompt; it reads and writes the same versioned object, and the supervisor records what changed. Research and verify make no LLM calls, and memo rendering is deterministic apart from an optional plain-language note; the model is used only for optional routing hints, fact extraction, question phrasing, and that note. The term agent here denotes a role-specialised stage with a typed contract, not an autonomous chat actor.

The multi-agent decomposition buys three things that a single prompt does not. First, **failure isolation**: an extraction failure degrades to a rule-based intake, not to a lost consultation; an error in one stage is classified (`route_error`, `extract_error`, `gate_error`, `tool_error`, `verify_error`, `memo_error`) and the turn ends with a structured message. Second, **attribution**: every stage writes `{stage, action, elapsed_ms, request_id, keys}` to the trace, so an evaluation can say where a turn spent time or where a question came from. Third, **budgeted autonomy**: the supervisor enforces per-turn ceilings — 14 questions, 14 model calls, 40 tool calls, and one repair pass — and stops cleanly instead of looping. The LLM never has the authority to change a legal conclusion or an amount; it can only propose facts and wording, and the symbolic layer decides what those facts imply.

<p class="caption">Table 2: The six agents, their responsibilities, and their use of the language model.</p>

| Agent | Responsibility | State written | LLM use |
|---|---|---|---|
| Router | Matter and claim scope; multi-label claims; clarify/out-of-scope | `matter`, `claims`, `route` | Optional disambiguation |
| Intake | Fact extraction, document intake, conflicts, revisions | `facts`, `history`, `revision` | Extraction (JSON schema + enum validation) |
| Gate | Element traversal, coverage, VOI ranking, next questions | `coverage`, `frontier`, `asked`, `voi` | Question phrasing only |
| Research | Tool calls, temporal retrieval, rule analysis, RAG notes | `analysis`, `research` | None (symbolic) |
| Verify | Citation, version, quote, number, and freshness checks | `verification` | None |
| Memo | Memo, answer summary, document drafts | `memo`, `reply` | Optional plain-language note |

### 2.2 Route and intake

The router turns a free-text message into a matter, a set of claims, and an action. It can return `clarify` when the matter is ambiguous, `out_of_scope` when the request is outside the supported domains, and `switch` when the user changes the subject. Labour consultations are multi-label: a dismissal case can also raise unpaid wages and overtime, and the merged analysis keeps each claim's own findings. The router is intentionally conservative; when the model is unavailable, alias and keyword scores produce the same typed route, and an unknown domain is never forced into a default claim.

Intake converts the message into facts. With a model, the extractor receives a JSON schema of the active claims' fields, their labels, types, enum options, and criticality, and returns only facts that the user actually stated. Every enum is validated against the schema; an unrecognised value is dropped and recorded as `normalization_rejected`, rather than silently coerced to the last option. Without a model, a deterministic rule extractor covers dates, money, dismissal reasons, rule publicity, union notice, overtime, contracts, social insurance, annual leave, non-compete, and work injury. The rule path is the fallback that keeps the demo and the regression matrix runnable without credentials.

Intake also handles **documents**. A pasted contract or notice is read with the same extractor, but its facts carry the `documentary` status. If a document value conflicts with a user statement, the conflict is recorded, the documentary value is kept, and the memo names the conflict rather than choosing silently. Dates known only to the month are marked with `month` precision, so the gate can ask for the day without pretending that "2024-01-01" is a confirmed date. Every accepted fact increments the case revision and is appended to a supersession chain; the old value remains inspectable as history.

### 2.3 Gate: the element tree and value of information

The gate is where the "ask before you answer" behaviour lives. Each claim is represented as an element tree: a claim has elements, an element has critical facts and proof items, and an element can carry a `requires` condition that switches a whole branch off. For example, when the user says "I resigned", the unlawful-dismissal branch (handbook publicity, union notice, 2N) is not asked; the gate moves to the Article 38 constructive-dismissal branch and the N calculation. A fact can be `critical` unconditionally, or critical only when another fact has a particular value. This is what keeps the questionnaire from being a fixed list.

For the remaining frontier, the gate ranks questions with a lightweight value-of-information heuristic. It enumerates plausible answers to a candidate question — enum options, a few wage bands, a few date bands — substitutes each answer into the **deterministic rule layer**, and counts how many distinct outcome signatures result (for example, unlawful/lawful, 2N/N/0, limitation expired/not expired). A question that cannot change the outcome is down-weighted; a question that separates two outcomes is preferred. A must-ask set protects procedurally important facts (dismissal date, wage, arbitration history, deadline awareness) even when the money signature is stable. The gate asks at most two questions per turn, and a fact is asked at most twice; if the user says "I don't know", the fact becomes an explicit unknown and the memo keeps it as a gap. The UI also exposes the VOI table, so the user can see why a question was chosen.

### 2.4 Research: tools, temporal retrieval, and arithmetic

The research agent is a tool-using agent over a typed registry. Eight tools are registered with required and optional arguments: `search_statute`, `get_article`, `check_limitation`, `compute_compensation`, `analyse`, `analyse_many`, `read_document`, and `statute_versions`. The registry validates names and arguments before execution, raises structured `ToolError`s, and records cache hits and misses. The agent calls `analyse_many` for the active claims, then uses `search_statute` to check whether the cited articles would be retrieved for the issues the analysis raises, and `get_article` to attach the cited texts.

Two retrieval layers support the analysis. The statute corpus contains 1,810 articles from 26 instruments [10]; each article stores its law id, article number, citation, text, source URL, and `valid_from` / `valid_to`. Retrieval is dependency-free BM25 over Chinese character bigrams plus Latin word tokens, filtered by the case date, so an article that was not in force on the dismissal date cannot be cited as current. The practice-note layer contains 16 court and human-resources notes split into 93 chunks; BM25 retrieves chunks by the claim and the identified issues, filters by topic, applies a relative score cutoff, and returns the publisher, date, source URL, and score. The memo shows the matched passages as "practice notes", not as statutes, so the two authority levels stay distinct.

The arithmetic is symbolic and covered by unit tests: compensation 0/N/N+1/2N with work-year rounding, overtime at 150/200/300%, double pay capped at eleven months, annual-leave commutation, non-compete compensation, and work-injury subsidies. The calculators return a formula, a base, a multiplier, and assumptions; the memo and the document generators consume the same result. This is the evidence-grounding claim in practice: the number in the memo is the number the rule layer computed, and the verifier checks that the sentence agrees with it.

### 2.5 Verify and bounded repair

The verifier is deliberately mechanical: it checks the properties that can be checked without a legal judgment. For each finding it asks whether the cited article exists in the corpus, whether it was in force on the analysis date, whether a quoted sentence occurs in the article, whether the conclusion's amount equals the calculator's result, and whether any fact the conclusion depends on has been superseded. Defects carry a code (`UNKNOWN_SOURCE`, `VERSION_NOT_IN_FORCE`, `QUOTE_MISMATCH`, `SUPERSEDED_FACT`, `UNVERIFIED_NUMBER`) and a claim id. A bounded repair pass can swap a citation to the version valid on the case date, drop an unknown source, or remove a quote that does not match; it then re-verifies, at most once. The verifier checks five mechanical properties on every answer — source existence, temporal validity, quote fidelity, arithmetic consistency, and fact freshness — and records defects. It does not block the memorandum; unresolved defects remain visible, and repair is limited to the citation-level fixes above.

### 2.6 Memo and worker-facing artefacts

The memo is organised around the element chain, not around a generic chat summary. It states the claim, the case date, the fact revision, and the coverage; then the conclusion, the chain of elements and facts, the fact table with status and source, the issue analysis with risk levels and citations, the calculations, the practice notes, the gaps and assumptions, the evidence checklist, and a citation table with validity periods. The reply in the chat is a short summary; the memo is the durable artefact.

From the same analysis, the system renders seven document types: a legal opinion, a labour-arbitration application, an evidence list, a demand letter, a forced-resignation notice, an arbitration-versus-litigation comparison, and an arbitration filing checklist. All are drafts with explicit blanks for identity details; the system does not invent a party name, a case number, or a court. The Streamlit workspace adds a document editor with draft persistence, missing-field detection, copy-to-clipboard, and DOCX/PDF export. An optional English presentation layer translates display text only, protecting numbers and URLs and never mutating the case facts.

### 2.7 State, memory, and trace

State lives in SQLite. A session stores the case payload, an append-only fact log, the turn history, the trace of each turn, the session date, request backups for retry, and document drafts. Writes are serialised per session and different sessions can run in parallel; a session-scoped lock prevents two turns of the same case from interleaving. Each request can carry a `request_id`; a repeat request returns the stored result instead of writing new facts or turns. The tool cache is keyed by session, corpus version, tool arguments, and the values of the facts the tool depends on. When a fact changes, only cache entries that depend on it are invalidated, and the next analysis is recomputed from the new revision. This is a small incremental-truth-maintenance layer, and it is what makes "correction, not repetition" a system property rather than a UI promise.

<figure>
<img src="figures/architecture_agents.png" alt="LexFlow architecture">
<figcaption>Figure 1: The six-agent pipeline. The router and intake agent produce claims and versioned facts; the gate decides whether to ask or proceed; research uses eight typed tools and two retrieval layers; verify and bounded repair check citations, versions, quotes, numbers, and freshness; memo renders the answer and documents. All agents share the TurnContext and the SQLite case record.</figcaption>
</figure>

## 3. Task traces and reliability

The evaluation is not only a table; it is a set of recorded tasks whose decisions can be replayed. Table 3 lists three representative traces and the code paths that implement them.

<p class="caption">Table 3: Recorded tasks, observed decisions, and implementation points. Paths are relative to `src/lexflow/`.</p>

| Task | Observation and outcome | Code |
|---|---|---|
| Dismissal consultation with a correction | Six turns: the user describes a serious-misconduct dismissal, answers the handbook, union, tenure, and evidence questions, and then corrects the start date from May 2021 to 1 August 2022. The case is answered with an unlawful-dismissal finding; the estimated 2N amount moves from 150,000 to 120,000 yuan; the fact revision moves from v13 to v14; only the dependent analysis cache entry is invalidated. The UI shows the correction, the delta, and the changed field. | `agent.py`, `memory.py`, `rules.py`, `app/streamlit_app.py` |
| Out-of-scope request | "I want a divorce; who gets the child?" is routed to `out_of_scope` with a short explanation and no labour questionnaire. A vague request that cannot be classified is routed to `clarify` instead of being forced into a default claim. | `router.py`, `agent.py` |
| Idempotent retry | Replaying the same `request_id` returns the stored trace; no duplicate fact log row, turn, or trace is written. A retry after a failed request rewinds the case to the pre-request backup and re-runs it. | `memory.py`, `agent.py` |

The first trace is the project's thesis in miniature. A correction is not treated as a new sentence to apologise for; it creates a new fact revision, marks the old fact as superseded, invalidates the cache entries whose dependencies include that fact, recomputes the limitation and the compensation, and re-runs the verifier. The UI card "impact of the latest correction" compares the last two answered turns and shows the amount, the coverage, the revision, and the corrected fields. The second and third traces are reliability properties that are easy to overlook in a demo: refusing an unrelated request is a feature, and replaying a request must not corrupt the case.

A document conflict follows the same pattern. If the user says the monthly wage is 15,000 yuan and a pasted contract says 12,000, intake records a conflict, keeps the documentary value, and the memo lists the conflict with both values. The user can then correct the fact; the conflict is not silently resolved in either direction.

## 4. Evaluation of the frozen application

### 4.1 Protocol and conditions

We built a 38-case suite from legal seeds and templates: 12 development cases and 26 evaluation cases. The 26-case set is a fixed regression set, reported here; it is not a held-out sample. The cases cover all twelve labour claims, with tags for ordinary, correction, challenge, multi-claim, unavailable-fact, and branch-boundary scenarios. Each case has a hidden fact sheet and a scripted client that answers only the keys the agent asks for, says "I don't know" otherwise, and injects a correction after the first memo where the protocol calls for one.

Four conditions are compared: `answer_first` (no gate, no verify), `gate_only` (gate, no verify or repair), `full_no_repair` (gate and verify, no repair), and `full` (gate, verify, and repair). The matrix is 26 cases × 4 conditions = 104 sessions at one expression variant. The model-free mode is exactly reproducible without credentials; the model-backed run is reported separately in Section 4.3. Every metric is computed by code from the stored traces. Proportions use case-clustered bootstrap 95% confidence intervals; the metrics are critical-fact coverage (the share of critical facts actually obtained), independent formula agreement (the memo amount equals an independent reference calculator), verification defects per session, question count, completion rate, and revision success.

### 4.2 Main ablation

<p class="caption">Table 4: Main ablation (26 cases, model-free, one expression variant; formula agreement uses the 15 cases with a computable formula). Higher coverage and formula agreement are better; lower defect count is better.</p>

| Condition | Sessions | Completion | Opening coverage | Final coverage | Formula agreement | Defects / session | Questions |
|---|---:|---:|---:|---:|---:|---:|---:|
| `answer_first` | 26 | 100.0% | 6.6% | 11.8% | 4.4% | 0.96 | 0.00 |
| `gate_only` | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |
| `full_no_repair` | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |
| `full` | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |

The headline result on this regression set is the gate. Opening coverage is 6.6% because a first message rarely contains the deciding facts; after gating, coverage is 65.5% and independent formula agreement is 71.1% on the 15 computable cases. The paired differences are +0.54 [0.47, 0.60] for coverage, +0.67 [0.42, 0.89] for formula agreement, and +8.96 [7.85, 10.19] questions; verification defects fall by 0.68 [-1.12, -0.28] per session. These intervals exclude zero on this regression set, so the gate effect is larger than case-level sampling noise here; the 26 cases are authored, not held out. Because the rule layer, case templates, and reference formulas were authored by the same team, high formula agreement is a consistency check rather than independent legal validation. Revision success rises from 41.7% to 75.0% over the 12 correction cases; the unaffected-fact check applies to one case and preserves it (1/1). In the model-free run the deterministic extractor records `extract_error` in 24 of 26 sessions, so the 65.5% coverage is bounded by rule extraction as well as by the gate; the model-backed run is reported separately for that reason.

<p class="caption">Table 5: Selected paired differences against `answer_first` (case-cluster bootstrap 95% CI).</p>

| Comparison | Metric | Mean difference | 95% CI |
|---|---|---:|---|
| `full` − `answer_first` | Critical-fact coverage | +0.54 | [0.47, 0.60] |
| `full` − `answer_first` | Independent formula agreement | +0.67 | [0.42, 0.89] |
| `full` − `answer_first` | Questions per session | +8.96 | [7.85, 10.19] |
| `full` − `answer_first` | Verification defects per session | −0.68 | [−1.12, −0.28] |
| `full` − `full_no_repair` | Verification defects per session | 0.00 | [0.00, 0.00] |

`full` and `gate_only` coincide on clean inputs because there is no injected defect to repair. The injection suite in Section 4.4 isolates verify/repair, and the main table isolates the gate.

### 4.3 Model-backed evaluation

The model-free matrix isolates the gate. On source commit `13154cf` (clean tree), a model-backed run with `deepseek-flash` uses the same 26 cases and four conditions, three expression variants (78 sessions per condition), and 100% completion. Table 6 reports the run.

<p class="caption">Table 6: Model-backed evaluation (26 cases × 3 expression variants, 78 sessions per condition, `deepseek-flash`; source commit `13154cf`, clean tree).</p>

| Condition | Sessions | Completion | Fact coverage | Formula agreement | Questions |
|---|---:|---:|---:|---:|---:|
| `answer_first` | 78 | 100.0% | 12.4% | 4.4% | 0.00 |
| `gate_only` | 78 | 100.0% | 97.1% | 95.6% | 7.82 |
| `full` | 78 | 100.0% | 98.0% | 97.8% | 7.92 |
| `full_no_repair` | 78 | 100.0% | 98.2% | 97.8% | 7.94 |

The model-backed run reaches 98.0% coverage and 97.8% formula agreement under `full`, and 97.1%/95.6% under `gate_only`; the `full` − `gate_only` difference is +0.01 coverage (95% CI [0.000, 0.029]) and +0.02 formula agreement ([0.000, 0.067]), so the two conditions are not clearly separated. An earlier pre-refactor run (2026-11-27, `full_no_voi` condition) reported 99.3% coverage and 100% formula agreement; it is retained as a historical comparison, not the current result. The run's failure taxonomy still records residual extraction failures (6/78 sessions under `full`), which is the next target.

### 4.4 Verification injection

The injection experiment takes four cases and five defect classes and injects each defect into a valid analysis, running one arm with bounded repair and one arm without. Each cell is four probes, so 20 injected defects in total. Table 7 reports detection and the residual defect count.

<p class="caption">Table 7: Injection experiment (4 cases × 5 defect classes; `full` vs `full_no_repair`). Detection is 4/4 for every class.</p>

| Defect | Detected | Target removed (`full`) | Residual (`full`) | Residual (`no repair`) |
|---|---:|---:|---:|---:|
| `UNKNOWN_SOURCE` | 4/4 | 4/4 | 1.0 | 1.0 |
| `VERSION_NOT_IN_FORCE` | 4/4 | 0/4 | 1.0 | 1.0 |
| `QUOTE_MISMATCH` | 4/4 | 4/4 | 0.0 | 1.0 |
| `SUPERSEDED_FACT` | 4/4 | 0/4 | 1.0 | 1.0 |
| `UNVERIFIED_NUMBER` | 4/4 | 0/4 | 1.0 | 1.0 |

The verifier detects all 20 probes. Repair removes unknown sources and mismatched quotes. Version, freshness, and number mismatches are escalated for recomputation and reported rather than silently rewritten, which keeps the repair loop from changing a legal conclusion: repair is a citation-hygiene layer, and recomputation is the legal layer.

### 4.5 External evaluation

To probe transfer beyond the authored cases, we adapt DLawBench [2], a public multi-turn Chinese legal consultation benchmark, with 30 Chinese cases, ten turns, and the P_WD persona. This is an adapted simulation, not an official leaderboard entry: the lawyer is a fixed-domain checklist rather than LexFlow's element-schema gate, and the client and judge are deterministic offline stand-ins. Only 2 of the 30 cases are labour disputes.

Four policies are compared: `answer_first` (no questions), `gate_only` (a fixed six-question domain checklist), `checklist_9` (a fixed nine-question checklist without provenance or verification), and `full` (the nine-question checklist plus provenance and verification).

<p class="caption">Table 8: Adapted DLawBench simulation (30 Chinese cases, 10 turns, P_WD persona; 2 labour cases; deterministic offline client and judge).</p>

| Policy | n | Fact coverage | Elicitation | Resolution |
|---|---:|---:|---:|---:|
| `answer_first` | 30 | 0.016 | 0.008 | 0.152 |
| `gate_only` | 30 | 0.628 | 0.422 | 0.493 |
| `checklist_9` | 30 | 0.687 | 0.457 | 0.526 |
| `full` | 30 | 0.696 | 0.462 | 0.538 |

The six-question checklist raises fact coverage from 0.016 to 0.628 and resolution from 0.152 to 0.493. Adding three more questions (`checklist_9`) raises coverage to 0.687 and resolution to 0.526. The provenance and verification steps in `full` add only 0.009 coverage (95% CI [0.000, 0.021]) and 0.012 resolution (95% CI [0.003, 0.024]) over `checklist_9`. This adapted run therefore isolates most of the gain in asking more questions, not in provenance or verification; with 2 labour cases it is a transfer probe, not a labour-specific result.

### 4.6 Reliability and quality checks

The repository ships 175 unit and integration tests. `make check` runs the test suite, validates all 38 cases, and runs the verifier injection bench. `make eval` regenerates the 104-session matrix and its manifest. A freeze/snapshot check compares the before/after behaviour of the refactor and reports 0 changes and 0 regressions. The GitHub Actions workflow runs `make check` and `make eval` on Python 3.11 and 3.12 with no API key and no network, which is also a check that the deterministic path is the default.

A three-reviewer blind evaluation covers ten memos per reviewer, two overlapping memos per pair, and five binary items (traceable conclusion, facts versus assumptions, gap honesty, version and limitation, readability). The authors report Cohen's κ = 0.96 on 30 paired judgements. The raw rating sheets are not in the repository, so the value is recorded as author-reported in `data/eval/human_review/reported.json` rather than independently recomputed. The protocol, assignment template, and scoring script are included, so the evaluation can be rerun and the value replaced once the sheets are imported.

### 4.7 Question selection under a shared budget

**Summary.** How much does the choice of follow-up questions matter when every system can ask up to eight? Across 26 scripted labour consultations, LexFlow elicited 90.96% of answerable critical facts, compared with 78.23% for DeepSeek and 77.45% for DeepSeek with statute retrieval. LexFlow asked 7.04 questions on average, compared with 7.31 for each model baseline. Disabling value-of-information (VOI) ranking changed coverage by only 0.16 percentage points. The comparison supports the structured consultation workflow, with little evidence of an additional benefit from VOI at this budget.

<p class="caption">Table 9: Question policy comparison under a shared eight-question budget (26 scripted cases, first opening variant). Coverage@k is the fraction of answerable critical fields disclosed in the opening or requested in the first k questions.</p>

| Question policy | Mean questions | Coverage@4 | Coverage@8 |
|---|---:|---:|---:|
| Random | 7.92 | 40.39% | 72.10% |
| Fixed checklist | 7.92 | 47.31% | 76.43% |
| DeepSeek | 7.31 | 52.92% | 78.23% |
| DeepSeek + BM25 | 7.31 | 52.96% | 77.45% |
| LexFlow without VOI | 7.00 | **58.28%** | 90.80% |
| LexFlow | 7.04 | **58.28%** | **90.96%** |

<figure>
<img src="figures/quick_baselines.png" alt="Question selection under a shared eight-question budget">
<figcaption>Figure 2: Mean disclosure curves and case-level coverage differences for LexFlow against DeepSeek and LexFlow without VOI. Panel A shows mean disclosure from the opening through eight questions. Panel B subtracts each comparator's Coverage@8 from LexFlow's for the same case; a missing bar indicates a tie.</figcaption>
</figure>

**Protocol.** We used the first opening variant of each regression case from Section 4.1, yielding 156 sessions across six policies. Each policy could ask up to two questions per turn and eight in total. The fixed checklist followed schema priority for the claims identified from the opening. The random policy shuffled the same list using the case ID as its seed. DeepSeek selected unasked fields from that list using the dialogue history and could stop early. The retrieval variant also received the top three BM25 statute matches at each turn. Both LexFlow variants ran the consultation pipeline with the same model (`deepseek-v4.1-flash`), differing only in whether VOI was enabled; this model identifier differs from the `deepseek-flash` runs in Table 6, and Coverage@k measures disclosure before extraction.

**Metric.** For each case, Coverage@k is the fraction of answerable critical fields disclosed in the opening or requested in the first *k* questions. Each field counts once. If a policy stops early, its coverage stays constant. We average these fractions equally across cases. The scripted client responds by field key, so this metric measures information elicitation before any correction. The extraction-based coverage in Table 6 additionally requires the system to record the correct value. Neither metric establishes the legal correctness of the advice.

**Where the difference arose.** LexFlow exceeded DeepSeek on 16 cases, tied on nine and trailed on one. The two largest gains involved resignation (B37) and contract non-renewal (B38). DeepSeek stopped after two and four questions respectively, reaching 22.22% and 50.00% coverage. LexFlow used all eight questions in both cases and reached 100% on each. Excluding these two cases in a post hoc sensitivity check reduced the mean difference from 12.73 to 8.47 percentage points. The comparison therefore captures both question choice and the decision to stop.

**VOI ablation.** At eight questions, enabling VOI increased coverage on B09 by 12.50 percentage points, reduced it on B21 by 8.34 points and left 24 cases unchanged. Both variants reached 58.28% at four questions. These descriptive results come from one run per policy on an authored regression set. They do not isolate the contributions of routing and extraction or establish generalisation to real clients.

## 5. Operating requirements and current behaviour

LexFlow is a local, single-user application. The core consultation system is Python standard library only; Streamlit, `python-docx`, and `reportlab` are optional extras for the web UI and document export. State is a local SQLite file. Model access is optional: without a key the system runs in mock mode with the rule extractor and the symbolic layer; with a key it uses any OpenAI-compatible endpoint. No GPU is required, and the evaluation matrix runs offline.

<p class="caption">Table 10: Per-turn budgets and the behaviour at the ceiling.</p>

| Resource | Default | Behaviour at the ceiling |
|---|---:|---|
| Questions per session | 14 | Stop asking, answer with explicit gaps |
| Model calls per turn | 14 | Structured `budget_exhausted` error |
| Tool calls per turn | 40 | Limited answer plus gap note |
| Repair passes | 1 | Keep the remaining defects and report them |
| Session lock | one turn | Serialise the same case; different cases run in parallel |

The model-free matrix isolates orchestration overhead: a full session is 7.31 ms at the median and 14.12 ms at the 95th percentile, with the research stage dominating at about 4.1 ms. In model-backed mode the same orchestration records tokens, attempts, and latency per call, so cost and latency are observable for every stage. The per-turn budget exists precisely so that a slow or looping model cannot turn a consultation into an unbounded request.

Privacy is local by default. Case state, facts, memos, drafts, and traces stay in the SQLite file; the API key is read from the environment or Streamlit secrets and is never written to a memo or a trace. In API mode, the prompts and the extracted facts are sent to the configured model endpoint, the one deliberate egress path; the README documents this and the UI shows the active model and analysis date. All other case state, memos, drafts, and traces stay in the local SQLite file on the user's machine.

The web workspace has seven views — facts, analysis path, memo, issues and sources, documents, trace, and the chat — plus a session history with URL-based restore. The interface is bilingual at the chrome level; the legal content is Chinese by default, with an optional English presentation layer for the guided demo. The document editor persists drafts per language, detects unfilled blanks, and exports DOCX and PDF. Errors are surfaced as structured states (retry, degraded model step, out-of-scope, clarification) rather than as raw exceptions, and a failed request can be rewound and retried without duplicating turns.

## 6. Reproducibility, attribution, and future directions

### 6.1 Reproducibility

The repository is self-contained. The core path has no third-party dependencies; `make check` runs the 175 tests, validates the cases, and checks the verifier injection; `make eval` regenerates the 104-session matrix in `runs/bench_v2/final/`; `make demo` runs the scripted labour dialogues in the terminal; `make ui` starts the Streamlit workspace. The manifest records the Python version, platform, corpus version, corpus/elements/cases SHA-256, source commit and dirty flag, model mode, budgets, and the human-review status. The data snapshot, the element schema, the case set, the aggregated results, and the injection summary are in the repository; per-session traces are regenerated by `make eval` / `make eval-api` and are not committed. Appendix A lists the exact locations.

### 6.2 Attribution and assets

<p class="caption">Table 11: Group 44 module ownership. All authors contributed to the design, the evaluation protocol, and the review of the manuscript.</p>

| Member | Main contribution |
|---|---|
| Wang Yunuo | Streamlit workspace, bilingual presentation, document export, browser checks |
| Kong Ziyan | Agent orchestration, state store, verifier/repair, evaluation protocol, report |
| Zhong Haoxiang | Statute corpus and retrieval, calculators, external benchmark adaptation |
| Wang Xuanyu | Element schema, question gate and VOI, regression tests |
| Cui Lanyue | Memo and document templates, practice-note knowledge base, demo and slides |

The statute corpus is derived from the public LawRefBook collection; the practice notes are summaries of court and human-resources publications with their URLs; the DLawBench evaluation uses the public benchmark and its own terms. The code is MIT-licensed. The runtime can use a DeepSeek-compatible model; Streamlit, `python-docx`, and `reportlab` are optional. The tests use the Python standard library, and the Playwright browser is used only to render the report and the interface screenshots.

AI coding assistants were used during development for code review, test scaffolding, documentation, and the drafting of this report. Every number in the report is taken from a repository command or artifact, except the author-reported κ = 0.96; the raw rating sheets are not in the repository (Section 4.6). The authors remain responsible for the claims. The system is inference-only by design: the contribution is orchestration, legal structure, and verification.

### 6.3 Future directions

The current system is a working vertical slice, and the roadmap extends it along five lines that are already anticipated by the architecture.

1. **A larger held-out benchmark.** The 26-case evaluation suite covers all twelve labour claims; the next step is to scale it to a larger held-out suite with an independent review panel and the same κ protocol. The scoring code, templates, and blind-review scripts are already in the repository, so this is a data and process step rather than a rebuild.

2. **A model-backed profile across conditions.** The `make eval-api` path and the token/attempt/latency accounting already exist. The `13154cf` three-variant run is now in Table 6; the next step is to reduce residual extraction failures and add per-request cost and latency reporting.

3. **A richer legal knowledge layer.** The retrieval layer already separates statute search from practice-note search; the next extension adds a hybrid BM25 + dense retriever, a reranker, local average-wage statistics for the three-times cap, and a case-law layer behind the same tool contract, without changing the agent logic.

4. **A richer interaction policy.** The shared-budget study in Section 4.7 shows that VOI changes coverage by only 0.16 points at eight questions, so the next iteration extends VOI to joint information and question cost and learns a question policy from the trace logs. It also adds multi-document intake with OCR. The trace format and the tool contract supply the training signal for that policy.

5. **Broader coverage through schemas, not forks.** The twelve labour claims are data-driven schemas. Adding a new domain means adding a schema, a corpus slice, and a calculator, not editing the supervisor. That is the path to housing, family, or consumer disputes while keeping the auditability of the current design.

## References

[1] W. Yuan et al. LeCoDe: A Benchmark Dataset for Interactive Legal Consultation Dialogue Evaluation. ACL 2026. https://aclanthology.org/2026.acl-long.1667/

[2] L. Zhang et al. DLawBench: Evaluating LLMs Through Multi-Turn Legal Consultation. arXiv:2606.13931, 2026. https://arxiv.org/abs/2606.13931

[3] Y. Zhou et al. LexAgentHallu: A Hierarchical Benchmark for Profiling Hallucinations in Legal Agents. EMNLP 2026. https://aclanthology.org/2026.emnlp-main.2121/

[4] W. Fan et al. Can LLMs Time Travel? Enhancing Temporal Consistency in Legal Agentic Search through Reinforcement Learning. NLLP 2026. https://aclanthology.org/2026.nllp-1.2/

[5] S. Zuo et al. LegalWorld: A Life-Cycle Interactive Environment for Legal Agents. EMNLP 2026. https://aclanthology.org/2026.emnlp-main.390/

[6] Harvey. Introducing Harvey's Legal Agent Benchmark. 2026. https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark

[7] H. Li et al. LexRAG: Benchmarking Retrieval-Augmented Generation in Multi-Turn Legal Consultation Conversation. SIGIR 2025. https://arxiv.org/abs/2502.20640

[8] H. Li et al. LegalAgentBench: Evaluating LLM Agents in Legal Domain. ACL 2025. https://aclanthology.org/2025.acl-long.116/

[9] Artificial Analysis. Harvey LAB-AA v1.1: adding hallucination checks. 2026-10-08. https://artificialanalysis.ai/articles/harvey-lab-aa-v1-1

[10] LawRefBook. Laws: Chinese statutes and judicial interpretations. https://github.com/LawRefBook/Laws

[11] H. Xie, F. Steffek, J. De Faria, C. Carter, J. Rutherford. The CLC-UKET Dataset: Benchmarking Case Outcome Prediction for the UK Employment Tribunal. NLLP 2024. https://aclanthology.org/2024.nllp-1.7/

## Appendix A. Reproducing the application and locating evidence

Run these commands from the repository root. The core path uses Python 3.11+ and no third-party packages; the UI and exports need `pip install -r requirements.txt`. No API key is needed for `make check` or `make eval`.

```bash
make check          # 175 tests + validate_cases + verifier injection
make eval           # 26 cases x 4 conditions (mock) -> runs/bench_v2/final/
make demo           # scripted labour dialogues in the terminal
make ui             # Streamlit workspace at http://127.0.0.1:8502
make eval-api       # 3-expression model-backed matrix (needs LLM_API_KEY)
make external-check # verify the DLawBench evaluation
python3 eval/quick_baselines.py --api --limit 26 --budget 8  # six-policy question-selection study
python3 report/plot_baselines.py
```

<p class="caption">Table 12: Where the evidence lives.</p>

| Material | Location |
|---|---|
| Main matrix, paired differences, injection summary | `runs/bench_v2/final/` (`SUMMARY.md`, `summary.json`, `results.csv`, `config.json`) |
| Model-backed matrix | `runs/bench_v2/final_api/` (`SUMMARY.md`, `summary.json`, `results.csv`, `config.json`, `validation.json`) |
| Verification probes | `runs/bench_v2/inject/summary.json` |
| Freeze snapshot and diff | `runs/bench_v2/_freeze/` |
| External evaluation | `runs/external/` and `external/dlawbench/` |
| Question-selection study | `runs/quick_baselines_summary.csv`, `runs/quick_baselines_api.csv`, `report/Question_Selection_Supplement.md`, `report/figures/quick_baselines.png` |
| Case set and schema | `data/eval/labor_cases_v2.json`, `data/elements.json`, `data/corpus/` |
| Human-review protocol and report | `data/eval/human_review/`, `eval/human_review.py` |
| Test suite and CI | `tests/`, `.github/workflows/ci.yml` |

The manifest in `runs/bench_v2/final/config.json` records the corpus version `945c2b0291e4d6bc`, the data SHA-256, the source commit, and the human-review status. A frozen run is written to a new directory and a dirty working tree is rejected, so the table and the code that produced it can be matched.

## Appendix B. Working interface

<figure class="appendix-figure">
<img src="figures/lexflow_ui.png" alt="LexFlow Streamlit workspace">
<figcaption>Figure 3: The Streamlit workspace after a dismissal consultation. The right panel shows the "impact of the latest correction" card (120,000 yuan, −30,000, fact revision v14) above the element path; the same six-agent pipeline serves the CLI and the evaluation harness.</figcaption>
</figure>
