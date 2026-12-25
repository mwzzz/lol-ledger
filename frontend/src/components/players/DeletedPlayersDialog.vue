<template>
  <el-dialog
    :model-value="modelValue"
    title="玩家回收站"
    width="820px"
    :close-on-click-modal="false"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="trash-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        clearable
        placeholder="搜游戏名、段位、昵称或备注…"
        style="max-width: 280px"
        @keyup.enter="reload"
        @clear="reload"
      />
      <el-button size="small" :icon="Search" @click="reload">搜索</el-button>
      <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
      <span class="spacer"></span>
      <span class="muted trash-tip">共 {{ total }} 人 · 仅管理员可见</span>
    </div>

    <el-table
      v-loading="loading"
      :data="rows"
      size="small"
      max-height="420px"
      empty-text="回收站是空的"
    >
      <el-table-column label="玩家 / 备注" min-width="200">
        <template #default="{ row }">
          <div class="trash-name-row">
            <span class="trash-name">{{ row.game_id }}</span>
            <el-tag v-if="row.account" size="small" type="info" effect="plain">
              {{ row.account }}
            </el-tag>
            <el-tag v-if="row.has_history" size="small" type="warning" effect="plain">
              有历史记录
            </el-tag>
            <el-tag v-else size="small" type="info" effect="plain">
              空账号
            </el-tag>
          </div>
          <div v-if="row.nickname || row.remark" class="trash-sub muted">
            {{ [row.nickname, row.remark].filter(Boolean).join(' · ') }}
          </div>
        </template>
      </el-table-column>

      <el-table-column label="总局数" prop="games_played" width="76" align="right" />

      <el-table-column label="删除时间" width="140">
        <template #default="{ row }">
          <span class="muted">{{ formatShort(row.deleted_at) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="操作" width="216" align="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openLedger(row)">
            查看流水
          </el-button>
          <el-button
            link
            type="success"
            size="small"
            :loading="actingId === row.id"
            @click="onRestore(row)"
          >
            恢复
          </el-button>
          <el-button
            link
            type="danger"
            size="small"
            :loading="actingId === row.id"
            @click="onPurge(row)"
          >
            {{ row.has_history ? '彻底移出' : '永久删除' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="trash-pager">
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        small
        @current-change="load"
      />
    </div>

    <p class="trash-hint muted">
      说明：「空账号」执行永久物理删除；「有历史记录」的玩家为保护历史账本与对账完整性，彻底移出后仅从回收站永久隐藏且不可恢复，底层账本仍保留。
    </p>

    <PlayerLedgerDrawer
      v-model="ledgerVisible"
      :player="activeRow"
      deleted-mode
    />
  </el-dialog>
</template>

<script setup lang="ts">
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ref, watch } from 'vue'

import { playerApi } from '@/api'
import type { DeletedPlayerRow } from '@/api/types'
import PlayerLedgerDrawer from '@/components/players/PlayerLedgerDrawer.vue'
import { formatShort } from '@/utils/datetime'

const props = defineProps<{
  modelValue: boolean
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'restored'): void
}>()

const keyword = ref('')
const rows = ref<DeletedPlayerRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const actingId = ref<number | null>(null)

const ledgerVisible = ref(false)
const activeRow = ref<DeletedPlayerRow | null>(null)

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) {
      page.value = 1
      void load()
    }
  },
)

function reload() {
  page.value = 1
  void load()
}

async function load() {
  loading.value = true
  try {
    const data = await playerApi.listDeleted({
      keyword: keyword.value.trim() || undefined,
      page: page.value,
      page_size: pageSize,
    })
    rows.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

function openLedger(row: DeletedPlayerRow) {
  activeRow.value = row
  ledgerVisible.value = true
}

async function onRestore(row: DeletedPlayerRow) {
  try {
    await ElMessageBox.confirm(
      `确认将玩家「${row.game_id}」恢复回玩家库？`,
      '确认恢复玩家',
      {
        type: 'info',
        confirmButtonText: '确认恢复',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  actingId.value = row.id
  try {
    await playerApi.restoreDeleted(row.id)
    ElMessage.success(`已恢复玩家 ${row.game_id}`)
    emit('restored')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch {
    // 全局拦截器会提示同名冲突等原因
  } finally {
    actingId.value = null
  }
}

async function onPurge(row: DeletedPlayerRow) {
  const title = row.has_history ? '确认彻底移出回收站' : '确认永久删除'
  const message = row.has_history
    ? `玩家「${row.game_id}」存在历史流水/场次等关联记录，彻底移出后将从回收站永久隐藏且不可恢复（底层保留历史账本不破坏对账）。是否继续？`
    : `玩家「${row.game_id}」无任何历史关联记录，将被永久物理删除且不可恢复。是否继续？`
  try {
    await ElMessageBox.confirm(message, title, {
      type: 'warning',
      confirmButtonText: row.has_history ? '彻底移出' : '永久删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  actingId.value = row.id
  try {
    const res = await playerApi.purgeDeleted(row.id)
    ElMessage.success(
      res.mode === 'deleted'
        ? `已永久删除空玩家 ${res.game_id}`
        : `已将 ${res.game_id} 从回收站彻底移出`,
    )
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch {
    // 错误提示由全局拦截器负责
  } finally {
    actingId.value = null
  }
}
</script>

<style scoped>
.trash-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.spacer {
  flex: 1;
}

.trash-tip {
  font-size: 12px;
}

.trash-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.trash-name {
  font-weight: 600;
}

.trash-sub {
  font-size: 12px;
  margin-top: 2px;
}

.trash-pager {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.trash-hint {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.5;
}
</style>
