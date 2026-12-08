import type { LocationQueryValue } from 'vue-router'
import type { MenuItem, UserInfo } from '@/api/auth'

export const pdaEntries = [
  { region: 'incoming', module: 'iqc', code: 'qc_iqc_execution.sampling', path: '/pda/sampling', desktop: '/qc/incoming/sampling', title: '来料取样', hint: '查批次，确认实取数量' },
  { region: 'incoming', module: 'iqc', code: 'qc_iqc_execution.inspection', path: '/pda/inspection', desktop: '/qc/incoming/inspection', title: '来料质量检验', hint: '录入样本结果并完结' },
] as const

export const isPdaPath = (path: string) => path === '/pda' || path.startsWith('/pda/')

export function pdaReturnTo(value: LocationQueryValue | LocationQueryValue[] | undefined) {
  // 登录返回只接受本站 PDA 路由，不接受任意地址。
  return typeof value === 'string' && /^\/pda(?:\/(?:sampling|inspection))?(?:\?[^#]*)?$/.test(value) ? value : undefined
}

export function visiblePdaEntries(user: UserInfo | null, menus: MenuItem[]) {
  return pdaEntries.filter(entry => user?.menu_codes?.includes(entry.code) && menus.some(item => item.code === entry.code))
}
