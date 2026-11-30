import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { materialApi } from '@/api/material'

const MB = 1024 * 1024
// 进度回调节流窗口：太密集的更新对用户没意义，还会拖慢渲染
const SPEED_WINDOW_SECONDS = 0.5

// 把字节/秒格式化成可读速度
function formatSpeed(bytesPerSecond) {
  if (bytesPerSecond > MB) {
    return (bytesPerSecond / MB).toFixed(2) + ' MB/s'
  }
  return (bytesPerSecond / 1024).toFixed(2) + ' KB/s'
}

// 为单个文件生成进度回调：更新百分比，并按窗口计算上传速度
function createProgressHandler(uploadProgress, fileUid) {
  let lastLoaded = 0
  let lastTime = Date.now()

  return (progressEvent) => {
    const progressData = uploadProgress.value[fileUid]
    if (!progressData) return

    progressData.percentage = Math.round((progressEvent.loaded * 100) / progressEvent.total)

    const currentTime = Date.now()
    const timeDiff = (currentTime - lastTime) / 1000
    if (timeDiff > SPEED_WINDOW_SECONDS) {
      progressData.speed = formatSpeed((progressEvent.loaded - lastLoaded) / timeDiff)
      lastLoaded = progressEvent.loaded
      lastTime = currentTime
    }
  }
}

// 上传单个文件：组表单 → 带进度上传 → 提示结果
async function uploadSingleFile(file, { fileList, customFilename, uploadProgress }) {
  if (!file || !file.raw) {
    ElMessage.warning(`文件 ${file.name} 对象无效，已跳过`)
    return
  }

  const formData = new FormData()
  formData.append('file', file.raw)

  // 只有当只有一个文件时，自定义文件名才生效
  if (fileList.value.length === 1 && customFilename.value.trim()) {
    formData.append('filename', customFilename.value.trim())
  }

  const response = await materialApi.uploadMaterial(formData, createProgressHandler(uploadProgress, file.uid))

  if (response.code === 200) {
    ElMessage.success(`文件 ${file.name} 上传成功`)
    const progressData = uploadProgress.value[file.uid]
    if (progressData) progressData.speed = '完成'
  } else {
    ElMessage.error(`文件 ${file.name} 上传失败: ${response.msg || '未知错误'}`)
  }
}

// 素材上传：串行上传全部选中文件，结束后刷新列表（弹窗保留以展示结果）
export function useMaterialUpload({ fileList, customFilename, uploadProgress, fetchMaterials }) {
  const isUploading = ref(false)

  const submitUpload = async () => {
    if (fileList.value.length === 0) {
      ElMessage.warning('请选择要上传的文件')
      return
    }

    isUploading.value = true
    for (const file of fileList.value) {
      try {
        await uploadSingleFile(file, { fileList, customFilename, uploadProgress })
      } catch (error) {
        console.error(`上传文件 ${file.name} 出错:`, error)
        ElMessage.error(`文件 ${file.name} 上传失败: ${error.message || '未知错误'}`)
      }
    }
    isUploading.value = false

    await fetchMaterials()
  }

  return { isUploading, submitUpload }
}
