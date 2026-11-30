import { http } from '@/utils/request'

// 作品库相关API
export const workApi = {
  // 分页获取作品（按 id 倒序，最新在前）
  getWorks(params) {
    return http.get('/getPublishedWorks', params)
  },

  // 更新某个作品的平台链接
  updateWork(data) {
    return http.post('/updatePublishedWork', data)
  },

  // 用账号已保存的 Cookie 打开作品链接（默认浏览器没有登录态）
  openLink(data) {
    return http.post('/openWorkLink', data)
  }
}
