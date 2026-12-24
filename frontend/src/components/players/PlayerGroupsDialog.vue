<template>
  <el-dialog
    :model-value="modelValue"
    title="管理我的玩家分组"
    width="min(740px, 94vw)"
    :close-on-click-modal="false"
    @update:model-value="(val: boolean) => emit('update:modelValue', val)"
  >
    <div class="pg-layout">
      <!-- 左侧：分组列表 -->
      <div class="pg-sidebar">
        <div class="pg-side-head">
          <span class="muted small">共 {{ groups.length }}/20 个分组</span>
        </div>

        <div class="pg-create-row">
          <el-input
            v-model="newGroupName"
            size="small"
            maxlength="20"
            placeholder="新分组名（如 常客）"
            @keyup.enter="createGroup"
          />
          <el-button
            size="small"
            type="primary"
            :loading="creating"
            :disabled="!newGroupName.trim()"
            @click="createGroup"
          >
            新建
          </el-button>
        </div>

        <div class="pg-group-list">
          <button
            v-for="g in groups"
            :key="g.id"
            type="button"
            class="pg-group-item"
            :class="{ 'is-active': g.id === activeGroupId }"
            @click="activeGroupId = g.id"
          >
            <span class="pg-group-name">{{ g.name }}</span>
            <span class="pg-group-count">{{ g.count }}</span>
          </button>
          <div v-if="!groups.length" class="pg-empty muted small">
            还没有分组，在上方输入名称点「新建」
          </div>
        </div>
      </div>

      <!-- 右侧：当前分组成员 -->
      <div class="pg-main">
        <template v-if="activeGroup">
          <div class="pg-main-head">
            <div class="pg-title-wrap">
              <b>{{ activeGroup.name }}</b>
              <span class="muted small">（{{ activeGroup.count }} 人）</span>
            </div>
            <div class="pg-main-ops">
              <el-button size="small" :disabled="busy" @click="renameActiveGroup">改名</el-button>
              <el-button size="small" type="danger" plain :disabled="busy" @click="deleteActiveGroup">
                删除
              </el-button>
            </div>
          </div>

          <PlayerSelect
            :model-value="pickPlayerId"
            :exclude-ids="activeGroup.player_ids"
            placeholder="搜索游戏 ID / 备注加入当前分组"
            @change="onAddPlayer"
          />

          <div class="pg-member-list">
            <div v-for="m in activeGroup.players" :key="m.id" class="pg-member-row">
              <div class="pg-member-info">
                <span class="pg-member-name">{{ m.game_id }}</span>
                <span v-if="m.account" class="muted small">{{ m.account }}</span>
              </div>
              <el-button
                link
                type="danger"
                size="small"
                :disabled="busy"
                @click="onRemovePlayer(m.id)"
              >
                移出
              </el-button>
            </div>
            <div v-if="!activeGroup.players.length" class="pg-empty muted small">
              当前分组还没有玩家，可在上方搜索添加，或在玩家库每行「···」菜单里快速加入
            </div>
          </div>
        </template>
        <div v-else class="pg-placeholder muted">
          请在左侧新建或选择一个分组进行管理
        </div>
      </div>
    </div>

    <div class="pg-foot-tip muted small">
      分组仅当前登录账号可见，多设备自动同步，不影响其他店员或玩家资料。
    </div>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">完成</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { playerGroupApi } from '@/api'
import type { PlayerGroup, PlayerOption } from '@/api/types'
import PlayerSelect from '@/components/common/PlayerSelect.vue'

const props = defineProps<{
  modelValue: boolean
  groups: PlayerGroup[]
  initialGroupId?: number | null
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'changed', groups: PlayerGroup[]): void
}>()

const activeGroupId = ref<number | null>(null)
const newGroupName = ref('')
const pickPlayerId = ref<number | null>(null)
const creating = ref(false)
const busy = ref(false)

const activeGroup = computed<PlayerGroup | null>(() => {
  if (!props.groups.length) return null
  return props.groups.find((g) => g.id === activeGroupId.value) || props.groups[0]
})

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      newGroupName.value = ''
      pickPlayerId.value = null
      if (props.initialGroupId && props.groups.some((g) => g.id === props.initialGroupId)) {
        activeGroupId.value = props.initialGroupId
      } else {
        activeGroupId.value = props.groups[0]?.id ?? null
      }
    }
  },
)

