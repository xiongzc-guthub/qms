<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const route = useRoute()
const router = useRouter()
const track = ref<HTMLElement>()
const ruler = ref<HTMLElement>()
const homeButton = ref<HTMLButtonElement>()
const moreButton = ref<HTMLButtonElement>()
const overflowList = ref<HTMLUListElement>()
const overflowOpen = ref(false)
const visibleCount = ref(0)

const visibleTabs = computed(() => store.tabs.slice(0, visibleCount.value))
const overflowTabs = computed(() => store.tabs.slice(visibleCount.value))
const activeOverflowTab = computed(() => overflowTabs.value.find((tab) => tab.path === route.path))

let resizeObserver: ResizeObserver | undefined

function measure() {
  if (!track.value || !ruler.value) return
  const [home, more, ...tabs] = Array.from(ruler.value.children)
  const gap = parseFloat(getComputedStyle(track.value).columnGap) || 0
  const available = track.value.getBoundingClientRect().width
  const homeWidth = home.getBoundingClientRect().width
  const widths = tabs.map((tab) => tab.getBoundingClientRect().width + gap)

  if (homeWidth + widths.reduce((a, b) => a + b, 0) <= available) {
    visibleCount.value = tabs.length
    return
  }

  // Keep the prefix in opening order and reserve room for the overflow trigger.
  let remaining = available - homeWidth - gap - more.getBoundingClientRect().width
  let fit = 0
  for (const width of widths) {
    if (width > remaining) break
    remaining -= width
    fit++
  }
  visibleCount.value = fit
}

onMounted(() => {
  measure()
  resizeObserver = new ResizeObserver(measure)
  if (track.value) resizeObserver.observe(track.value)
  if (ruler.value) resizeObserver.observe(ruler.value)
})
onBeforeUnmount(() => resizeObserver?.disconnect())
watch(() => store.tabs.map(({ title }) => title), measure, { flush: 'post' })

function activate(path: string) {
  router.push(path)
}

function close(path: string) {
  store.closeTab(path)
  if (route.path === path) {
    const next = store.tabs[store.tabs.length - 1]
    router.push(next ? next.path : '/home')
  }
}

function focusOverflowTab(index = 0) {
  const buttons = overflowList.value?.querySelectorAll<HTMLButtonElement>('.overflow-tabs__activate')
  if (buttons?.length) buttons[Math.min(index, buttons.length - 1)].focus()
}

function hideOverflow(hide: () => void) {
  hide()
  moreButton.value?.focus()
}

async function closeOverflow(path: string, index: number) {
  close(path)
  // The next row may become visible in the main bar after a close.
  await nextTick()
  await nextTick()
  if (overflowTabs.value.length) focusOverflowTab(index)
  else (track.value?.querySelector<HTMLButtonElement>('.tab-pill:last-child .tab-pill__activate') ?? homeButton.value)?.focus()
}
</script>

