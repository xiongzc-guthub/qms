import { createRouter, createWebHashHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { consolidatedInspectionCodes, modulePath } from '@/composables/useModuleNavigation'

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
          path: 'qc/configuration/iqc/contents',
          name: 'iqc-inspection-content',
          component: () => import('@/views/qc/IqcContentView.vue'),
          meta: { title: '来料检验内容定义' },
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
  if (!store.isLoggedIn || !localStorage.getItem('qms_token')) {
    store.clearSession()
    return { path: '/login' }
  }
  if (!store.user) {
    try {
      await store.loadMe()
    } catch (e) {
      return { path: '/login' }
    }
  }
  if (store.user?.must_change_password && to.name !== 'change-password') {
    return { name: 'change-password', replace: true }
  }
  return true
})

export default router
