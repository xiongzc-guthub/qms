import { createRouter, createWebHashHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { consolidatedInspectionCodes, modulePath } from '@/composables/useModuleNavigation'
import { isPdaPath, pdaEntries, pdaReturnTo, visiblePdaEntries } from '@/composables/usePdaAccess'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' },
    },
    {
      path: '/change-password',
      name: 'change-password',
      component: () => import('@/views/ChangePasswordView.vue'),
      meta: { title: '设置新密码' },
    },
    {
      path: '/pda',
      component: () => import('@/layouts/PdaLayout.vue'),
      children: [
        { path: '', name: 'pda-home', component: () => import('@/views/pda/PdaHomeView.vue'), meta: { title: 'PDA 来料检验' } },
        { path: 'sampling', name: 'pda-sampling', component: () => import('@/views/pda/PdaSamplingView.vue'), meta: { title: '来料取样', pdaMenu: pdaEntries[0].code } },
        { path: 'inspection', name: 'pda-inspection', component: () => import('@/views/pda/PdaInspectionView.vue'), meta: { title: '来料质量检验', pdaMenu: pdaEntries[1].code } },
      ],
    },
    {
      path: '/',
      component: () => import('@/layouts/DefaultLayout.vue'),
      children: [
        {
          path: '',
          redirect: '/home',
        },
        {
          path: 'home',
          name: 'home',
          component: () => import('@/views/HomeView.vue'),
          meta: { title: '工作台' },
        },
        {
          // 旧质检方案入口退役，数据和接口保留，旧书签回到新版配置入口。
          path: 'qc/plan/1',
          alias: '/qc/plan',
          redirect: modulePath('qc_plan'),
        },
        {
          // 物料主数据
          path: 'md/material',
          name: 'md-material',
          component: () => import('@/views/md/MaterialListView.vue'),
          meta: { title: '产品信息定义' },
        },
        {
          // 缺陷原因库
          path: 'qc/defect-reason',
          name: 'qc-defect-reason',
          component: () => import('@/views/qc/DefectReasonView.vue'),
          meta: { title: '缺陷原因维护' },
        },
        {
          // 点检项目改由质检配置维护，旧书签返回配置入口。
          path: 'qc/plan/2',
          alias: '/qc/item-library',
          redirect: modulePath('qc_plan'),
        },
        {
          path: 'qc/plan/3',
          redirect: modulePath('qc_plan'),
        },
        {
          path: 'qc/order/:oldPath(.*)*',
          redirect: '/home',
        },
        {
          path: 'modules/qc_order',
          redirect: '/home',
        },
        {
          path: 'modules/qc_defect',
          redirect: modulePath('qc_plan'),
        },
        {
          path: 'modules/:moduleCode',
          name: 'module-hub',
          component: () => import('@/views/ModuleHubView.vue'),
          meta: { title: '功能入口' },
        },
        {
          path: 'md/personnel', name: 'md-personnel',
          component: () => import('@/views/md/DirectoryView.vue'), meta: { title: '人员定义' },
        },
        {
          path: 'md/suppliers', name: 'md-suppliers',
          component: () => import('@/views/md/DirectoryView.vue'), meta: { title: '供应商定义' },
        },
        {
          path: 'sys/1', alias: '/sys/users', name: 'user-management',
          component: () => import('@/views/system/UserManagementView.vue'), meta: { title: '用户管理' },
        },
        {
          path: 'sys/2', alias: '/sys/roles', name: 'role-management',
          component: () => import('@/views/system/RoleManagementView.vue'), meta: { title: '角色管理' },
        },
        {
          path: 'sys/integration', name: 'integration-platform',
          component: () => import('@/views/system/IntegrationPlatformView.vue'),
          meta: { title: '接口配置', workMenu: 'sys.integration.config' },
        },
        {
          path: 'sys/integration/debug', name: 'integration-debug',
          component: () => import('@/views/system/IntegrationDebugView.vue'),
          meta: { title: '接口调试', workMenu: 'sys.integration.debug' },
        },
        {
          path: 'sys/integration/monitor', name: 'integration-monitor',
          component: () => import('@/views/system/IntegrationMonitorView.vue'),
          meta: { title: '接口监控', workMenu: 'sys.integration.monitor' },
        },
        {
          path: 'qc/scrap/1',
          name: 'scrap-confirmation',
          component: () => import('@/views/confirm/ScrapConfirmation.vue'),
          meta: { title: '报废确认', workMenu: 'qc_scrap.1' },
        },
        {
          path: 'qc/incoming/sampling',
          name: 'incoming-sampling',
          component: () => import('@/views/qc/IncomingSamplingView.vue'),
          meta: { title: '来料取样' },
        },
        {
          path: 'qc/incoming/inspection',
          name: 'incoming-inspection',
          component: () => import('@/views/qc/IncomingInspectionView.vue'),
          meta: { title: '来料质量检验' },
        },
        {
          path: 'qc/process/sampling',
          name: 'process-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '过程检待取样' },
        },
        {
          path: 'qc/process/inspection',
          name: 'process-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '过程质量检验' },
        },
        {
          path: 'qc/last-piece/sampling',
          name: 'last-piece-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '末件检待取样', workType: 'last-piece', workMenu: 'qc_last_piece_sampling' },
        },
        {
          path: 'qc/last-piece/inspection',
          name: 'last-piece-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '末件质量检验', workType: 'last-piece', workMenu: 'qc_last_piece_inspection' },
        },
        {
          path: 'qc/finished-receipt/registration',
          name: 'finished-receipt-registration',
          component: () => import('@/views/qc/FinishedReceiptRegistrationView.vue'),
          meta: { title: '完工送检登记', workMenu: 'qc_finished_receipt_register' },
        },
        {
          path: 'qc/finished-receipt/sampling',
          name: 'finished-receipt-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '完工检待取样', workMenu: 'qc_finished_receipt_sampling', workType: 'finished-receipt' },
        },
        {
          path: 'qc/finished-receipt/inspection',
          name: 'finished-receipt-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '完工质量检验', workMenu: 'qc_finished_receipt_inspection', workType: 'finished-receipt' },
        },
        {
          path: 'qc/shipment/registration',
          name: 'shipment-registration',
          component: () => import('@/views/qc/FinishedReceiptRegistrationView.vue'),
          meta: { title: '发货送检登记', workMenu: 'qc_shipment_register', workType: 'shipment' },
        },
        {
          path: 'qc/shipment/sampling',
          name: 'shipment-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '发货检待取样', workMenu: 'qc_shipment_sampling', workType: 'shipment' },
        },
        {
          path: 'qc/shipment/inspection',
          name: 'shipment-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '发货质量检验', workMenu: 'qc_shipment_inspection', workType: 'shipment' },
        },
        {
          path: 'qc/transfer/registration',
          name: 'transfer-registration',
          component: () => import('@/views/qc/FinishedReceiptRegistrationView.vue'),
          meta: { title: '移库送检登记', workMenu: 'qc_transfer_register', workType: 'transfer' },
        },
        {
          path: 'qc/transfer/sampling',
          name: 'transfer-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '移库检待取样', workMenu: 'qc_transfer_sampling', workType: 'transfer' },
        },
        {
          path: 'qc/transfer/inspection',
          name: 'transfer-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '移库质量检验', workMenu: 'qc_transfer_inspection', workType: 'transfer' },
        },
        {
          path: 'qc/sales-return/registration',
          name: 'sales-return-registration',
          component: () => import('@/views/qc/FinishedReceiptRegistrationView.vue'),
          meta: { title: '销售退货送检登记', workMenu: 'qc_sales_return_register', workType: 'sales-return' },
        },
        {
          path: 'qc/sales-return/sampling',
          name: 'sales-return-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '销售退货检待取样', workMenu: 'qc_sales_return_sampling', workType: 'sales-return' },
        },
        {
          path: 'qc/sales-return/inspection',
          name: 'sales-return-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '销售退货质量检验', workMenu: 'qc_sales_return_inspection', workType: 'sales-return' },
        },
        {
          path: 'qc/production-return/registration',
          name: 'production-return-registration',
          component: () => import('@/views/qc/FinishedReceiptRegistrationView.vue'),
          meta: { title: '生产退料送检登记', workMenu: 'qc_production_return_register', workType: 'production-return' },
        },
        {
          path: 'qc/production-return/sampling',
          name: 'production-return-sampling',
          component: () => import('@/views/qc/ProcessSamplingQueueView.vue'),
          meta: { title: '生产退料检待取样', workMenu: 'qc_production_return_sampling', workType: 'production-return' },
        },
        {
          path: 'qc/production-return/inspection',
          name: 'production-return-inspection',
          component: () => import('@/views/qc/ProcessInspectionView.vue'),
          meta: { title: '生产退料质量检验', workMenu: 'qc_production_return_inspection', workType: 'production-return' },
        },
        {
          path: 'qc/configuration/iqc/contents',
          name: 'iqc-inspection-content',
          component: () => import('@/views/qc/IqcContentView.vue'),
          meta: { title: '来料检验内容定义' },
        },
        {
          path: 'qc/configuration/pqc/contents',
          name: 'pqc-inspection-content',
          component: () => import('@/views/qc/PqcContentView.vue'),
          meta: { title: '过程检验内容定义' },
        },
        {
          path: 'qc/configuration/:section/:resource',
          name: 'qc-configuration',
          component: () => import('@/views/qc/InspectionConfigView.vue'),
        },
        {
          // W1 阶段所有业务菜单都指向占位页，W2 起逐个替换为真实页面
          path: ':pathMatch(.*)*',
          name: 'placeholder',
          component: () => import('@/views/PlaceholderView.vue'),
          meta: { title: '功能占位' },
        },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  if (to.name === 'module-hub' && consolidatedInspectionCodes.includes(String(to.params.moduleCode))) {
    return modulePath('qc_plan')
  }
  const store = useUserStore()
  if (to.meta.public) {
    return true
  }
  const pdaTarget = isPdaPath(to.path) ? pdaReturnTo(to.fullPath) : pdaReturnTo(to.query.redirect)
  const resume = pdaTarget ? { redirect: pdaTarget } : {}
  if (!store.isLoggedIn || !localStorage.getItem('qms_token')) {
    store.clearSession()
    return { path: '/login', query: resume }
  }
  if (!store.user) {
    try {
      await store.loadMe()
    } catch {
      return { path: '/login', query: resume }
    }
  }
  if (store.user?.must_change_password && to.name !== 'change-password') {
    return { name: 'change-password', query: resume, replace: true }
  }
  if (to.meta.workMenu && !store.menus.some(menu => menu.code === to.meta.workMenu)) {
    return { name: 'module-hub', params: { moduleCode: 'qc_incoming' }, replace: true }
  }
  if (to.meta.pdaMenu && !visiblePdaEntries(store.user, store.menus).some(entry => entry.code === to.meta.pdaMenu)) {
    return { name: 'pda-home', query: { denied: '1' }, replace: true }
  }
  return true
})

export default router
