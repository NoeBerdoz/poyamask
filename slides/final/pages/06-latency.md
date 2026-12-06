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
Target time 0:35. [speaker] Block 2 ends here.

Speed is the second half of O3. On an Intel Core i7-1355U, a laptop CPU, the teacher needs about 1,083 milliseconds at p95. Our student needs 484. That is 2.2 times faster. The goal is 1.5 times.
[click] But this is not our reference laptop. The official number comes from the Intel Core i5-1130G7, and we still have to measure it there. And on a Mac, int8 was even slower than the teacher. Speed depends on the CPU.

If asked: why slower on the Mac? Its int8 engine, QNNPACK, is slow for our model. On Intel, PyTorch uses oneDNN.
If asked: the ratio is 0.447, so the student needs less than half of the teacher's time.
-->
