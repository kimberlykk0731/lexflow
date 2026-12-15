### 4.7 Question selection under a shared budget

**Summary.** How much does the choice of follow-up questions matter when every system can ask up to eight? Across 26 scripted labour consultations, LexFlow elicited **90.96%** of answerable critical facts, compared with **78.23%** for DeepSeek and **77.45%** for DeepSeek with statute retrieval. LexFlow asked 7.04 questions on average, compared with 7.31 for each model baseline. Disabling value-of-information (VOI) ranking changed coverage by only 0.16 percentage points. The comparison supports the structured consultation workflow, with little evidence of an additional benefit from VOI at this budget.

**Protocol.** We used the first opening variant of each regression case from Section 4.1, yielding 156 sessions across six policies. Each policy could ask up to two questions per turn and eight in total. The fixed checklist followed schema priority for the claims identified from the opening. The random policy shuffled the same list using the case ID as its seed. DeepSeek selected unasked fields from that list using the dialogue history and could stop early. The retrieval variant also received the top three BM25 statute matches at each turn. Both LexFlow variants ran the consultation pipeline with the same model (`deepseek-v4.1-flash`), differing only in whether VOI was enabled.

**Metric.** For each case, Coverage@k is the fraction of answerable critical fields disclosed in the opening or requested in the first *k* questions. Each field counts once. If a policy stops early, its coverage stays constant. We average these fractions equally across cases. The scripted client responds by field key, so this metric measures information elicitation before any correction. The extraction-based coverage in Table 6 additionally requires the system to record the correct value. Neither metric establishes the legal correctness of the advice.

| Question policy | Mean questions | Coverage@4 | Coverage@8 |
|---|---:|---:|---:|
| Random | 7.92 | 40.39% | 72.10% |
| Fixed checklist | 7.92 | 47.31% | 76.43% |
| DeepSeek | 7.31 | 52.92% | 78.23% |
| DeepSeek + BM25 | 7.31 | 52.96% | 77.45% |
| LexFlow without VOI | 7.00 | **58.28%** | 90.80% |
| LexFlow | 7.04 | **58.28%** | **90.96%** |

![Mean disclosure curves and case-level coverage differences for LexFlow against DeepSeek and LexFlow without VOI](figures/quick_baselines.png)

*Panel A shows mean disclosure from the opening through eight questions. Panel B subtracts each comparator's Coverage@8 from LexFlow's for the same case. A missing bar indicates a tie.*

**Where the difference arose.** LexFlow exceeded DeepSeek on 16 cases, tied on nine and trailed on one. The two largest gains involved resignation (B37) and contract non-renewal (B38). DeepSeek stopped after two and four questions respectively, reaching 22.22% and 50.00% coverage. LexFlow used all eight questions in both cases and reached 100% on each. Excluding these two cases in a post hoc sensitivity check reduced the mean difference from 12.73 to 8.47 percentage points. The comparison therefore captures both question choice and the decision to stop.

**VOI ablation.** At eight questions, enabling VOI increased coverage on B09 by 12.50 percentage points, reduced it on B21 by 8.34 points and left 24 cases unchanged. Both variants reached 58.28% at four questions. These descriptive results come from one run per policy on an authored regression set. They do not isolate the contributions of routing and extraction or establish generalisation to real clients.

<!-- Reproduction notes for the repository. Keep outside the typeset report.
From the repository root with the project API configuration in .env:
python eval/quick_baselines.py --api --limit 26 --budget 8
python report/plot_baselines.py
The second command requires matplotlib and can run independently on the saved CSV.
The model was asked to disable thinking. B06 required separate retries for both
model baselines with longer timeouts and a 16,384-token cap for RAG instead
of 4,096. The eight-question cap was unchanged. API outputs can vary.
-->
