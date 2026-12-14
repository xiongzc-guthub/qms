import { computed, onMounted, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { deleteColumnPreference, listColumnPreferences, saveColumnPreference } from '@/api/columnPreference'

/** 只有可配置的业务列写在这里；序号、操作等固定列不要在表格里循环。 */
export interface TableColumnDefinition {
  key: string
  label: string
  width?: number
  minWidth?: number
  visible?: boolean
}

export type TableColumn<T extends TableColumnDefinition = TableColumnDefinition> = T & {
  /** 表头显示的名称；未改过时等于默认名称。 */
  label: string
  visible: boolean
}

export interface ColumnSetting {
  key: string
  label: string
  visible: boolean
}

export interface UseTableColumnsOptions<T extends TableColumnDefinition> {
  /** 登录账号；为空时只在本机临时生效，登录后以账号配置为准。 */
  accountKey: MaybeRefOrGetter<string | number | null | undefined>
  pageKey: MaybeRefOrGetter<string>
  columns: MaybeRefOrGetter<readonly T[]>
}

/** 本机缓存只用于首屏预填，权威数据在后端账号配置。 */
const CACHE_PREFIX = 'qms:table-columns:v2:'

function sanitize(value: unknown): ColumnSetting[] {
  if (!Array.isArray(value)) return []
  const seen = new Set<string>()
  const rows: ColumnSetting[] = []
  for (const entry of value) {
    if (!entry || typeof entry !== 'object') continue
    const { key, label, visible } = entry as Record<string, unknown>
    if (typeof key !== 'string' || !key || seen.has(key)) continue
    seen.add(key)
    rows.push({ key, label: typeof label === 'string' && label ? label.slice(0, 64) : key, visible: visible !== false })
  }
  return rows.slice(0, 200)
}

function readCache(key: string): ColumnSetting[] {
  try {
    return sanitize(JSON.parse(window.localStorage.getItem(key) ?? 'null'))
  } catch {
    return []
  }
}

function writeCache(key: string, rows: ColumnSetting[]) {
  try {
    if (rows.length) window.localStorage.setItem(key, JSON.stringify(rows))
    else window.localStorage.removeItem(key)
  } catch {
    // 浏览器缓存被禁用或已满时不影响账号保存，仅影响首屏预填。
  }
}

export function useTableColumns<T extends TableColumnDefinition>(options: UseTableColumnsOptions<T>) {
  const storageKey = computed(() => {
    const account = toValue(options.accountKey)
    const page = toValue(options.pageKey)
    return account == null || account === '' || !page ? null : `${CACHE_PREFIX}${String(account)}:${page}`
  })

  const saved = ref<ColumnSetting[]>([])
  const loading = ref(false)
  const saving = ref(false)
  const failed = ref('')
  let sequence = 0

  function applySaved(rows: unknown) {
    saved.value = sanitize(rows)
  }

  async function refresh() {
    const page = toValue(options.pageKey)
    const token = ++sequence
    if (!toValue(options.accountKey) || !page) return
    loading.value = true
    try {
      // request.ts 的响应拦截器已解包到 {code,data}，这里仍做防御性读取。
      const response = (await listColumnPreferences()) as unknown as { data?: { items?: { page_key?: string; columns?: unknown }[] } }
      const record = response?.data?.items?.find((item) => item.page_key === page)
      if (token !== sequence) return
      applySaved((record?.columns ?? []) as ColumnSetting[])
      if (storageKey.value) writeCache(storageKey.value, saved.value)
      failed.value = ''
    } catch {
      if (token === sequence) failed.value = '账号列设置读取失败，当前按默认列显示。'
    } finally {
      if (token === sequence) loading.value = false
    }
  }

  onMounted(() => {
    const key = storageKey.value
    saved.value = key ? readCache(key) : []
    void refresh()
  })

  watch(storageKey, (next) => {
    if (!next) return
    saved.value = readCache(next)
    void refresh()
  })

  const columns = computed<readonly TableColumn<T>[]>(() => {
    const base = toValue(options.columns) as readonly T[]
    const byKey = new Map(base.map((col) => [col.key, col]))
    const result: TableColumn<T>[] = []
    for (const preference of saved.value) {
      const col = byKey.get(preference.key)
      if (!col) continue
      result.push({ ...col, label: preference.label || col.label, visible: preference.visible })
      byKey.delete(preference.key)
    }
    for (const col of byKey.values()) result.push({ ...col, label: col.label, visible: col.visible !== false })
    // 脏偏好或默认全隐藏时至少保留一列，避免空表。
    const first = result[0]
    if (first && !result.some((col) => col.visible)) first.visible = true
    return result
  })
  const visibleColumns = computed(() => columns.value.filter((col) => col.visible))

  function currentSnapshot(): ColumnSetting[] {
    return columns.value.map((col) => ({ key: col.key, label: col.label, visible: col.visible }))
  }

  /** 账号保存：整页一次提交，成功后回写缓存。 */
  async function apply(next: ColumnSetting[]) {
    const page = toValue(options.pageKey)
    const normalized = sanitize(next)
    if (!normalized.some((col) => col.visible)) throw new Error('column-preference-empty')
    if (!toValue(options.accountKey) || !page) {
      applySaved(normalized)
      if (storageKey.value) writeCache(storageKey.value, normalized)
      return
    }
    saving.value = true
    failed.value = ''
    try {
      await saveColumnPreference({ page_key: page, columns: normalized })
      applySaved(normalized)
      if (storageKey.value) writeCache(storageKey.value, normalized)
    } catch (error) {
      failed.value = '保存失败，请检查登录状态或稍后重试。'
      throw error
    } finally {
      saving.value = false
    }
  }

  async function setVisible(key: string, visible: boolean) {
    const next = currentSnapshot()
    const row = next.find((col) => col.key === key)
    if (!row || row.visible === visible) return
    if (!visible && next.filter((col) => col.visible).length <= 1) return
    row.visible = visible
    await apply(next)
  }

  /** 清掉该账号该页面的配置，回到默认列。 */
  async function reset() {
    const page = toValue(options.pageKey)
    if (storageKey.value) window.localStorage.removeItem(storageKey.value)
    if (toValue(options.accountKey) && page) {
      try {
        await deleteColumnPreference(page)
      } catch {
        failed.value = '恢复默认失败，请稍后重试。'
        throw new Error('column-preference-reset-failed')
      }
    }
    saved.value = []
  }

  return { columns, visibleColumns, apply, setVisible, reset, loading, saving, failed }
}

export type TableColumnSettingsController = ReturnType<typeof useTableColumns>