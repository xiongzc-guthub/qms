import { defineStore } from 'pinia'
import { login as apiLogin, fetchMe, logout as apiLogout } from '@/api/auth'
import type { MenuItem, UserInfo } from '@/api/auth'

interface TabItem {
  path: string
  title: string
}

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('qms_token') || '',
    user: null as UserInfo | null,
    menus: [] as MenuItem[],
    tabs: [] as TabItem[],
  }),
  getters: {
    isLoggedIn: (state) => !!state.token,
  },
  actions: {
    async login(username: string, password: string) {
      const res = await apiLogin(username, password)
      this.token = res.access
      this.user = res.user
      this.menus = res.menus
      localStorage.setItem('qms_token', res.access)
      return res
    },
    async loadMe() {
      const res = await fetchMe()
      this.user = res.data.user
      this.menus = res.data.menus
    },
    async logout() {
      try {
        await apiLogout()
      } catch (e) {
        // 令牌失效时忽略
      }
      this.clearSession()
    },
    clearSession() {
      this.token = ''
      this.user = null
      this.menus = []
      this.tabs = []
      localStorage.removeItem('qms_token')
    },
    openTab(path: string, title: string) {
      if (!this.tabs.some((t) => t.path === path)) {
        this.tabs.push({ path, title })
      }
    },
    closeTab(path: string) {
      this.tabs = this.tabs.filter((t) => t.path !== path)
    },
  },
})
