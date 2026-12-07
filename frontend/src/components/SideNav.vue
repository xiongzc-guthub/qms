<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowUp, Bell, CircleCheck, Collection, Document, HomeFilled, List, Rank, SetUp, Warning } from '@element-plus/icons-vue'
import { modulePath, useModuleNavigation } from '@/composables/useModuleNavigation'
import { moveInOrder, useLayoutPreferencesStore } from '@/stores/layoutPreferences'

const route = useRoute()
const { groups } = useModuleNavigation()
const layout = useLayoutPreferencesStore()
const dragging = ref('')
const dropTarget = ref('')
const moduleMime = 'application/x-qms-module'

function moveModule(from: string, to: string) {
  const order = moveInOrder(groups.value.map((group) => group.code), from, to)
  const group = groups.value.find((entry) => entry.code === from)
  if (order && group) layout.setModules(order, `「${group.name}」已移至第 ${order.indexOf(from) + 1} 位。`)
}
function nudgeModule(index: number, step: number) {
  const from = groups.value[index], to = groups.value[index + step]
  if (from && to) moveModule(from.code, to.code)
}
function startDrag(event: DragEvent, code: string) {
  if (!layout.editing || layout.saving || !event.dataTransfer) { event.preventDefault(); return }
  dragging.value = code
  event.dataTransfer.setData(moduleMime, code)
  event.dataTransfer.effectAllowed = 'move'
}
function allowDrop(event: DragEvent, code: string) {
  if (!dragging.value || dragging.value === code || !event.dataTransfer?.types.includes(moduleMime)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
  dropTarget.value = code
}
function finishDrag() { dragging.value = ''; dropTarget.value = '' }
function dropModule(event: DragEvent, code: string) {
  if (!dragging.value || event.dataTransfer?.getData(moduleMime) !== dragging.value) return
  event.preventDefault()
  moveModule(dragging.value, code)
  finishDrag()
}
watch(() => layout.editing, (editing) => { if (!editing) finishDrag() })
const icons = { qc_plan: SetUp, qc_order: Document, qc_defect: Warning, qc_scrap: CircleCheck,
  qc_problem: Warning, qc_audit: List, qc_warning: Bell, sys: SetUp }
const activeCode = computed(() => {
  if (route.name === 'module-hub') return route.params.moduleCode
  const paths = new Set([route.path, ...route.matched.map((record) => record.aliasOf?.path).filter(Boolean)])
  return groups.value.find((group) => group.children.some((child) => paths.has(child.path)))?.code
})
</script>

<template>
  <aside class="qms-sider">
    <nav aria-label="模块导航" class="module-nav">
      <RouterLink class="qms-menu-item" :class="{ 'is-active': route.path === '/home' }" to="/home">
        <el-icon><HomeFilled /></el-icon><span>工作台</span>
      </RouterLink>
      <p v-if="layout.editing" class="module-navigation-hint">模块顺序 · 拖动或用箭头</p>
      <div v-for="(group, index) in groups" :key="group.code" class="module-row"
        :class="{ 'is-editing': layout.editing, 'is-dragging': dragging === group.code, 'is-drop-target': dropTarget === group.code }"
        @dragover="allowDrop($event, group.code)" @drop="dropModule($event, group.code)">
        <span v-if="layout.editing" class="module-grip" aria-hidden="true" title="拖动模块" :draggable="!layout.saving"
          @dragstart="startDrag($event, group.code)" @dragend="finishDrag"><Rank /></span>
        <RouterLink class="qms-menu-item" :class="{ 'is-active': activeCode === group.code }"
          :to="modulePath(group.code)" :title="group.name" :draggable="false">
          <el-icon><component :is="icons[group.code as keyof typeof icons] ?? Collection" /></el-icon>
          <span>{{ group.name }}</span>
        </RouterLink>
        <div v-if="layout.editing" class="module-moves">
          <button type="button" :disabled="layout.saving" :aria-disabled="index === 0 || undefined" :title="`上移${group.name}`"
            :aria-label="`上移${group.name}`" @click="nudgeModule(index, -1)"><ArrowUp /></button>
          <button type="button" :disabled="layout.saving" :aria-disabled="index === groups.length - 1 || undefined" :title="`下移${group.name}`"
            :aria-label="`下移${group.name}`" @click="nudgeModule(index, 1)"><ArrowDown /></button>
        </div>
      </div>
    </nav>
  </aside>
</template>

<style scoped>
.qms-sider { background: #f2f3f5; }
.module-nav { display: grid; gap: 4px; }
.module-nav .qms-menu-item { text-decoration: none; gap: 12px; min-height: 38px; }
.module-nav .qms-menu-item:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.module-navigation-hint { margin: 3px 8px; color: var(--el-text-color-secondary); font-size: 12px; }
.module-row.is-editing { display: flex; align-items: center; gap: 3px; padding-inline: 6px; border-radius: 4px; }
.module-row.is-editing .qms-menu-item { flex: 1; min-width: 0; padding: 0 5px; margin-inline: 0; gap: 4px; }
.module-row .qms-menu-item span { overflow: hidden; text-overflow: ellipsis; }
.module-row.is-dragging { opacity: 0.45; }
.module-row.is-drop-target { box-shadow: inset 0 0 0 2px var(--el-color-primary); }
.module-moves { flex: 0 0 auto; display: flex; }
.module-grip, .module-moves button { display: grid; place-items: center; width: 22px; height: 26px; padding: 3px; border: 0; background: transparent; color: var(--el-text-color-secondary); }
.module-grip { flex: 0 0 auto; cursor: grab; }
.module-moves button { cursor: pointer; border-radius: 4px; }
.module-moves svg, .module-grip svg { width: 14px; height: 14px; }
.module-moves button:hover { background: var(--el-fill-color-dark); }
.module-moves button:is([aria-disabled="true"], :disabled) { opacity: 0.35; cursor: default; }
.module-moves button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
</style>