function replaceGroup(updated: PlayerGroup) {
  const next = props.groups.map((g) => (g.id === updated.id ? updated : g))
  emit('changed', next)
}

async function createGroup() {
  const name = newGroupName.value.trim()
  if (!name || creating.value) return
  creating.value = true
  try {
    const created = await playerGroupApi.create(name)
    newGroupName.value = ''
    const next = [...props.groups, created]
    emit('changed', next)
    activeGroupId.value = created.id
    ElMessage.success(`已创建分组「${created.name}」`)
  } finally {
    creating.value = false
  }
}

async function renameActiveGroup() {
  const grp = activeGroup.value
  if (!grp || busy.value) return
  try {
    const { value } = await ElMessageBox.prompt('请输入新的分组名称', '重命名分组', {
      inputValue: grp.name,
      inputValidator: (v: string) => {
        const t = (v || '').trim()
        if (!t) return '分组名称不能为空'
        if (t.length > 20) return '分组名称不能超过 20 个字'
        return true
      },
      confirmButtonText: '确定',
      cancelButtonText: '取消',
    })
    busy.value = true
    try {
      const updated = await playerGroupApi.update(grp.id, { name: value.trim() })
      replaceGroup(updated)
      ElMessage.success('已重命名')
    } finally {
      busy.value = false
    }
  } catch {
    // cancel
  }
}

async function deleteActiveGroup() {
  const grp = activeGroup.value
  if (!grp || busy.value) return
  try {
    await ElMessageBox.confirm(
      `确定删除分组「${grp.name}」？（仅删除筛选分组，不影响玩家资料与余额）`,
      '删除分组',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  busy.value = true
  try {
    await playerGroupApi.remove(grp.id)
    const next = props.groups.filter((g) => g.id !== grp.id)
    emit('changed', next)
    activeGroupId.value = next[0]?.id ?? null
    ElMessage.success(`已删除分组「${grp.name}」`)
  } finally {
    busy.value = false
  }
}

async function onAddPlayer(opt: PlayerOption | null) {
  pickPlayerId.value = null
  const grp = activeGroup.value
  if (!opt || !grp || busy.value) return
  if (grp.player_ids.includes(opt.id)) return
  busy.value = true
  try {
    const updated = await playerGroupApi.addMember(grp.id, opt.id)
    replaceGroup(updated)
  } finally {
    busy.value = false
  }
}

async function onRemovePlayer(playerId: number) {
  const grp = activeGroup.value
  if (!grp || busy.value) return
  busy.value = true
  try {
    const updated = await playerGroupApi.removeMember(grp.id, playerId)
    replaceGroup(updated)
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.pg-layout {
  display: grid;
  grid-template-columns: 240px 1fr;
  gap: 16px;
  min-height: 300px;
}

.pg-sidebar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 12px;
  border-right: 1px solid var(--app-border);
}

.pg-side-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.pg-create-row {
  display: flex;
  gap: 6px;
}

.pg-group-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 290px;
  overflow-y: auto;
}

.pg-group-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--app-text-main);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.pg-group-item:hover {
  background: var(--app-bg-subtle);
}

.pg-group-item.is-active {
  background: var(--app-primary-soft, rgba(15, 118, 110, 0.1));
  border-color: var(--app-primary);
  color: var(--app-primary);
  font-weight: 600;
}

.pg-group-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pg-group-count {
  flex: none;
  font-size: 11.5px;
  color: var(--app-text-muted);
  font-variant-numeric: tabular-nums;
}

.pg-main {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.pg-main-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.pg-main-ops {
  display: flex;
  gap: 6px;
}

.pg-member-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 250px;
  overflow-y: auto;
  padding-right: 2px;
}

.pg-member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px;
  border-radius: 7px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.pg-member-info {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.pg-member-name {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pg-empty {
  padding: 18px 8px;
  text-align: center;
  line-height: 1.5;
}

.pg-placeholder {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
}

.pg-foot-tip {
  margin-top: 10px;
}

@media (max-width: 640px) {
  .pg-layout {
    grid-template-columns: 1fr;
  }

  .pg-sidebar {
    padding-right: 0;
    padding-bottom: 10px;
    border-right: none;
    border-bottom: 1px solid var(--app-border);
  }
}
</style>