<template>
  <div class="qms-tabs capsule-tabs">
    <nav ref="track" class="capsule-tabs__track" aria-label="已打开的页面">
      <button
        ref="homeButton"
        type="button"
        class="qms-tab tab-pill"
        :class="{ 'is-active': route.path === '/home' }"
        :aria-current="route.path === '/home' ? 'page' : undefined"
        @click="activate('/home')"
      >工作台</button>
      <div
        v-for="tab in visibleTabs"
        :key="tab.path"
        class="qms-tab tab-pill"
        :class="{ 'is-active': route.path === tab.path }"
      >
        <button
          type="button"
          class="tab-pill__activate"
          :title="tab.title"
          :aria-current="route.path === tab.path ? 'page' : undefined"
          @click="activate(tab.path)"
        >{{ tab.title }}</button>
        <button type="button" class="tab-close" :aria-label="`关闭${tab.title}`" @click="close(tab.path)">×</button>
      </div>
      <el-popover
        v-if="overflowTabs.length"
        placement="bottom-end"
        trigger="click"
        role="dialog"
        width="min(288px, calc(100vw - 24px))"
        :show-arrow="false"
        @before-enter="overflowOpen = true"
        @after-enter="focusOverflowTab(Math.max(0, overflowTabs.findIndex((tab) => tab.path === route.path)))"
        @before-leave="overflowOpen = false"
      >
        <template #reference>
          <button
            ref="moreButton"
            type="button"
            class="qms-tab tab-pill tab-pill--more"
            :class="{ 'is-active': activeOverflowTab }"
            :aria-label="activeOverflowTab ? `更多页签，当前页面：${activeOverflowTab.title}` : '更多页签'"
            :aria-expanded="overflowOpen"
            aria-haspopup="dialog"
          >…</button>
        </template>
        <template #default="{ hide }">
          <ul ref="overflowList" class="overflow-tabs" aria-label="更多已打开的页面" @keydown.esc.stop="hideOverflow(hide)">
            <li v-for="(tab, index) in overflowTabs" :key="tab.path" class="overflow-tabs__row" :class="{ 'is-active': route.path === tab.path }">
              <button
                type="button"
                class="overflow-tabs__activate"
                :title="tab.title"
                :aria-current="route.path === tab.path ? 'page' : undefined"
                @click="activate(tab.path); hideOverflow(hide)"
              >{{ tab.title }}</button>
              <button type="button" class="tab-close" :aria-label="`关闭${tab.title}`" @click="closeOverflow(tab.path, index)">×</button>
            </li>
          </ul>
        </template>
      </el-popover>
    </nav>
    <!-- Offscreen ruler uses the same pills so labels, fonts and close controls count toward width. -->
    <div class="capsule-tabs__measure" aria-hidden="true">
      <div ref="ruler" class="capsule-tabs__ruler">
        <span class="qms-tab tab-pill">工作台</span>
        <span class="qms-tab tab-pill tab-pill--more">…</span>
        <span v-for="tab in store.tabs" :key="tab.path" class="qms-tab tab-pill">
          <span class="tab-pill__activate">{{ tab.title }}</span>
          <span class="tab-close">×</span>
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.qms-tabs.capsule-tabs {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  overflow: hidden;
  /* 把搜索框前的空间留给页签，只保留必要的两侧间距。 */
  padding-inline: 4px;
}

.capsule-tabs__track {
  display: flex;
  flex: 1 1 100%;
  min-width: 0;
  align-items: center;
  gap: 6px;
}

.capsule-tabs__measure {
  position: absolute;
  inset: 0;
  overflow: hidden;
  visibility: hidden;
  pointer-events: none;
}

.capsule-tabs__ruler {
  display: flex;
  width: max-content;
}

.qms-tab.tab-pill {
  box-sizing: border-box;
  flex: 0 0 auto;
  height: 30px;
  gap: 4px;
  border: 0;
  padding: 0 9px;
  font: inherit;
  font-size: 14px;
}

.qms-tab.tab-pill--more {
  justify-content: center;
  margin-inline-start: auto;
  width: 34px;
  padding: 0;
  font-weight: 600;
}

.tab-pill__activate,
.overflow-tabs__activate,
.tab-close {
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.tab-pill__activate {
  display: inline-flex;
  align-items: center;
  height: 100%;
}

.tab-close {
  display: inline-grid;
  flex: 0 0 20px;
  width: 20px;
  height: 20px;
  place-items: center;
  border-radius: 50%;
  font-size: 15px;
  line-height: 1;
}

.tab-close:hover {
  background: rgba(127, 127, 127, 0.18);
}

.tab-pill__activate:focus-visible,
.tab-pill--more:focus-visible,
.tab-close:focus-visible,
.overflow-tabs__activate:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}

.overflow-tabs {
  display: grid;
  gap: 2px;
  max-height: min(320px, 55vh);
  overflow-y: auto;
  padding: 0;
  margin: 0;
  list-style: none;
}

.overflow-tabs__row {
  display: flex;
  min-width: 0;
  min-height: 32px;
  align-items: center;
  gap: 4px;
  padding-inline-end: 6px;
  border-radius: 4px;
}

.overflow-tabs__row:hover {
  background: var(--el-fill-color-light);
}

.overflow-tabs__row.is-active {
  color: var(--el-color-primary-dark-2);
  background: var(--el-color-primary-light-9);
  font-weight: 600;
}

.overflow-tabs__activate {
  flex: 1;
  min-width: 0;
  align-self: stretch;
  overflow: hidden;
  padding: 0 8px;
  text-align: start;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>