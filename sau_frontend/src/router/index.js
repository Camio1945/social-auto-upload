import { createRouter, createWebHashHistory } from 'vue-router'
import Dashboard from '../views/Dashboard.vue'
import UserNameManagement from '../views/UserNameManagement.vue'
import AccountManagement from '../views/AccountManagement.vue'
import MaterialManagement from '../views/MaterialManagement.vue'
import PublishCenter from '../views/PublishCenter.vue'
import PublishHistory from '../views/PublishHistory.vue'
import WorkLibrary from '../views/WorkLibrary.vue'
import CommentManagement from '../views/CommentManagement.vue'
import About from '../views/About.vue'

const routes = [
  {
    path: '/',
    name: 'Dashboard',
    component: Dashboard,
    meta: { title: '首页', filePath: 'sau_frontend/src/views/Dashboard.vue' }
  },
  {
    path: '/user-name-management',
    name: 'UserNameManagement',
    component: UserNameManagement,
    meta: { title: '名称管理', filePath: 'sau_frontend/src/views/UserNameManagement.vue' }
  },
  {
    path: '/account-management',
    name: 'AccountManagement',
    component: AccountManagement,
    meta: { title: '账号管理', filePath: 'sau_frontend/src/views/AccountManagement.vue' }
  },
  {
    path: '/material-management',
    name: 'MaterialManagement',
    component: MaterialManagement,
    meta: { title: '素材管理', filePath: 'sau_frontend/src/views/MaterialManagement.vue' }
  },
  {
    path: '/publish-center',
    name: 'PublishCenter',
    component: PublishCenter,
    meta: { title: '发布中心', filePath: 'sau_frontend/src/views/PublishCenter.vue' }
  },
  {
    path: '/publish-history',
    name: 'PublishHistory',
    component: PublishHistory,
    meta: { title: '发布记录', filePath: 'sau_frontend/src/views/PublishHistory.vue' }
  },
  {
    path: '/work-library',
    name: 'WorkLibrary',
    component: WorkLibrary,
    meta: { title: '作品库', filePath: 'sau_frontend/src/views/WorkLibrary.vue' }
  },
  {
    path: '/comment-management',
    name: 'CommentManagement',
    component: CommentManagement,
    meta: { title: '评论管理', filePath: 'sau_frontend/src/views/CommentManagement.vue' }
  },
  {
    path: '/about',
    name: 'About',
    component: About,
    meta: { title: '关于', filePath: 'sau_frontend/src/views/About.vue' }
  }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

export default router
