import { defineStore } from 'pinia'
import { ref } from 'vue'

// 页面访问标记与刷新状态（账号管理 / 素材管理共用）
function usePageVisitState() {
  // 是否是第一次进入账号管理页面
  const isFirstTimeAccountManagement = ref(true)

  // 是否是第一次进入素材管理页面
  const isFirstTimeMaterialManagement = ref(true)

  // 账号管理页面刷新状态
  const isAccountRefreshing = ref(false)

  // 设置账号管理页面已访问
  const setAccountManagementVisited = () => {
    isFirstTimeAccountManagement.value = false
  }

  // 设置素材管理页面已访问
  const setMaterialManagementVisited = () => {
    isFirstTimeMaterialManagement.value = false
  }

  // 重置所有访问状态（用于重新登录或刷新应用时）
  const resetVisitStatus = () => {
    isFirstTimeAccountManagement.value = true
    isFirstTimeMaterialManagement.value = true
  }

  // 设置账号管理页面刷新状态
  const setAccountRefreshing = (status) => {
    isAccountRefreshing.value = status
  }

  return {
    isFirstTimeAccountManagement,
    isFirstTimeMaterialManagement,
    isAccountRefreshing,
    setAccountManagementVisited,
    setMaterialManagementVisited,
    resetVisitStatus,
    setAccountRefreshing
  }
}

// 素材列表及其增删改
function useMaterialList() {
  // 素材列表数据
  const materials = ref([])

  // 更新素材列表
  const setMaterials = (materialList) => {
    materials.value = materialList
  }

  // 添加新素材
  const addMaterial = (material) => {
    materials.value.push(material)
  }

  // 删除素材
  const removeMaterial = (materialId) => {
    const index = materials.value.findIndex((m) => m.id === materialId)
    if (index > -1) {
      materials.value.splice(index, 1)
    }
  }

  return { materials, setMaterials, addMaterial, removeMaterial }
}

export const useAppStore = defineStore('app', () => ({
  ...usePageVisitState(),
  ...useMaterialList()
}))
