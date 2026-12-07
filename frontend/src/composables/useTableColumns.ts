import { computed, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'

/** Only configurable business columns belong here; render fixed action columns separately. */
export interface TableColumnDefinition {
  key: string
  label: string
  width?: number
  visible?: boolean
}

export type TableColumn<T extends TableColumnDefinition = TableColumnDefinition> = T & {
  visible: boolean
}

export interface UseTableColumnsOptions<T extends TableColumnDefinition> {
  accountKey: MaybeRefOrGetter<string | number | null | undefined>
  pageKey: MaybeRefOrGetter<string>
  columns: MaybeRefOrGetter<readonly T[]>
}

interface ColumnPreference {
  key: string
  visible: boolean
  width?: number
}

export const TABLE_COLUMN_MIN_WIDTH = 40
export const TABLE_COLUMN_MAX_WIDTH = 2000

function normalizeWidth(width: unknown): number | undefined {
  if (typeof width !== 'number' || !Number.isFinite(width) || width <= 0) return undefined
  return Math.min(TABLE_COLUMN_MAX_WIDTH, Math.max(TABLE_COLUMN_MIN_WIDTH, Math.round(width)))
}

function loadPreferences(key: string | null): ColumnPreference[] {
  if (!key) return []
  try {
    const stored: unknown = JSON.parse(window.localStorage.getItem(key) ?? 'null')
    if (!Array.isArray(stored)) return []
    return stored.flatMap((entry): ColumnPreference[] => {
      if (!entry || typeof entry.key !== 'string' || typeof entry.visible !== 'boolean') return []
      return [{ key: entry.key, visible: entry.visible, width: normalizeWidth(entry.width) }]
    })
  } catch {
    return []
  }
}

export function useTableColumns<T extends TableColumnDefinition>(options: UseTableColumnsOptions<T>) {
  const storageKey = computed(() => {
    const account = toValue(options.accountKey)
    const page = toValue(options.pageKey)
    return account == null || account === '' || !page
      ? null
      : `qms:table-columns:v1:${JSON.stringify([String(account), page])}`
  })

  const preferences = shallowRef<ColumnPreference[]>([])
  watch(storageKey, (key) => { preferences.value = loadPreferences(key) }, { immediate: true, flush: 'sync' })

  function persist(next: ColumnPreference[]) {
    preferences.value = next
    const key = storageKey.value
    if (!key) return
    try {
      if (next.length) window.localStorage.setItem(key, JSON.stringify(next))
      else window.localStorage.removeItem(key)
    } catch {
      // Storage can be blocked or full; keep the settings usable in this instance.
    }
  }

  const columns = computed<readonly TableColumn<T>[]>(() => {
    const defaults = new Map(toValue(options.columns).map((col) => [col.key, col]))
    const result: TableColumn<T>[] = []
    for (const saved of preferences.value) {
      const col = defaults.get(saved.key)
      if (!col) continue
      result.push({ ...col, visible: saved.visible, width: saved.width ?? col.width })
      defaults.delete(saved.key)
    }
    for (const col of defaults.values()) result.push({ ...col, visible: col.visible !== false })
    // Protect against stale/malformed preferences and an all-hidden default configuration.
    const first = result[0]
    if (first && !result.some((col) => col.visible)) first.visible = true
    return result
  })
  const visibleColumns = computed(() => columns.value.filter((col) => col.visible))

  function snapshot(): ColumnPreference[] {
    const byKey = new Map(preferences.value.map((col) => [col.key, col]))
    return columns.value.map(({ key, visible }) => ({ key, visible, width: byKey.get(key)?.width }))
  }

  function setVisible(key: string, visible: boolean) {
    const next = snapshot()
    const current = next.find((col) => col.key === key)
    if (!current || current.visible === visible || (!visible && visibleColumns.value.length <= 1)) return
    current.visible = visible
    persist(next)
  }

  function moveColumn(key: string, direction: 'up' | 'down') {
    const next = snapshot()
    const index = next.findIndex((col) => col.key === key)
    const target = index + (direction === 'up' ? -1 : 1)
    if (index < 0 || target < 0 || target >= next.length) return
    const [current] = next.splice(index, 1)
    if (!current) return
    next.splice(target, 0, current)
    persist(next)
  }

  /** null/undefined removes the override and returns the column to its default width. */
  function setWidth(key: string, width: number | null | undefined) {
    const normalized = normalizeWidth(width)
    if (width != null && normalized === undefined) return
    const next = snapshot()
    const current = next.find((col) => col.key === key)
    if (!current || current.width === normalized) return
    current.width = normalized
    persist(next)
  }

  function reset() {
    persist([])
  }

  return { columns, visibleColumns, setVisible, moveColumn, setWidth, reset }
}

export type TableColumnSettingsController = ReturnType<typeof useTableColumns>
