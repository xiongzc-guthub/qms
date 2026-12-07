import request from './request'

export async function suggestBusinessCode(kind: string) {
  const result = await request.get<never, { data: { code: string } }>('/business-codes/next/', { params: { kind } })
  return result.data.code
}
