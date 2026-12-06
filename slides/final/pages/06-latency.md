---
part: 3
band: 6
clicks: 1
source: 'Frozen protocol: 30 texts from T2-dev, 10 timed runs each, so 300 calls per model, batch 1, 4 threads.'
---

# On an Intel laptop CPU, our student is *2.2 times faster*

p95: 95 of 100 calls are faster than this time.

<LatencyBars />

<!--
Target time 0:20. [speaker] Block 2 continues.

Speed. On an Intel Core i7-1355U laptop CPU, the teacher needs 1,083 milliseconds at p95, our student 484. That is 2.2 times faster. The goal is 1.5.
[click] But the official number comes from our reference laptop, the Intel Core i5-1130G7. We still have to measure it there.

If asked: on a Mac, int8 was even slower than the teacher. Its int8 engine, QNNPACK, is slow for our model.
If asked: the ratio is 0.447, less than half of the teacher's time.
-->
