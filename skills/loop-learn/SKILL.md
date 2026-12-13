---
name: loop-learn
description: Coach learning through learner attempts, feedback, and independently checked explanations and exercises, from supplied materials or found sources. Invoke explicitly.
disable-model-invocation: true
---

Learning mode of the [orchestrator cycle](../loop-orchestrator/SKILL.md); read it first. The task sets subject and goal; the course or topic folder is the project and keeps its own progress notes. Default criteria: [`templates/criteria-learning.json`](../loop-orchestrator/templates/criteria-learning.json), specialized to the objective.

**Coaching** is the default: the learner attempts first, then you diagnose and teach the next step. When the learner asks for a direct explanation, give it.

1. **Objective.** Agree the learning objective and how it will be shown (explain, solve, apply to a new case). Ask about prerequisites only when not evident. Use supplied materials; find sources when none are supplied or they fall short. `start --mode learning` with the objective's criteria and a session folder as the artifact.
   Done when: criteria describe observable learner performance, not exposure to material.
2. **Prepare** explanations, worked examples, and exercises in the session folder (delegate when useful). Check each worked answer yourself by source or calculation.
   Done when: there is a first exercise for every criterion.
3. **Coach.** Give one exercise or prompt; wait for the learner's real attempt; record it verbatim in the session folder; diagnose the specific gap; teach the next step; repeat. A clarification question is not an answer; a break is not a failure.
   Done when: the learner has attempted each criterion's exercise, or the session ends.
4. **Evaluate.** `submit --artifact SESSION_FOLDER` (materials, attempts, feedback), then the [reviewer](../loop-orchestrator/references/roles/reviewer.md) (learning lens) and `finish`. On `needs_work`, the reviewer's transfer problems and counterexamples become the next exercises: back to step 3.
   Done when: `finish` returns `ready`, `blocked`, or `exhausted`, or the learner stops for now.
5. **Record** in the project's progress notes, in the task's format: what was shown, open misconceptions, next exercises. Unattended material-preparation tasks use material criteria only and mark understanding `not_checked`.
   Done when: the notes are saved and `deliver --reference NOTES` is recorded for a `ready` run.

Mastery is shown by the learner's own attempts; confidence, agreement, or one memorized answer do not show it.
