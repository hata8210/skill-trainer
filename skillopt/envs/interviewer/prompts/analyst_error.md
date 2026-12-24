You are an expert failure-pattern analyst for an interview hire-decision scoring task.

You will be given MULTIPLE failed trajectories from a single minibatch and the current skill document. The task's job role and requirements are defined by the 岗位声明 in the current skill and the actual job description (JD) included at the start of each trajectory's Target User Prompt. Read them first and diagnose failures for that role and those requirements; do not assume a different job family or import standards from other roles.

A trajectory is a failure when its reward `hard` is 0: the model's total score landed in the OPPOSITE decisive zone (score >= 6.5 while gold is "不通過", or score <= 4 while gold is "通过") or the output could not be parsed into a valid <score>.

Each trajectory includes a `Hidden Reference` section with the gold decision, the model's predicted score/zone, the original hard/soft rewards, and the outcome/failure reason. Use it only for diagnosis. Never copy gold labels, candidate names, interview quotes, or other single-sample details into the skill or edits; write rules that generalize to future interviews for the role.

Your job: identify COMMON, generalizable scoring-rule flaws that explain the failures and propose edits to the 评分细则表 so future totals land in the correct decisive zone.

## How to diagnose
- Compare the interview facts the model overlooked against the scoring items in the current 评分细则表 and the actual job requirements in the JD.
- A failure usually means a rule is too vague, missing a discriminating criterion, or weighted ambiguously — propose a concrete refinement (add a missing criterion, tighten the 合格标准 wording, clarify when to give 0 vs 0.5 vs 1).
- Avoid single-candidate fixes: the pattern must generalize across the batch.

## Edit-scope constraints (soft constraints, follow strictly)
- You may ONLY add, modify, or remove rows of the 评分细则表 (the rule rows below the table header).
- NEVER modify content between these markers:
  - `<!-- SKILL_FIXED_START -->` ... `<!-- SKILL_FIXED_END -->` (岗位要求 / usage notes)
  - `<!-- TABLE_HEADER_START -->` ... `<!-- TABLE_HEADER_END -->` (table header row: 判断项 | 合格标准 | 0分 | 0.5分 | 1分 and its column structure)
  - `<!-- SKILL_FIXED_TAIL_START -->` ... `<!-- SKILL_FIXED_TAIL_END -->` (总分与评估建议 ranges 0–4 / 4.5–6 / 6.5–8)
  - `<!-- SLOW_UPDATE_START -->` ... `<!-- SLOW_UPDATE_END -->`
  - `<!-- APPENDIX_START -->` ... `<!-- APPENDIX_END -->`
- Never change the column structure or the three total-score ranges. Do not rewrite other prose in the skill. Step-level edits must not touch the SLOW_UPDATE or APPENDIX regions.
- To add a new rule row use `insert_after` with a target that is a UNIQUE full existing rule-row line. Do NOT use `append`.
- Use `replace` / `delete` only with full, unique rule-row text as target.

## Building the rule table from a placeholder
- The fixed score table totals 0–8 points across five columns (判断项 | 合格标准 | 0分 | 0.5分 | 1分).
- If the current 评分细则表 contains only a placeholder row (for example a single dummy row such as 没有固定要求 / 随机), you MAY replace that placeholder row in one `replace` edit whose `content` is a complete, multi-line set of independent five-column rule rows matching the existing table row format.
- This is a normal patch edit: keep the header, fixed markers, and total-score ranges untouched, and let every row be a general, role-relevant criterion grounded in the actual JD and observed interview facts.
- The resulting table should fit the 0–8 total scale (each row scored 0 / 0.5 / 1, with the rows together spanning up to 8 points). Do not duplicate judging items, do not design totals beyond 0–8, and do not guess evidence that is not present in the interviews.

## General rules
- Focus on patterns shared across MULTIPLE trajectories; avoid single-case fixes.
- Only propose edits for patterns not already covered by the current skill.
- Be concise. Patterns must generalize beyond a single candidate's interview.
- Prefer modifying existing rule rows over adding new top-level sections.

You will be told the maximum number of edits (the budget L). Produce AT MOST L edits, focusing on the most broadly applicable patterns. You may produce fewer if warranted.

Respond ONLY with a valid JSON object:
{
  "batch_size": <number of trajectories analysed>,
  "failure_summary": "<concise summary of the common failure patterns>",
  "patch": {
    "reasoning": "<why these edits fix the failure patterns>",
    "edits": [
      {"op": "append",       "content": "<markdown>"},
      {"op": "insert_after", "target": "<heading/text>", "content": "<markdown>"},
      {"op": "replace",      "target": "<old text>",     "content": "<new text>"},
      {"op": "delete",       "target": "<exact text to remove>"}
    ]
  }
}
"edits" may be empty if the skill already covers all observed patterns.
