---
part: 2
eyebrow: Step 2 of 3, distillation
clicks: 5
---

# *Distillation*: the student learns from teacher and labels

<CalfScene />

<Bridge :at="5" :delay="1300" text="Half the layers is not enough. Next, we shrink each weight." />

<!--
Target time 1:20. [speaker] Block 2 continues.

This is called distillation. The student has only 6 of the teacher's 12 layers, so the browser has less work to do.
[click] Take one example: which word is a first name? The black bars are the teacher's answers: how sure it is, from 0 to 1. It is sure about Marie, and gives Dupont a small chance.
[click] The labels give the right answer, yes or no. Only Marie is a first name.
[click] The student answers too, in grey. At first, it is often wrong: it prefers Dupont.
[click] Now we train. The student learns from both, with equal weight: the teacher's answers and the labels. After each small batch of examples, only the student's weights change. Marie rises, Dupont falls. After two passes over 50,000 examples, it answers almost like the teacher.
[click] In our test set, the student fully hid 88.3 percent of the values, a bit less than the teacher. Half the layers is not enough. Next, we shrink each weight.

If asked
- Why learn from the teacher and not only from the labels? The teacher's answers also show near misses, like the small chance for Dupont. Labels only say yes or no. This extra signal is sometimes called dark knowledge.
- The loss in one line: Loss = 0.5 x BCE(student, teacher) per character + 0.5 x BCE(student, labels) per span. BCE is binary cross-entropy. Each term measures a gap: to the teacher's answer, and to the label.
- The student might split Marie into two pieces, Ma and rie. We compare the same letters, so the split does not matter.
- The drawing uses three one-word spans. Each candidate has one score for the label first name. For this drawing that score applies to each of its letters. The bars illustrate training. They are not measurements from a run. Each word has a separate weight in this exercise. The sigmoid of that weight sets the grey bar height. The first term averages the errors over letters. The second averages them over whole spans. We take six gradient steps, three per pass of the counter. This is a short example, with no stopping rule. In the real model, many spans share weights and each loss uses its own set of scores.
- Each soft target is the highest sigmoid score of any span with that label covering the character. Comparing characters works even if the models split words differently. For example, suppose "Dr Marie" scores 0.6 and "Marie" scores 0.7 for first name. The M gets 0.7. Confidence on near misses is sometimes called dark knowledge. Only the student runs in the app.
- Each loss term has weight 0.5. We use binary cross-entropy (BCE) for both. One compares student and teacher probabilities for each character. The other compares the student's scores for spans of text with the correct labels, 0 or 1. Each label has its own probability. We use no softmax, KL divergence or temperature.
- We fixed the training budget ahead of time. We compared both student epochs on separate validation texts. Among eligible checkpoints, we chose the highest weighted recall. The second epoch won. The teacher was v2 run 2. The student starts with the first 6 of its 12 layers (0 to 5), with 82,857 of the 250,112 tokens.
- The control used gold labels only (weight 0 on the teacher). Both students inherited the same weights and had the same architecture, data and training budget.
- Training used the same 50,000 examples for both students, including tables and document extracts, over two epochs, with the teacher's scores cached and versioned in DVC. Each run used one Spot L4 GPU on Google Cloud. We measured 61.6 minutes of training for our student, 59.0 for the control. Updates used batches of 4 examples, 2 batches accumulated. MLflow tracked both runs, and both were checked on the same 1,080 development values.
- Character precision is the share of masked characters that belong to personal values. Each model used its own cutoff chosen on validation data. Before int8, the control found more values, 992 of 1,080 (91.9 percent), but it masked too much. Its precision, 91.9 percent, is under our floor of 92.3 percent, the published model's. Our student keeps 94.7 percent. The teacher reached 95.6 percent. The student and teacher used 0.40 and the control used 0.30.
- On T2-final, 1,121 values, our student hid 905 and the control 844, both int8, in the same run.
- Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
- On T2-dev, the teacher hid 991 of 1,080 values (91.8 percent). Our 32-bit student hid 954. After int8 in PyTorch, our student still hid 954 (88.3 percent) against 895 (82.9 percent) for the control. The T2-final figures above give 80.7 against 75.3 percent.

Sources
- data/build.ts TEACHER_V2, DISTILL and DISTILL_RECIPE, data/distillation.ts DISTILLED, CONTROL and PRECISION_FLOOR, data/t2final.ts T2F, data/scenes.ts DISTILL_EXAMPLE and data/web.ts WEB_TEACHER_ONNX_BYTES. See docs/distillation.md lines 18-22, 46-48, 84-98, 128-134, 341-346, 400-428 and 446-468, params.yaml lines 142-149 and results/t2-final/final-evaluation.json.
- src/pii_pseudonymizer/student.py, teacher_targets.py character_probabilities and student_loss.py student_forward. The example in data/scenes.ts DISTILL_EXAMPLE and distillFrame rearranges the fixture scores from tests/test_teacher_targets.py lines 43-48. See also the theory appendix and Hinton et al. (2015).
-->
