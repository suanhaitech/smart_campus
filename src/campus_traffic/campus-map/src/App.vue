<script setup lang="ts">
import { onMounted, ref } from 'vue'
import CampusMap from './components/CampusMap.vue'
import { mapSource } from './services/snapshotService'

const task = new URLSearchParams(window.location.search).has('taskRoot')
const ready = ref(!task)
const imageUrl = ref('')
const error = ref('')

onMounted(async () => {
  if (!task) return
  try {
    const source = await mapSource()
    if (source.kind === 'image') imageUrl.value = source.url
    else ready.value = true
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '任务地图加载失败'
  }
})
</script>

<template>
  <div class="app-shell">
    <header v-if="ready" class="map-title-card">
      <p>XIANGTAN UNIVERSITY</p>
      <h1>湘潭大学校园地图</h1>
      <span>站点需求预测 · V6 车辆配置</span>
    </header>
    <main class="app-main">
      <CampusMap v-if="ready" :task-mode="task" />
      <p v-else-if="error" role="alert">{{ error }}</p>
      <img v-else-if="imageUrl" class="task-preview" :src="imageUrl" alt="校园配车地图"
        @error="error = '任务目录中找不到可显示的地图快照或历史图片'" />
      <p v-else role="status">正在读取任务地图</p>
    </main>
  </div>
</template>

<style scoped>
.task-preview { display: block; width: 100%; height: 100%; object-fit: contain; }
</style>
