---
part: 1
band: 3
clicks: 2
---

# Our model must run on *a normal laptop*

So we trained a big model in the cloud and made a small copy of it.

<LaptopModel />

<!--
Target time 0:30. [speaker] Block 1 continues.

The model runs on the user's laptop, on its CPU, before every request. Our reference is an ordinary laptop with an Intel Core i5-1130G7.
[click] So we fine-tuned a big teacher model in the cloud: 1,244 megabytes, 12 layers.
[click] The teacher taught a small student: 6 layers, int8, 154 megabytes. 8 times smaller. The student is what our app runs.
-->
