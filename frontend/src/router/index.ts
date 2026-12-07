import { createRouter, createWebHashHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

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
          // W2 质检方案
          path: 'qc/plan',
          name: 'qc-plan',
          component: () => import('@/views/qc/PlanListView.vue'),
          meta: { title: '质检方案' },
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
          // 检验项目库
          path: 'qc/item-library',
          name: 'qc-item-library',
          component: () => import('@/views/qc/ItemLibraryView.vue'),
          meta: { title: '检验项目库' },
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
  const store = useUserStore()
  if (to.meta.public) {
    return true
  }
  if (!store.isLoggedIn) {
    return { path: '/login' }
  }
  if (!store.user) {
    try {
      await store.loadMe()
    } catch (e) {
      return { path: '/login' }
    }
  }
  return true
})

export default router
