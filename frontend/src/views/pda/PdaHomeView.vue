<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Box, CircleCheck } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { visiblePdaEntries } from '@/composables/usePdaAccess'

const route = useRoute()
const store = useUserStore()
const structure = [
  { id: 'incoming', title: '来料作业区', modules: [{ id: 'iqc', title: '来料检验' }] },
] as const
const regions = computed(() => {
  const entries = visiblePdaEntries(store.user, store.menus)
  return structure.map(region => ({ ...region, modules: region.modules.map(module => ({
    ...module, entries: entries.filter(entry => entry.region === region.id && entry.module === module.id),
  })).filter(module => module.entries.length) })).filter(region => region.modules.length)
})
const identity = computed(() => store.user?.name || store.user?.username)
</script>

<template>
  <section class="pda-home" aria-label="PDA 功能首页">
    <div class="pda-home__intro">
      <h2>作业工作台</h2>
      <p v-if="identity" class="pda-home__identity"><span>当前账号</span><strong>{{ identity }}</strong></p>
    </div>
    <p v-if="route.query.denied === '1'" class="pda-home__notice" role="alert">当前账号无权限进入该作业，请联系管理员。</p>
    <p v-if="!regions.length" class="pda-home__notice">当前账号没有可用的 PDA 作业。</p>
    <section v-for="region in regions" :key="region.id" class="pda-home__region" :aria-labelledby="`pda-region-${region.id}`">
      <h2 :id="`pda-region-${region.id}`">{{ region.title }}</h2>
      <section v-for="module in region.modules" :key="module.id" class="pda-home__module" :aria-labelledby="`pda-module-${module.id}`">
        <h3 :id="`pda-module-${module.id}`">{{ module.title }}</h3>
        <div class="pda-home__actions">
          <RouterLink v-for="entry in module.entries" :key="entry.code" :to="entry.path" class="pda-home__action">
            <component :is="entry.path === '/pda/sampling' ? Box : CircleCheck" class="pda-home__icon" aria-hidden="true" />
            <strong>{{ entry.title }}</strong>
          </RouterLink>
        </div>
      </section>
    </section>
  </section>
</template>

<style scoped>
.pda-home__intro { display: flex; align-items: start; justify-content: space-between; gap: 16px; padding: 13px 3px 18px; }
.pda-home h2, .pda-home h3 { margin: 0; min-width: 0; overflow-wrap: break-word; }
.pda-home__intro h2 { font-size: 24px; }
.pda-home__intro p { margin: 4px 0 0; font-size: 14px; color: var(--pda-muted); }
.pda-home__identity { text-align: end; max-width: 43%; }
.pda-home__identity strong { display: block; color: var(--pda-ink); font-size: 14px; overflow-wrap: anywhere; }
.pda-home__notice { padding: 11px 12px; background: var(--pda-warning-bg); color: var(--pda-warning); }
.pda-home__region { border-top: 3px solid var(--pda-blue); background: var(--pda-surface); border-radius: 4px; }
.pda-home__region > h2 { padding: 12px; font-size: 17px; border-bottom: 1px solid var(--pda-line); }
.pda-home__module { padding: 11px 12px 14px; }
.pda-home__module + .pda-home__module { border-top: 1px solid var(--pda-line); }
.pda-home__module h3 { font-size: 14px; color: var(--pda-muted); margin-bottom: 9px; }
.pda-home__actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.pda-home__action { display: grid; align-content: start; gap: 5px; padding: 11px; min-height: 64px; border: 1px solid var(--pda-line); border-radius: 4px; background: var(--pda-tint); color: var(--pda-blue-pressed); text-decoration: none; }
.pda-home__action:hover, .pda-home__action:active { border-color: var(--pda-blue); }
.pda-home__action strong { font-size: 16px; }
.pda-home__icon { width: 24px; height: 24px; }
</style>
