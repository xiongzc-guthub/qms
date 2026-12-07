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
    if (status === 401) {
      localStorage.removeItem('qms_token')
      ElMessage.warning('登录已失效，请重新登录')
      if (location.hash !== '#/login') {
        location.hash = '#/login'
      }
    } else {
      const msg = error.response?.data?.detail || error.message || '请求失败'
      ElMessage.error(String(msg))
    }
    return Promise.reject(error)
  },
)

export default request
