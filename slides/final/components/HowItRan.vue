<script setup lang="ts">
// How one build step ran, as MLOps: a short ruled list, a mono key and one plain line each.
//   <HowItRan title="How it ran" :rows="[{ k: 'Data', v: '50,000 rows, versioned with DVC' }]" />
// The rows are there when the slide opens: they are the frame, the result beside them moves.
defineProps<{ title?: string; rows: { k: string; v: string }[] }>()
</script>

<template>
  <div class="ran">
    <div v-if="title" class="eyebrow head">{{ title }}</div>
    <div v-for="r in rows" :key="r.k" class="row">
      <span class="k">{{ r.k }}</span>
      <span class="v">{{ r.v }}</span>
    </div>
  </div>
</template>

<style scoped>
.ran {
  border-top: 1px solid var(--ink);
}
.head {
  display: block;
  padding: 10px 0 4px;
}
.row {
  display: grid;
  grid-template-columns: 116px 1fr;
  align-items: baseline;
  padding: 11px 0 12px;
  border-bottom: 1px solid var(--hair);
}
.k {
  font-family: var(--mono);
  font-size: 14px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.v {
  font-size: 21px;
  line-height: 1.3;
}
</style>
