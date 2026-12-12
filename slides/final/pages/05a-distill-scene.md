---
part: 2
eyebrow: Step 2 of 3, distillation
clicks: 6
---

# The student learns to copy the teacher

<CalfScene />

<!--
Target time 1:20. [speaker] Block 2 continues.

Could a smaller model do the same job? We tried distillation.
[click] Our student, the calf, starts with the first half of the teacher's layers. Both read the same sentence. Which words should they hide?
[click] Look at Marie and the house number. The teacher is more confident about Marie. We call these confidence scores soft targets. A simple yes or no would hide that difference. The bars show the idea for each word. In training we use a score for each character and each label.
[click] The student gives its own scores. It almost misses the house number.
[click] The training error, called the loss, has two parts. How close are its scores to the teacher's? How well does it match the correct labels? We give both the same weight.
[click] We adjust the student's weights after each group of examples. The teacher stays fixed.
[click] With half the layers, the student fully hides 88.3 percent of personal values. It gets close to the teacher but misses more values.

If asked
- The example and bars are illustrative (data/scenes.ts). The appendix gives the full loss.
- For every character and label, the soft target is the highest sigmoid score among matching spans covering that character.
- Each loss term has weight 0.5. We use binary cross-entropy (BCE) for both. One compares student and teacher probabilities for each character. The other compares the student's scores for spans of text with the correct labels, 0 or 1. Each label has its own probability. We use no softmax, KL divergence or temperature.
- The teacher was v2 run 2. The student starts with 6 of its 12 layers (0 to 5), with 82,857 of the 250,112 tokens.
- The control used gold labels only (weight 0 on the teacher). It had the same architecture, initial weights, data and training budget.
- Training used the same 50,000 examples for both students, including tables and document extracts, over two epochs, with the teacher's scores cached and versioned in DVC. Each run was a Vertex AI job on one Spot L4 GPU. We measured 61.6 minutes of training for our student, 59.0 for the control. Updates used batches of 4 examples, 2 batches accumulated. MLflow tracked both runs, and both were checked on the same 1,080 test values.
- Before int8, the control found more values, 992 of 1,080 (91.9 percent), but it masked too much. Its precision, 91.9 percent, is under our floor of 92.3 percent, the published model's. Our student keeps 94.7 percent.
- On T2-final, 1,121 values, our student hid 905 and the control 844, both int8, in the same run.
- Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
- On T2-dev, the teacher hid 991 of 1,080 values (91.8 percent). Our 32-bit student hid 954. After int8 in PyTorch, our student still hid 954 (88.3 percent) against 895 (82.9 percent) for the control. The T2-final figures above give 80.7 against 75.3 percent.

Sources
- data/build.ts TEACHER_V2, DISTILL and DISTILL_RECIPE, data/distillation.ts DISTILLED and CONTROL, data/t2final.ts T2F and data/scenes.ts DISTILL_EXAMPLE. See docs/distillation.md lines 18-22, 46-48, 84-98, 128-134, 400-428 and 446-452, params.yaml lines 142-149 and results/t2-final/final-evaluation.json.
-->
