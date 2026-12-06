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
Target time 0:50. [speaker] Block 2 starts here: a new speaker.

What did compression buy us? We start from our fine-tuned teacher: 1,244 megabytes. It hides 991 of the 1,080 personal values in our test texts.
[click] First, a smaller dictionary: we keep only the tokens of our training texts. Almost no recall lost. Then int8: each weight takes 1 byte instead of 4. Now 197 megabytes, and 964 values.
[click] Last, the student: 6 layers instead of 12, also int8. 154 megabytes, 8.07 times smaller. Our goal was 8 times. It still hides 954 of the 1,080 values.

If asked: 954 of 991 is 96 percent of this teacher's recall. O1 asks for 95 percent.
If asked: the limit is one eighth of 1,244,444,426 bytes, so 155,555,553 bytes. The student is 1.4 megabytes under it.
-->
