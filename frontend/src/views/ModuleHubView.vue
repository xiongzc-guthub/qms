<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Grid, Rank } from '@element-plus/icons-vue'
import { useRoute } from 'vue-router'
import { cardLabel, layoutBlockKey, navigationBlocks, useModuleNavigation } from '@/composables/useModuleNavigation'
import type { NavigationBlock } from '@/composables/useModuleNavigation'
import { moveInOrder, useLayoutPreferencesStore } from '@/stores/layoutPreferences'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const { groups } = useModuleNavigation()
const store = useUserStore()

const currentGroup = computed(() => groups.value.find((group) => group.code === route.params.moduleCode))
const layout = useLayoutPreferencesStore()
const blocks = computed(() => currentGroup.value ? navigationBlocks(currentGroup.value, store.menus) : [])
const dragging = ref<{ group: string; block: string; path: string }>()
const dropTarget = ref('')
const cardMime = 'application/x-qms-card'

function moveCard(block: NavigationBlock, from: string, to: string) {
  if (!currentGroup.value || !layout.editing || layout.saving) return
  const order = moveInOrder(block.children.map((card) => card.path), from, to)
  const card = block.children.find((entry) => entry.path === from)
  if (order && card) layout.setCards(layoutBlockKey(currentGroup.value.code, block.code), order,
    `「${card.name}」已移至「${block.name}」的第 ${order.indexOf(from) + 1} 位。`)
}
function nudgeCard(block: NavigationBlock, index: number, step: number) {
  const from = block.children[index], to = block.children[index + step]
  if (from && to) moveCard(block, from.path, to.path)
}
function startDrag(event: DragEvent, block: NavigationBlock, path: string) {
  if (!currentGroup.value || !layout.editing || layout.saving || !event.dataTransfer) { event.preventDefault(); return }
  dragging.value = { group: currentGroup.value.code, block: block.code, path }
  event.dataTransfer.setData(cardMime, path)
  event.dataTransfer.effectAllowed = 'move'
}
function accepts(block: NavigationBlock, path: string) {
  return layout.editing && !layout.saving && !!dragging.value && dragging.value.group === currentGroup.value?.code &&
    dragging.value.block === block.code && dragging.value.path !== path
}
function allowDrop(event: DragEvent, block: NavigationBlock, path: string) {
  if (!accepts(block, path) || !event.dataTransfer?.types.includes(cardMime)) { dropTarget.value = ''; return }
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
  dropTarget.value = path
}
function finishDrag() { dragging.value = undefined; dropTarget.value = '' }
function dropCard(event: DragEvent, block: NavigationBlock, path: string) {
  if (!accepts(block, path) || !dragging.value || event.dataTransfer?.getData(cardMime) !== dragging.value.path) return
  event.preventDefault()
  moveCard(block, dragging.value.path, path)
  finishDrag()
}
watch([() => route.params.moduleCode, () => layout.editing], finishDrag)
</script>

