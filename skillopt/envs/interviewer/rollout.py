"""Rollout for the interviewer hire-decision benchmark.

For each item: ``system = skill_content``, ``user = item["jd"] + item["question"]``
(the job description, when present, followed by the candidate profile +
interview transcript + output instruction). The target model replies with a
total score ``<score>X.X</score>`` which the evaluator converts into the
unified ``hard`` reward. Per-item trajectories are persisted under
``out_root/predictions/<id>/conversation.json`` so the shared reflection stage
can consume them.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from skillopt.model import chat_target
from skillopt.envs.interviewer.evaluator import (
    gold_to_zone,
    parse_score,
    score_episode,
    score_to_zone,
)


def _build_user_prompt(item: dict) -> str:
    """Return the exact user message sent to the target model.

    The job description (``jd``) is placed ahead of the original question so
    the target can score against the actual role requirements. Splits without
    a ``jd`` field keep the original question unchanged.
    """
    question = str(item.get("question") or "")
    jd = str(item.get("jd") or "").strip()
    if jd:
        return f"## 岗位要求（JD）\n{jd}\n\n{question}"
    return question


def _hidden_reference(prediction: str | None, ground_truth: str | None, hard: float, soft: float) -> dict:
    score = parse_score(prediction)
    predicted_zone = score_to_zone(score) if score is not None else None
    gold_zone = gold_to_zone(ground_truth)
    if score is None:
        outcome, outcome_note = (
            "parse_failure",
            "could not parse a valid <score> tag",
        )
    elif predicted_zone == "middle":
        outcome, outcome_note = (
            "middle",
            "middle zone (4 < score < 6.5), partial credit only; near-miss",
        )
    elif gold_zone is None:
        outcome, outcome_note = (
            "unknown_gold",
            "gold label could not be mapped to a decisive zone",
        )
    elif predicted_zone == gold_zone:
        outcome, outcome_note = (
            "decisive_correct",
            "predicted zone matches the gold decisive zone",
        )
    else:
        outcome, outcome_note = (
            "opposite_zone",
            "predicted zone is the opposite of the gold decisive zone",
        )

    score_text = f"{score:g}" if score is not None else "unparsable"
    reference_text = (
        f"Gold decision: {ground_truth} (gold zone: {gold_zone or 'unknown'})\n"
        f"Predicted score: {score_text} (predicted zone: {predicted_zone or 'none'})\n"
        f"Original reward: hard={hard:.4f}, soft={soft:.4f}\n"
        f"Outcome: {outcome} — {outcome_note}"
    )
    fail_reason = ""
    if hard <= 0:
        if outcome == "parse_failure":
            fail_reason = "parse_failure: no valid <score> in model output"
        elif outcome == "opposite_zone":
            fail_reason = (
                f"opposite_zone: predicted {predicted_zone} "
                f"(score={score_text}) but gold is {gold_zone}"
            )
        elif outcome == "unknown_gold":
            fail_reason = f"unknown_gold: gold label {ground_truth!r} has no decisive zone"
    return {
        "predicted_score": score,
        "predicted_zone": predicted_zone,
        "gold_zone": gold_zone,
        "outcome": outcome,
        "decisive_correct": outcome == "decisive_correct",
        "reference_text": reference_text,
        "fail_reason": fail_reason,
    }


def _rollout_one(
    item: dict,
    skill_content: str,
    *,
    prediction_dir: Path,
    max_completion_tokens: int,
) -> dict:
    system = skill_content
    user = _build_user_prompt(item)
    prediction, _usage = chat_target(
        system=system,
        user=user,
        max_completion_tokens=max_completion_tokens,
    )
    hard, soft = score_episode(prediction, item.get("ground_truth", ""))
    diagnostics = _hidden_reference(
        prediction, item.get("ground_truth", ""), hard, soft
    )

    task_dir = prediction_dir / str(item["id"])
    task_dir.mkdir(parents=True, exist_ok=True)
    conversation = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": prediction},
    ]
    (task_dir / "conversation.json").write_text(
        json.dumps(conversation, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "id": str(item["id"]),
        "hard": hard,
        "soft": soft,
        "predicted_answer": prediction,
        "task_description": user,
        "question": str(item.get("question", "")),
        "jd": str(item.get("jd", "")),
        "candidate": str(item.get("candidate", "")),
        "context": str(item.get("context", "")),
        "ground_truth": str(item.get("ground_truth", "")),
        "task_type": str(item.get("task_type", "interviewer")),
        "target_system_prompt": system,
        "target_user_prompt": user,
        "n_turns": 1,
        **diagnostics,
    }


def run_batch(
    *,
    items: list[dict],
    skill_content: str,
    out_root: str,
    workers: int = 4,
    max_completion_tokens: int = 4096,
) -> list[dict]:
    """Run a batch of items, resume-aware via ``out_root/results.jsonl``."""
    os.makedirs(out_root, exist_ok=True)
    prediction_dir = Path(out_root, "predictions")
    results_path = Path(out_root, "results.jsonl")

    done_ids: set[str] = set()
    results: list[dict] = []
    if results_path.exists():
        with results_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    done_ids.add(str(r["id"]))
                    results.append(r)
                except json.JSONDecodeError:
                    pass
        if results:
            print(f"    [rollout] resuming: {len(results)}/{len(items)} already done", flush=True)

    pending = [it for it in items if str(it["id"]) not in done_ids]
    if pending:
        with results_path.open("a", encoding="utf-8") as outf:
            with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
                futures = {
                    ex.submit(
                        _rollout_one,
                        item,
                        skill_content,
                        prediction_dir=prediction_dir,
                        max_completion_tokens=max_completion_tokens,
                    ): item
                    for item in pending
                }
                pending_futs = set(futures)
                while pending_futs:
                    done, _ = wait(pending_futs, timeout=5, return_when=FIRST_COMPLETED)
                    for fut in done:
                        item = futures[fut]
                        try:
                            result = fut.result()
                        except Exception as exc:  # noqa: BLE001
                            result = {
                                "id": str(item["id"]),
                                "hard": 0,
                                "soft": 0.0,
                                "predicted_answer": "",
                                "task_description": _build_user_prompt(item),
                                "question": str(item.get("question", "")),
                                "jd": str(item.get("jd", "")),
                                "candidate": str(item.get("candidate", "")),
                                "context": str(item.get("context", "")),
                                "ground_truth": str(item.get("ground_truth", "")),
                                "task_type": str(item.get("task_type", "interviewer")),
                                "target_system_prompt": skill_content,
                                "target_user_prompt": _build_user_prompt(item),
                                "n_turns": 0,
                                "fail_reason": f"error: {type(exc).__name__}: {exc}",
                            }
                        results.append(result)
                        outf.write(json.dumps(result, ensure_ascii=False) + "\n")
                        outf.flush()
                    pending_futs -= done

    return results
