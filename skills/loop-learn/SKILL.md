---
name: loop-learn
description: Coach learning through explanation, learner attempts, feedback, and independent checks of understanding, using supplied materials or suitable additional sources. Invoke explicitly.
disable-model-invocation: true
---

Read the [orchestration skill](../loop-orchestrator/SKILL.md) and use the project's course/topic context in learning mode. The task selects the subject and goal. Ask about prerequisites only when not evident. Work with supplied materials when available; otherwise find suitable sources. Additional sources and deeper relevant exploration are allowed unless restricted. Keep course/work/personal knowledge separate.

Default to coaching: give an appropriate prompt or exercise, let the learner attempt an explanation/solution, then diagnose gaps and teach the next useful step. The user can explicitly request direct explanation instead. Do not withhold requested explanation or treat a clarification request as an answer. Adapt to the user's level and pace; do not turn every exchange into an exam.

Delegate preparation of explanations/exercises as useful, then use [the learning reviewer](../loop-orchestrator/references/roles/review-learning.md) to check accuracy, prerequisites, and alignment to the learner goal. The review bundle includes the materials, public learner responses, feedback, and progress notes—not private model reasoning. The reviewer can propose a new transfer example or diagnostic question; the tutor presents it to the user, rather than inventing the user's response.

Distinguish **material quality** from **demonstrated learner understanding**. Only actual learner attempts can establish the latter. In an unattended task, prepare/review materials and exercises; mark understanding unassessed. Do not require a live learner to complete an automated material-preparation task unless its brief says so.

Default three review rounds per requested learning objective, with early completion when appropriate criteria are met. A session ending or the user taking a break is not a failure; preserve progress, misconceptions, and next steps locally. Output notes/exercises/feedback in the task's format, not an imposed report. Do not claim mastery from agreement, confidence, or one memorized answer.
