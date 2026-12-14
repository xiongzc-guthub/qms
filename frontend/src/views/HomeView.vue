<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useModuleNavigation } from '@/composables/useModuleNavigation'

const store = useUserStore()
const router = useRouter()

const { groups } = useModuleNavigation()
const shortcuts = computed(() => groups.value.flatMap((group) => group.children).slice(0, 8))

function go(path: string) {
  router.push(path)
}
</script>

<template>
  <div style="padding: 20px">
    <h2 style="margin: 0 0 6px; font-size: 18px; color: #282828">工作台</h2>
    <p style="color: #787878; font-size: 13px; margin: 0 0 20px">
      从「常用功能」进入日常作业，左侧导航按模块分组；右上角可查看版本号、修改密码与退出登录。
    </p>

    <div style="font-size: 13px; color: #585858; margin-bottom: 10px">常用功能</div>
    <div style="display: flex; flex-wrap: wrap; gap: 10px">
      <div
        v-for="s in shortcuts"
        :key="s.id"
        style="
          padding: 10px 16px;
          border: 1px solid #dddddd;
          border-radius: 4px;
          font-size: 13px;
          color: #282828;
          cursor: pointer;
          background: #fff;
        "
        @click="go(s.path)"
      >
        {{ s.name }}
      </div>
    </div>

    <div style="margin-top: 28px; display: flex; gap: 24px; flex-wrap: wrap">
      <div style="flex: 1; min-width: 260px">
        <div style="font-size: 13px; color: #585858; margin-bottom: 10px">当前账号</div>
        <div style="border: 1px solid #e5e5e5; border-radius: 4px; padding: 14px 16px; font-size: 13px; line-height: 2">
          <div>用户名：{{ store.user?.username }}</div>
          <div>姓名：{{ store.user?.name || '-' }}</div>
          <div>部门：{{ store.user?.dept_name || '-' }}</div>
          <div>角色：{{ (store.user?.role_names || []).join('、') || '-' }}</div>
        </div>
      </div>
      <div style="flex: 1; min-width: 260px">
        <div style="font-size: 13px; color: #585858; margin-bottom: 10px">骨架自检</div>
        <div style="border: 1px solid #e5e5e5; border-radius: 4px; padding: 14px 16px; font-size: 13px; line-height: 2">
          <div>菜单数量：{{ store.menus.length }}</div>
          <div>权限编码数：{{ (store.user?.menu_codes || []).length }}</div>
          <div>主题主色：#0098EE</div>
          <div>左导航宽度：216px</div>
        </div>
      </div>
    </div>
  </div>
</template>
