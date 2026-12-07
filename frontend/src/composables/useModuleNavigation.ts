import { computed } from 'vue'
import type { MenuItem } from '@/api/auth'
import { useUserStore } from '@/stores/user'
import { sortByPreference, useLayoutPreferencesStore } from '@/stores/layoutPreferences'

// 只改变界面称呼；保留服务端菜单编码、角色授权和业务路由。
const moduleLabels: Record<string, string> = { qc_scrap: '确认管理' }
const inspectionBlocks = [
  { code: 'qc_definitions', name: '检验基础定义' },
  { code: 'qc_iqc_config', name: '来料检验（IQC）' },
  { code: 'qc_pqc_config', name: '过程检验（PQC）' },
]
export const consolidatedInspectionCodes = inspectionBlocks.map((block) => block.code)

export interface NavigationBlock {
  code: string
  name: string
  children: MenuItem[]
}

export interface NavigationGroup {
  id: number
  code: string
  name: string
  children: MenuItem[]
  blocks?: NavigationBlock[]
}

export function modulePath(code: string) {
  return `/modules/${encodeURIComponent(code)}`
}

export function navigationBlocks(group: NavigationGroup): NavigationBlock[] {
  return group.blocks ?? [{ code: group.code, name: group.name, children: group.children }]
}

export function layoutBlockKey(groupCode: string, blockCode: string) {
  return `${groupCode}:${blockCode}`
}

export function useModuleNavigation() {
  const store = useUserStore()
  const layout = useLayoutPreferencesStore()
  const authorizedGroups = computed(() => {
    const menus = store.menus
    const byOrder = (a: MenuItem, b: MenuItem) => a.sort - b.sort || a.id - b.id
    const tops = menus.filter((menu) => !menu.parent).sort(byOrder)
    const childrenOf = (id: number) => menus.filter((child) => child.parent === id && child.path).sort(byOrder)
    const isIncomingExecution = (menu: MenuItem) => menu.path?.startsWith('/qc/incoming/')
    const blocks = inspectionBlocks.flatMap(({ code, name }) => {
      const parent = tops.find((menu) => menu.code === code)
      const children = parent ? childrenOf(parent.id).filter((menu) => !isIncomingExecution(menu)) : []
      return children.length ? [{ code, name, children }] : []
    })
    const incomingParent = tops.find((menu) => menu.code === 'qc_incoming')
    const previousIncomingParent = incomingParent ? undefined : tops.find((menu) => menu.code === 'qc_iqc_config')
    const previousIncoming = previousIncomingParent ? childrenOf(previousIncomingParent.id).filter(isIncomingExecution) : []
    const oldQuality = tops.find((menu) => menu.code === 'qc_plan')
    const base = tops.find((menu) => childrenOf(menu.id).some((child) => child.path === '/md/material'))
    const result: NavigationGroup[] = []
    let qualityAdded = false
    for (const top of tops) {
      if (top.code === 'qc_plan' || consolidatedInspectionCodes.includes(top.code)) {
        if (!qualityAdded && blocks.length) {
          result.push({ id: (oldQuality ?? top).id, code: 'qc_plan', name: '质检配置', blocks,
            children: blocks.flatMap((block) => block.children) })
          qualityAdded = true
        }
        if (top.id === previousIncomingParent?.id && previousIncoming.length) {
          result.push({ id: previousIncoming[0]!.id, code: 'qc_incoming', name: '来料检验', children: previousIncoming })
        }
        continue
      }
      const children = childrenOf(top.id)
      if (children.length) result.push({ id: top.id, code: top.code, name: moduleLabels[top.code] ?? top.name, children })
    }
    if (base) result.sort((a, b) => Number(b.id === base.id) - Number(a.id === base.id))
    return result
  })
  const allowedLayout = computed(() => ({
    modules: [...new Set(authorizedGroups.value.map((group) => group.code))],
    cards: Object.fromEntries(authorizedGroups.value.flatMap((group) => navigationBlocks(group).map((block) => [
      layoutBlockKey(group.code, block.code), [...new Set(block.children.map((child) => child.path))],
    ]))),
  }))
  const groups = computed(() => sortByPreference(authorizedGroups.value, layout.order.modules, (group) => group.code).map((group) => {
    const blocks = navigationBlocks(group).map((block) => ({
      ...block,
      children: sortByPreference(block.children, layout.order.cards[layoutBlockKey(group.code, block.code)], (child) => child.path),
    }))
    return { ...group, blocks, children: blocks.flatMap((block) => block.children) }
  }))
  return { groups, allowedLayout }
}
