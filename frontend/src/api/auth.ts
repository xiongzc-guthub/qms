import request from './request'

export interface MenuItem {
  id: number
  name: string
  code: string
  path: string
  icon?: string
  parent: number | null
  sort: number
}

export interface UserInfo {
  id: number
  username: string
  name: string
  phone: string
  email: string
  dept_name: string
  must_change_password?: boolean
  role_names: string[]
  menu_codes: string[]
}

export interface LoginResult {
  access: string
  refresh: string
  user: UserInfo
  menus: MenuItem[]
}

export function login(username: string, password: string) {
  return request.post<never, LoginResult>('/auth/login', { username, password })
}

export function fetchMe() {
  return request.get<never, { code: number; data: { user: UserInfo; menus: MenuItem[] } }>('/auth/me')
}

export function changePassword(oldPassword: string, newPassword: string) {
  return request.post('/auth/change-password', { old_password: oldPassword, new_password: newPassword })
}

export function logout() {
  return request.post('/auth/logout')
}
