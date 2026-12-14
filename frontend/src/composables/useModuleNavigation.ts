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

export const pausedInspectionConfigPaths = new Set([
  '/qc/configuration/pqc/category-settings',
  '/qc/configuration/pqc/control-plans',
])

const executionCategories = [
  '来料检', '过程检验', '完工检验', '末件检验', '发货检', '移库检', '销售退货检', '生产退料检', '超领退料检',
]

function inspectionManagement(id: number, children: MenuItem[]): NavigationGroup {
  return {
    id, code: 'qc_incoming', name: '检验管理', children,
    blocks: executionCategories.map((name, index) => ({
      // 保留来料卡片组原键，避免用户以前保存的卡片顺序失效。
      code: index === 0 ? 'qc_incoming' : `inspection-category-${index}`,
      name, children: index === 0 ? children.filter((menu) => menu.path.startsWith('/qc/incoming/'))
        : index === 1 ? children.filter((menu) => ['qc_process_sampling', 'qc_process_inspection'].includes(menu.code))
          : index === 2 ? children.filter((menu) => ['qc_finished_receipt_register', 'qc_finished_receipt_sampling', 'qc_finished_receipt_inspection'].includes(menu.code))
            : index === 3 ? children.filter((menu) => ['qc_last_piece_sampling', 'qc_last_piece_inspection'].includes(menu.code))
              : index === 4 ? children.filter((menu) => ['qc_shipment_register', 'qc_shipment_sampling', 'qc_shipment_inspection'].includes(menu.code))
                : index === 5 ? children.filter((menu) => ['qc_transfer_register', 'qc_transfer_sampling', 'qc_transfer_inspection'].includes(menu.code))
                  : index === 6 ? children.filter((menu) => ['qc_sales_return_register', 'qc_sales_return_sampling', 'qc_sales_return_inspection'].includes(menu.code))
                    : index === 7 ? children.filter((menu) => ['qc_production_return_register', 'qc_production_return_sampling', 'qc_production_return_inspection'].includes(menu.code)) : [],
    })),
  }
}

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

// 系统管理按业务再分组：用户管理（用户/角色/菜单）与接口管理（接口配置/调试/监控）。
const SYSTEM_BLOCKS: { code: string; name: string; paths?: string[]; codes?: string[] }[] = [
  { code: 'sys_users', name: '用户管理', codes: ['sys.1', 'sys.2', 'sys.3'] },
  { code: 'sys_integration', name: '接口管理', codes: ['sys.integration.config', 'sys.integration.debug', 'sys.integration.monitor'] },
]
// 接口管理三个入口共用 /sys/integration 前缀，卡片名按路径顺序匹配。
const SYSTEM_PATH_LABELS: [string, string][] = [
  ['/sys/integration/debug', '接口调试'],
  ['/sys/integration/monitor', '接口监控'],
  ['/sys/integration', '接口配置'],
]

export function navigationBlocks(group: NavigationGroup, allMenus: MenuItem[] = []): NavigationBlock[] {
  const menus = allMenus.length ? allMenus : group.children
  const tops = menus.filter((menu) => !menu.parent)
  const byOrder = (a: MenuItem, b: MenuItem) => a.sort - b.sort || a.id - b.id
  if (group.code === 'sys') {
    // 服务端把接口管理作为二级菜单返回，其子菜单不在 group.children 里，需要按父子关系收拢。
    const integrationParent = menus.find((menu) => menu.code === 'sys.integration')
    const descendants = integrationParent
      ? menus.filter((menu) => menu.parent === integrationParent.id && menu.path).sort(byOrder)
      : []
    const blocks = SYSTEM_BLOCKS.map(({ code, name, codes }) => ({
      code, name,
      children: code === 'sys_integration' && descendants.length ? descendants
        : group.children.filter((child) => codes?.includes(child.code ?? '')),
    })).filter((block) => block.children.length)
    // 接口管理父级菜单本身就是「接口配置」入口，不应重复出现在其他分组。
    const covered = new Set(blocks.flatMap((block) => block.children.map((child) => child.id)))
    const rest = group.children.filter((child) => !covered.has(child.id) && child.id !== integrationParent?.id)
    if (rest.length) blocks.push({ code: 'sys_other', name: '其他系统功能', children: rest })
    return blocks
  }
  return group.blocks ?? [{ code: group.code, name: group.name, children: group.children }]
}

/** 卡片显示名：同一个菜单编码在系统管理里允许用更贴合业务的叫法。 */
export function cardLabel(path: string, fallback: string) {
  return SYSTEM_PATH_LABELS.find(([prefix]) => path === prefix || path.startsWith(`${prefix}/`))?.[1] ?? fallback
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
    const childrenOf = (id: number) => menus.filter((child) => child.parent === id && child.path && !pausedInspectionConfigPaths.has(child.path)).sort(byOrder)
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
          result.push(inspectionManagement(previousIncoming[0]!.id, previousIncoming))
        }
        continue
      }
      const children = childrenOf(top.id)
      if (children.length) result.push(top.code === 'qc_incoming'
        ? inspectionManagement(top.id, children)
        : { id: top.id, code: top.code, name: moduleLabels[top.code] ?? top.name, children })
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