<template>
  <div class="module-hub">
    <header class="module-hub__header">
      <h1>功能入口</h1>
      <span v-if="layout.editing" class="module-hub__hint">布局编辑中 · 拖动卡片或用箭头调整组内顺序</span>
    </header>

    <section v-for="block in blocks" :key="block.code" class="module-hub__section" :aria-labelledby="`module-hub-${block.code}`">
      <h2 :id="`module-hub-${block.code}`" class="module-hub__title">{{ block.name }}</h2>
      <p v-if="!block.children.length" class="module-hub__empty">未启用</p>
      <ul v-else class="module-hub__grid">
        <li v-for="(item, index) in block.children" :key="item.id" class="module-hub__item"
          :class="{ 'is-dragging': dragging?.path === item.path, 'is-drop-target': dropTarget === item.path }"
          @dragover="allowDrop($event, block, item.path)" @drop="dropCard($event, block, item.path)">
          <div v-if="layout.editing" class="module-hub__card module-hub__card--edit" :title="cardLabel(item.path, item.name)" :draggable="!layout.saving"
            @dragstart="startDrag($event, block, item.path)" @dragend="finishDrag">
            <Rank aria-hidden="true" class="module-hub__icon" />
            <span class="module-hub__label">{{ cardLabel(item.path, item.name) }}</span>
            <div class="module-hub__moves">
              <button type="button" :disabled="layout.saving" :aria-disabled="index === 0 || undefined" :title="`前移${item.name}`"
                :aria-label="`前移${cardLabel(item.path, item.name)}`" @click="nudgeCard(block, index, -1)"><ArrowLeft /></button>
              <button type="button" :disabled="layout.saving" :aria-disabled="index === block.children.length - 1 || undefined" :title="`后移${item.name}`"
                :aria-label="`后移${cardLabel(item.path, item.name)}`" @click="nudgeCard(block, index, 1)"><ArrowRight /></button>
            </div>
          </div>
          <router-link v-else :to="item.path" :title="cardLabel(item.path, item.name)" class="module-hub__card">
            <Grid aria-hidden="true" class="module-hub__icon" />
            <span class="module-hub__label">{{ cardLabel(item.path, item.name) }}</span>
          </router-link>
        </li>
      </ul>
    </section>

    <el-empty v-if="!currentGroup" description="未找到可访问的类别，请从左侧选择类别" :image-size="72" />
  </div>
</template>

<style scoped>
.module-hub {
  --module-hub-padding: clamp(12px, 2vw, 24px);
  min-height: 100%;
  background: var(--el-bg-color);
}

.module-hub__empty { margin: 0; color: var(--el-text-color-secondary); font-size: 13px; }

.module-hub__header {
  padding-inline: var(--module-hub-padding);
  border-bottom: 1px solid var(--el-border-color-light);
}


.module-hub__header h1 {
  display: inline-block;
  margin: 0;
  padding: 10px 0 8px;
  border-bottom: 3px solid var(--el-color-primary);
  color: var(--el-color-primary-dark-2);
  font-size: 15px;
  font-weight: 500;
  line-height: 20px;
}

.module-hub__section {
  padding: 32px var(--module-hub-padding);
}

.module-hub__title {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 14px;
  font-weight: 400;
  line-height: 20px;
  overflow-wrap: anywhere;
}

.module-hub__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, min(100%, 220px));
  gap: 12px 20px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.module-hub__card {
  display: flex;
  min-height: 56px;
  align-items: center;
  gap: 12px;
  box-sizing: border-box;
  padding: 0 16px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  color: var(--el-text-color-primary);
  font-size: 14px;
  text-decoration: none;
}

.module-hub__card:hover,
.module-hub__card:focus-visible {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.module-hub__card:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.module-hub__icon {
  width: 22px;
  height: 22px;
  flex: 0 0 auto;
  color: var(--el-color-primary);
}

.module-hub__hint { margin-inline-start: 12px; color: var(--el-text-color-secondary); font-size: 13px; }
.module-hub__card--edit { cursor: grab; gap: 8px; padding-inline: 9px; }
.module-hub__card--edit .module-hub__icon { width: 15px; height: 15px; }
.module-hub__card--edit .module-hub__label { flex: 1; }
.module-hub__moves { display: flex; flex: 0 0 auto; }
.module-hub__moves button { display: grid; place-items: center; width: 24px; height: 27px; padding: 4px; border-radius: 4px; border: 0; background: transparent; color: var(--el-text-color-secondary); cursor: pointer; }
.module-hub__moves svg { width: 15px; height: 15px; }
.module-hub__moves button:hover { background: var(--el-fill-color-dark); }
.module-hub__moves button:is([aria-disabled="true"], :disabled) { opacity: 0.35; cursor: default; }
.module-hub__moves button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.module-hub__item.is-dragging { opacity: 0.45; }
.module-hub__item.is-drop-target .module-hub__card { border-color: var(--el-color-primary); outline: 2px solid var(--el-color-primary); }

.module-hub__label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
