<template>
  <div class="work-library">
    <div class="library-container">
      <div class="toolbar">
        <h3>作品库</h3>
        <div class="toolbar-actions">
          <el-input
            v-model="keyword"
            placeholder="搜索标题"
            clearable
            class="search-input"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
          <el-button @click="handleSearch">搜索</el-button>
          <el-button type="info" :loading="loading" @click="fetchWorks">
            <el-icon v-if="!loading"><Refresh /></el-icon>
            <span>{{ loading ? '加载中' : '刷新' }}</span>
          </el-button>
        </div>
      </div>

      <el-table v-if="works.length > 0" :data="works" style="width: 100%">
        <el-table-column label="序号" width="70" align="center">
          <template #default="scope">{{ rowNumber(scope.$index) }}</template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="260" show-overflow-tooltip />
        <el-table-column
          v-for="platform in platforms"
          :key="platform.type"
          :label="platform.name"
          width="130"
          align="center"
        >
          <template #header>
            <el-tooltip v-if="platform.hint" :content="platform.hint" placement="top">
              <span class="platform-header">{{ platform.name }}</span>
            </el-tooltip>
            <span v-else>{{ platform.name }}</span>
          </template>
          <template #default="scope">
            <el-link
              v-if="scope.row[platform.field]"
              type="primary"
              :underline="false"
              :disabled="isOpening(scope.row, platform)"
              @click="openLink(scope.row, platform)"
            >
              {{ isOpening(scope.row, platform) ? '打开中' : platform.linkText }}
            </el-link>
            <el-button v-else link type="info" class="empty-link" @click="openEdit(scope.row)"> 未抓取 </el-button>
          </template>
        </el-table-column>
        <el-table-column prop="accountName" label="名称" width="120" show-overflow-tooltip />
        <el-table-column prop="publishedAt" label="发布时间" width="170" />
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="scope">
            <el-button link type="primary" @click="openEdit(scope.row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-else class="empty-data">
        <el-empty :description="keyword ? '没有匹配的作品' : '暂无作品记录，发布成功后会自动出现在这里'" />
      </div>

      <div v-if="total > 0" class="pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="fetchWorks"
          @size-change="handleSizeChange"
        />
      </div>
    </div>

    <el-dialog v-model="editVisible" title="编辑作品链接" width="560px">
      <div class="edit-title">
        <span class="label">标题</span>
        <span class="value">{{ editForm.title }}</span>
      </div>
      <el-form label-width="70px" class="edit-form">
        <el-form-item label="视频号">
          <el-input v-model="editForm.wechatUrl" placeholder="https://channels.weixin.qq.com/..." clearable />
        </el-form-item>
        <el-form-item label="抖音">
          <el-input v-model="editForm.douyinUrl" placeholder="https://creator.douyin.com/..." clearable />
        </el-form-item>
        <el-form-item label="快手">
          <el-input v-model="editForm.kuaishouUrl" placeholder="https://cp.kuaishou.com/..." clearable />
        </el-form-item>
        <el-form-item label="小红书">
          <el-input v-model="editForm.xhsUrl" placeholder="https://..." clearable />
        </el-form-item>
      </el-form>
      <p class="edit-tip">留空表示该平台暂无链接；链接需以 http:// 或 https:// 开头。</p>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
import { workApi } from '@/api/work'

// 平台列配置：数据库字段与展示文案
const platforms = [
  {
    type: 2,
    name: '视频号',
    field: 'wechatUrl',
    linkText: '查看评论',
    hint: '视频号暂不支持直达单条作品，默认指向评论管理页'
  },
  { type: 3, name: '抖音', field: 'douyinUrl', linkText: '查看评论' },
  { type: 4, name: '快手', field: 'kuaishouUrl', linkText: '查看评论' },
  { type: 1, name: '小红书', field: 'xhsUrl', linkText: '查看笔记' }
]

const works = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const keyword = ref('')
const loading = ref(false)

const editVisible = ref(false)
const saving = ref(false)
const editForm = reactive({
  id: null,
  title: '',
  wechatUrl: '',
  douyinUrl: '',
  kuaishouUrl: '',
  xhsUrl: ''
})

