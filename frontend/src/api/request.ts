import axios from 'axios'
import { ElMessage } from 'element-plus'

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
      if (location.hash !== '#/login') {
        location.hash = '#/login'
      }
    }
    return Promise.reject(error)
  },
)

export default request
