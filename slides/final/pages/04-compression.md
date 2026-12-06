---
part: 3
band: 4
clicks: 2
source: 'Sizes in exact bytes, every file counted. Recall on T2-dev, our development set, model alone.'
---

# Our student is *8 times smaller* than the teacher

Recall: how many of the 1,080 personal values in our test texts are fully hidden.

<SizeSteps />

<!--
Target time 0:45. [speaker] Block 2 starts here: a new speaker.

What did compression buy us? Our fine-tuned teacher weighs 1,244 megabytes. It hides 991 of the 1,080 personal values in our test texts.
[click] A smaller dictionary keeps the tokens of our training texts. Then int8 stores most weights in 1 byte instead of 4. Now 197 megabytes, and 964 values.
[click] Last, the student: 6 layers instead of 12, also int8. 154 megabytes, 8.07 times smaller. Our goal was 8 times. It still hides 954 values.

If asked: O1 asks for 95 percent of teacher v1, the first teacher, on T1 and on the final set. On T1 the student keeps 99.3 percent of teacher v1. The teacher in this figure is v2, which the student learned from.
If asked: the limit is one eighth of 1,244,444,426 bytes, so 155,555,553 bytes. The student is 1.4 megabytes under it.
-->
