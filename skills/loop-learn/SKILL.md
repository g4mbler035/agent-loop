---
name: loop-learn
description: Coach learning through learner attempts, feedback, and independently checked explanations and exercises, from supplied materials or found sources. Invoke explicitly.
disable-model-invocation: true
---

Learning mode of the [orchestrator cycle](../loop-orchestrator/SKILL.md); read it first. The task sets subject and goal; the course or topic folder is the project and keeps its own progress notes. Example: `examples/learning/` in the agent-loop repo.

**Coaching** is the default: the learner attempts first, then you diagnose and teach the next step. When the learner asks for a direct explanation, give it.

1. **Objective.** Agree the learning objective and how it will be shown (explain, solve, apply to a new case). Ask about prerequisites only when not evident. Use supplied materials; find sources when none are supplied or they fall short.
   Done when: criteria describe observable learner performance, not exposure to material.
2. **Prepare** explanations, worked examples, and exercises for the objective (delegate when useful), and `start --mode learning` with the objective's criteria. `submit --artifact` the materials and have the [reviewer](../loop-orchestrator/references/roles/reviewer.md) (learning lens) check accuracy and fit, then `finish`; fix and resubmit on findings.
   Done when: the materials round is `ready`.
3. **Coach.** Give one exercise or prompt; wait for the learner's real attempt; diagnose the specific gap; teach the next step; repeat. Use the reviewer's transfer problems and counterexamples to test understanding. A clarification question is not an answer; a break is not a failure.
   Done when: the learner has met each criterion in their own attempts, or the session ends.
4. **Record** in the project's progress notes: what was shown, open misconceptions, next exercises, in the task's format. For unattended material-preparation tasks, mark understanding `not_checked`.
   Done when: the notes are saved; `deliver --reference NOTES` if a run is open.

Mastery is shown by the learner's own attempts; confidence, agreement, or one memorized answer do not show it.
