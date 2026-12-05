<script setup>
import '@/lib/echartsCore'
import VChart from 'vue-echarts'

defineProps({
  option: { type: Object, required: true },
  height: { type: [Number, String], default: 300 },
  loading: { type: Boolean, default: false },
})
</script>

<template>
  <div class="w-full" :style="{ height: typeof height === 'number' ? `${height}px` : height }">
    <VChart
      :option="option"
      :loading="loading"
      :update-options="{ notMerge: true }"
      autoresize
      class="h-full w-full"
    />
  </div>
</template>
