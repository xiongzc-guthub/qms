<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const store = useUserStore()

const title = computed(() => {
  const found = store.menus.find((m) => m.path === route.path)
  return found?.name || '未命名功能'
})

const code = computed(() => {
  const found = store.menus.find((m) => m.path === route.path)
  return found?.code || '-'
})
</script>

<template>
  <div>
    <div class="qms-toolbar">
      <strong style="font-size: 14px; color: #282828">{{ title }}</strong>
      <div class="qms-toolbar__right">
        <span>路径：{{ route.path }}</span>
        <span>权限编码：{{ code }}</span>
      </div>
    </div>
    <div style="padding: 60px 20px; text-align: center">
      <div style="font-size: 14px; color: #989898; line-height: 2">
        该功能尚未开发，属 W1 骨架占位页。<br />
        页面框架、权限与导航已打通，W2 起按里程碑逐个替换为真实业务页面。
      </div>
      <el-table
        class="qms-table"
        :data="[
          { k: '页面框架', v: '已就绪' },
          { k: '路由与权限', v: '已就绪' },
          { k: '接口鉴权', v: '已就绪' },
          { k: '业务表单', v: '待实现' },
        ]"
        style="max-width: 520px; margin: 24px auto 0"
        border
      >
        <el-table-column prop="k" label="项目" width="180" />
        <el-table-column prop="v" label="状态" />
      </el-table>
    </div>
  </div>
</template>
