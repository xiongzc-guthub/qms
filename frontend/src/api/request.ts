import axios from 'axios'
import { ElMessage } from 'element-plus'
import { pdaReturnTo } from '@/composables/usePdaAccess'

// 统一请求封装：自动带令牌、401 自动回登录页
const request = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

request.interceptors.request.use((config) => {
  const token = localStorage.getItem('qms_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const url: string = error.config?.url || ''
    // 登录接口返回 401 表示账号密码错，不是会话失效，不能跳转也不能覆盖真实提示
    const isLoginRequest = url.includes('/auth/login')

    if (status === 401 && !isLoginRequest) {
      localStorage.removeItem('qms_token')
      ElMessage.warning('登录已失效，请重新登录')
      if (!/^#\/login(?:\?|$)/.test(location.hash)) {
        const redirect = pdaReturnTo(location.hash.slice(1))
        location.hash = redirect ? `#/login?redirect=${encodeURIComponent(redirect)}` : '#/login'
      }
    }
    return Promise.reject(error)
  },
)

export default request

/**
 * 详情接口的数据形状不统一：列表接口都包了一层 {code,msg,data}，
 * 但 /qc/plans/{id}/、/md/materials/{id}/ 这类详情接口直接返回实体本身。
 * 直接写 res.data 会拿到 undefined，表现为「点编辑没有任何反应」。
 * 这里统一取一次实体：有 data 信封就拆开，没有就当实体自己。
 */
export function unwrapDetail<T>(res: unknown): T {
  const maybe = res as { data?: T } | T | null | undefined
  if (maybe && typeof maybe === 'object' && 'data' in (maybe as object)) {
    const inner = (maybe as { data?: T }).data
    if (inner !== undefined && inner !== null) return inner
  }
  return res as T
}