// 序号跨页连续：本页第 1 行 = (当前页 - 1) * 每页条数 + 1
const rowNumber = (index) => (page.value - 1) * pageSize.value + index + 1

// 拉取当前页；接口已按 id 倒序，最新的在最前
const fetchWorks = async () => {
  if (loading.value) return
  loading.value = true
  try {
    const res = await workApi.getWorks({
      page: page.value,
      pageSize: pageSize.value,
      keyword: keyword.value.trim()
    })
    if (res.code === 200 && res.data) {
      works.value = res.data.items || []
      total.value = res.data.total || 0
    }
  } catch (error) {
    console.error('获取作品库失败:', error)
  } finally {
    loading.value = false
  }
}

// 搜索时回到第一页
const handleSearch = () => {
  page.value = 1
  fetchWorks()
}

const handleSizeChange = () => {
  page.value = 1
  fetchWorks()
}

// 默认浏览器没有平台登录态，链接统一交给后端用账号 Cookie 拉起浏览器
const openingKeys = ref(new Set())
const linkKey = (row, platform) => `${row.id}-${platform.type}`
const isOpening = (row, platform) => openingKeys.value.has(linkKey(row, platform))

const openLink = async (row, platform) => {
  const key = linkKey(row, platform)
  if (openingKeys.value.has(key)) return
  openingKeys.value.add(key)
  try {
    const res = await workApi.openLink({
      platformType: platform.type,
      accountName: row.accountName || '',
      url: row[platform.field]
    })
    ElMessage.success(res.msg || '已打开浏览器')
  } catch (error) {
    console.error('打开作品链接失败:', error)
  } finally {
    openingKeys.value.delete(key)
  }
}

const openEdit = (row) => {
  editForm.id = row.id
  editForm.title = row.title
  editForm.wechatUrl = row.wechatUrl || ''
  editForm.douyinUrl = row.douyinUrl || ''
  editForm.kuaishouUrl = row.kuaishouUrl || ''
  editForm.xhsUrl = row.xhsUrl || ''
  editVisible.value = true
}

const isValidUrl = (value) => !value || /^https?:\/\//i.test(value)

const saveEdit = async () => {
  const fields = ['wechatUrl', 'douyinUrl', 'kuaishouUrl', 'xhsUrl']
  const invalid = fields.find((key) => !isValidUrl(editForm[key].trim()))
  if (invalid) {
    ElMessage.warning('链接需以 http:// 或 https:// 开头')
    return
  }
  saving.value = true
  try {
    const payload = { id: editForm.id }
    fields.forEach((key) => {
      payload[key] = editForm[key].trim()
    })
    await workApi.updateWork(payload)
    const row = works.value.find((item) => item.id === editForm.id)
    if (row) Object.assign(row, payload)
    ElMessage.success('保存成功')
    editVisible.value = false
  } catch (error) {
    console.error('保存作品链接失败:', error)
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  fetchWorks()
})
</script>

<style lang="scss" scoped>
@use '@/styles/variables.scss' as *;

.work-library {
  .library-container {
    background-color: var(--el-bg-color);
    border-radius: 4px;
    box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.1);
    padding: 20px;

    .toolbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      gap: 12px;

      h3 {
        margin: 0;
        font-size: 16px;
        font-weight: 500;
        color: var(--el-text-color-primary);
      }

      .toolbar-actions {
        display: flex;
        align-items: center;
        gap: 8px;

        .search-input {
          width: 220px;
        }
      }
    }

    .platform-header {
      border-bottom: 1px dashed var(--el-border-color);
      cursor: help;
    }

    .empty-link {
      font-size: 12px;
    }

    .empty-data {
      padding: 40px 0;
    }

    .pagination {
      display: flex;
      justify-content: flex-end;
      margin-top: 16px;
    }
  }

  .edit-title {
    display: flex;
    gap: 8px;
    margin-bottom: 16px;
    font-size: 14px;

    .label {
      color: var(--el-text-color-secondary);
      flex-shrink: 0;
    }

    .value {
      color: var(--el-text-color-primary);
      font-weight: 500;
      word-break: break-all;
    }
  }

  .edit-form {
    margin-top: 4px;
  }

  .edit-tip {
    margin: 0;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}
</style>
