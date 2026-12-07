import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import request from '@/api/request'
import { useUserStore } from '@/stores/user'

export interface LayoutPreferences {
  modules: string[]
  cards: Record<string, string[]>
}

interface LayoutResponse { code: number; data: LayoutPreferences }
const endpoint = '/auth/layout/'
const emptyLayout = (): LayoutPreferences => ({ modules: [], cards: {} })
const copyLayout = (value: LayoutPreferences) => ({ modules: [...value.modules], cards: Object.fromEntries(Object.entries(value.cards).map(([key, paths]) => [key, [...paths]])) })

export function sortByPreference<T>(items: T[], preferred: string[] | undefined, keyOf: (item: T) => string) {
  if (!preferred?.length) return items
  const rank = new Map(preferred.map((key, index) => [key, index]))
  return [...items].sort((a, b) => (rank.get(keyOf(a)) ?? Infinity) - (rank.get(keyOf(b)) ?? Infinity))
}

export function moveInOrder(items: string[], from: string, to: string) {
  const source = items.indexOf(from), target = items.indexOf(to)
  if (source < 0 || target < 0 || source === target) return null
  const result = [...items]
  result.splice(source, 1)
  result.splice(target, 0, from)
  return result
}

export const useLayoutPreferencesStore = defineStore('layoutPreferences', () => {
  const user = useUserStore()
  const account = computed(() => user.token && user.user ? `${user.user.id}:${user.token}` : '')
  const preferences = ref(emptyLayout())
  const draft = ref<LayoutPreferences | null>(null)
  const resetPending = ref(false)
  const loading = ref(false)
  const loaded = ref(false)
  const saving = ref(false)
  const error = ref('')
  const announcement = ref('')
  let activeRequest: AbortController | undefined
  const editing = computed(() => draft.value !== null)
  const order = computed(() => draft.value ?? preferences.value)

  async function load() {
    if (!account.value || loading.value || saving.value) return
    const owner = account.value
    const job = new AbortController()
    activeRequest = job
    error.value = ''
    loading.value = true
    try {
      const response = await request.get<unknown, LayoutResponse>(endpoint, { signal: job.signal })
      if (job.signal.aborted || owner !== account.value) return
      preferences.value = copyLayout(response.data)
      loaded.value = true
    } catch {
      if (!job.signal.aborted && owner === account.value) error.value = '个人布局加载失败，再点布局图标可重试。'
    } finally {
      if (!job.signal.aborted && owner === account.value) loading.value = false
    }
  }

  watch(account, (owner) => {
    activeRequest?.abort()
    preferences.value = emptyLayout()
    draft.value = null
    resetPending.value = false
    loading.value = false
    loaded.value = false
    saving.value = false
    error.value = ''
    announcement.value = ''
    // Auth actions may set token and user separately; only load once the pair settles.
    if (owner) queueMicrotask(() => { if (account.value === owner) void load() })
  }, { immediate: true, flush: 'sync' })

  function begin() {
    if (!account.value || !loaded.value || saving.value) return
    draft.value ??= copyLayout(preferences.value)
    error.value = ''
  }
  function cancel() {
    if (saving.value) return
    draft.value = null
    resetPending.value = false
    error.value = ''
    announcement.value = ''
  }
  function reset() {
    if (!draft.value || saving.value) return
    draft.value = emptyLayout()
    resetPending.value = true
    error.value = ''
    announcement.value = '已预览默认布局，保存后才会生效。'
  }
  function setModules(order: string[], message: string) {
    if (!draft.value || saving.value) return
    draft.value.modules = order
    resetPending.value = false
    announcement.value = message
  }
  function setCards(key: string, order: string[], message: string) {
    if (!draft.value || saving.value) return
    draft.value.cards[key] = order
    resetPending.value = false
    announcement.value = message
  }
  async function save(allowed: LayoutPreferences) {
    if (!draft.value || saving.value || !account.value) return false
    const owner = account.value
    const job = new AbortController()
    activeRequest = job
    const payload = {
      modules: [...new Set(draft.value.modules.filter((code) => allowed.modules.includes(code)))],
      cards: Object.fromEntries(Object.entries(draft.value.cards).flatMap(([key, paths]) => {
        const selected = [...new Set(paths.filter((path) => allowed.cards[key]?.includes(path)))]
        return selected.length ? [[key, selected]] : []
      })),
    }
    error.value = ''
    saving.value = true
    try {
      const response = resetPending.value
        ? await request.delete<unknown, LayoutResponse>(endpoint, { signal: job.signal })
        : await request.put<unknown, LayoutResponse>(endpoint, payload, { signal: job.signal })
      if (job.signal.aborted || owner !== account.value) return false
      preferences.value = copyLayout(response.data)
      draft.value = null
      resetPending.value = false
      announcement.value = '个人布局已保存。'
      return true
    } catch {
      if (!job.signal.aborted && owner === account.value) error.value = '个人布局保存失败，调整仍保留，可重试。'
      return false
    } finally {
      if (!job.signal.aborted && owner === account.value) saving.value = false
    }
  }

  return { editing, order, loading, loaded, saving, error, announcement, load, begin, cancel, reset, setModules, setCards, save }
})
