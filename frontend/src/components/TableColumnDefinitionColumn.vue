<script lang="ts">
import { defineComponent, h } from 'vue'

/**
 * 可配置列的包裹组件：本身不产生 DOM。
 * 表格列是否显示由页面按账号列设置直接控制（列设置弹窗），这里仅为静态表头页面保留
 * 统一的列定义写法，避免每个页面各写一套。
 */
export default defineComponent({
  name: 'TableColumnDefinitionColumn',
  props: { columnKey: { type: String, required: true } },
  setup(_props, { slots }) {
    return () => h('template', {}, slots.default?.())
  },
})
</script>