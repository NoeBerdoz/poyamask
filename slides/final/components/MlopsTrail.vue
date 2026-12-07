<script setup lang="ts">
// The seven steps of our MLOps loop as a small trail, with the step of the current slide lit.
// Placed under the lede of each MLOps slide so the audience knows where we are on the path.
//   <MlopsTrail :at="3" />   0 data, 1 training, 2 MLflow, 3 gate, 4 approval, 5 registry, 6 app
import StepTrail from './StepTrail.vue'

defineProps<{ at: number }>()
const STEPS = ['Data', 'Training', 'MLflow', 'Gate', 'Approval', 'Registry', 'App']
</script>

<template>
  <div class="mtrail">
    <StepTrail :steps="STEPS" :current="at" :width="620" />
  </div>
</template>

<style scoped>
.mtrail {
  margin-top: 22px;
  height: 40px;
}
</style>
