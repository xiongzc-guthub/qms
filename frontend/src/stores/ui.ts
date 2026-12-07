import { defineStore } from 'pinia'

/**
 * 全局界面状态（目前只有一个：内容区刷新计数器）
 *
 * 用途：顶栏的「刷新」按钮 +1，DefaultLayout 把它当作 router-view 的 key。
 * key 一变，当前页面组件会重新挂载，页面里的 onMounted 会重新拉数据，
 * 等价于「只刷新当前页面」，而已经打开的胶囊标签页、登录态都不会丢。
 * （不能用 location.reload()：整页刷新会把内存里的标签页清空。）
 */
export const useUiStore = defineStore('ui', {
  state: () => ({
    refreshKey: 0,
  }),
  actions: {
    triggerRefresh() {
      this.refreshKey += 1
    },
  },
})