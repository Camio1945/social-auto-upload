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
  }
}
