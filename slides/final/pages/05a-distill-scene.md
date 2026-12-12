---
part: 2
eyebrow: Step 2 of 3, distillation
clicks: 7
---

# A smaller student learns from the teacher and true labels

<CalfScene />

<!--
Target time 1:30. [speaker] Block 2 continues.

The teacher alone takes over a gigabyte to download. For the browser we needed a smaller model. We used distillation.
[click] We copied the teacher's first six layers into the student. We also cut its vocabulary.
[click] They may split words differently. So we compare characters. Both spans cover M. For the first name label, M gets the higher score, 0.7. Repeat for each character and label.
[click] Now the labels are full name and street address. Hearts carry the teacher's soft scores. Bars illustrate confidence by word.
[click] Marie and the house number both need hiding. The teacher is less sure about the number. Even a near miss can get a useful score. A yes or no loses that detail, called dark knowledge.
[click] Our loss measures two errors. How close are the student's scores to the teacher's? How well does it match the true spans? Each error has weight one half.
[click] We adjust only the student's weights. The teacher stays fixed.
[click] Our student hid 88.3 percent of values, fewer than the teacher. The control trained on labels alone hid more. But it masked too much ordinary text. Its precision fell below our minimum of 92.3 percent.

If asked
- The bars illustrate soft scores by word. The arrows show the gap between student and teacher. The brackets show true spans. The hearts carry scores during training. Only the student runs in the app.
- For each character and label, the soft target is the highest sigmoid score among spans of that type covering the character. The test example uses 0.6 and 0.7. The next drawing illustrates a different sentence with full name and address labels. We have separate labels for first name, last name and full name.
- Each loss term has weight 0.5. We use binary cross-entropy (BCE) for both. One compares student and teacher probabilities for each character. The other compares the student's scores for spans of text with the correct labels, 0 or 1. Each label has its own probability. We use no softmax, KL divergence or temperature.
- The teacher was v2 run 2. The student starts with the first 6 of its 12 layers (0 to 5), with 82,857 of the 250,112 tokens.
- The control used gold labels only (weight 0 on the teacher). Both students inherited the same weights and had the same architecture, data and training budget.
- Training used the same 50,000 examples for both students, including tables and document extracts, over two epochs, with the teacher's scores cached and versioned in DVC. Each run used one Spot L4 GPU on Google Cloud. We measured 61.6 minutes of training for our student, 59.0 for the control. Updates used batches of 4 examples, 2 batches accumulated. MLflow tracked both runs, and both were checked on the same 1,080 development values.
- Character precision is the share of masked characters that belong to personal values. Each model used its own cutoff chosen on validation data. Before int8, the control found more values, 992 of 1,080 (91.9 percent), but it masked too much. Its precision, 91.9 percent, is under our floor of 92.3 percent, the published model's. Our student keeps 94.7 percent. The teacher reached 95.6 percent. The student and teacher used 0.40 and the control used 0.30.
- On T2-final, 1,121 values, our student hid 905 and the control 844, both int8, in the same run.
- Spot means a cheaper GPU that Google can take back. Both runs finished on their first Spot worker.
- On T2-dev, the teacher hid 991 of 1,080 values (91.8 percent). Our 32-bit student hid 954. After int8 in PyTorch, our student still hid 954 (88.3 percent) against 895 (82.9 percent) for the control. The T2-final figures above give 80.7 against 75.3 percent.

Sources
- data/build.ts TEACHER_V2, DISTILL and DISTILL_RECIPE, data/distillation.ts DISTILLED, CONTROL and PRECISION_FLOOR, data/t2final.ts T2F, data/scenes.ts DISTILL_EXAMPLE and data/web.ts WEB_TEACHER_ONNX_BYTES. See docs/distillation.md lines 18-22, 46-48, 84-98, 128-134, 400-428 and 446-468, params.yaml lines 142-149 and results/t2-final/final-evaluation.json.
- src/pii_pseudonymizer/student.py, teacher_targets.py character_probabilities and student_loss.py student_forward. The example in data/scenes.ts OVERLAP uses the test scores from tests/test_teacher_targets.py lines 43-48 and 76. See also the theory appendix and Hinton et al. (2015).
-->
