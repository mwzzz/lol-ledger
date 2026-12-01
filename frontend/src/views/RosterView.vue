<template>
  <div class="page roster-view">
    <div class="page-head">
      <el-button link :icon="ArrowLeft" @click="$router.push({ name: 'tools' })">小工具</el-button>
      <div class="title-group">
        <span class="page-title">{{ title }}</span>
        <el-tooltip content="修改标题" placement="top">
          <el-button link :icon="EditPen" class="title-edit-btn" @click="editTitle" />
        </el-tooltip>
      </div>
      <span class="page-sub">{{ summaryText }}</span>
      <div class="spacer"></div>
      <div class="head-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="toolbar">
      <el-input
        v-model="keyword"
        class="search-input"
        clearable
        :prefix-icon="Search"
        placeholder="搜索游戏ID / 段位 / 位置 / 自定义列..."
      />

      <el-button type="primary" :icon="Plus" :loading="addingRow" @click="addRow">
        新增一行
      </el-button>

      <el-button :icon="FolderAdd" @click="openAddColumn">
        新增列
      </el-button>

      <el-dropdown v-if="extraColumns.length" split-button @click="sortBy('rank')" @command="sortBy">
        <span class="btn-inline"><el-icon><Sort /></el-icon>按段位排序</span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="rank">按段位从高到低</el-dropdown-item>
            <el-dropdown-item
              v-for="col in extraColumns"
              :key="col.key"
              :command="col.key"
            >
              按「{{ col.label }}」从高到低
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <el-button v-else :icon="Sort" :loading="sorting" @click="sortBy('rank')">
        按段位排序
      </el-button>

      <el-button :icon="CopyDocument" @click="copyText">复制文本</el-button>
      <el-button :icon="Download" @click="exportCsv">导出 CSV</el-button>
    </div>

    <div v-loading="loading" class="table-card">
      <div class="table-scroll">
        <table class="roster-table">
          <thead>
            <tr>
              <th class="col-idx-h">序号</th>
              <th class="col-id-h">游戏 ID</th>
              <th class="col-rank-h">段位</th>
              <th class="col-role-h">位置</th>
              <th v-for="col in extraColumns" :key="col.key" class="col-extra-h">
                <div class="extra-th">
                  <span class="extra-th-label" :title="col.label">{{ col.label }}</span>
                  <span class="extra-th-ops">
                    <el-tooltip :content="`按「${col.label}」从高到低排序`" placement="top">
                      <button
                        type="button"
                        class="th-icon-btn"
                        @click="sortBy(col.key)"
                      >
                        <el-icon><Sort /></el-icon>
                      </button>
                    </el-tooltip>
                    <el-tooltip content="重命名列" placement="top">
                      <button
                        type="button"
                        class="th-icon-btn"
                        @click="renameColumn(col)"
                      >
                        <el-icon><EditPen /></el-icon>
                      </button>
                    </el-tooltip>
                    <el-tooltip content="删除该列" placement="top">
                      <button
                        type="button"
                        class="th-icon-btn danger"
                        @click="removeColumn(col)"
                      >
                        <el-icon><Delete /></el-icon>
                      </button>
                    </el-tooltip>
                  </span>
                </div>
              </th>
              <th class="col-act-h">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, shownIdx) in filteredEntries" :key="row.id">
              <td class="col-idx">{{ shownIdx + 1 }}</td>
              <td>
                <input
                  :ref="(el) => setGameIdRef(row.id, el)"
                  v-model="row.game_id"
                  class="cell-input"
                  maxlength="80"
                  placeholder="游戏 ID"
                  @blur="saveRowIfChanged(row)"
                  @keydown.enter="blurTarget"
                />
              </td>
              <td>
                <input
                  v-model="row.rank_text"
                  :class="['cell-input', 'rank-input', getRankClass(row.rank_text)]"
                  maxlength="40"
                  placeholder="待补充"
                  @blur="saveRowIfChanged(row)"
                  @keydown.enter="blurTarget"
                />
              </td>
              <td>
                <input
                  v-model="row.role_text"
                  class="cell-input"
                  maxlength="80"
                  placeholder="待补充"
                  @blur="saveRowIfChanged(row)"
                  @keydown.enter="blurTarget"
                />
              </td>
              <td v-for="col in extraColumns" :key="col.key">
                <input
                  v-model="row.extra_values[col.key]"
                  class="cell-input"
                  maxlength="120"
                  :placeholder="col.label"
                  @blur="saveRowIfChanged(row)"
                  @keydown.enter="blurTarget"
                />
              </td>
              <td class="col-act">
                <button
                  type="button"
                  class="btn-danger-ghost"
                  @click="removeRow(row)"
                >
                  删除
                </button>
              </td>
            </tr>
            <tr v-if="!loading && !filteredEntries.length">
              <td :colspan="5 + extraColumns.length" class="empty-cell">
                {{ keyword.trim() ? '没有匹配的报名记录' : '还没有报名记录，点击上方「新增一行」开始登记' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft,
  CopyDocument,
  Delete,
  Download,
  EditPen,
  FolderAdd,
  Plus,
  Refresh,
  Search,
  Sort,
} from '@element-plus/icons-vue'

import { rosterApi } from '@/api'
import type { RosterColumn, RosterEntry, RosterPayload } from '@/api/types'

const loading = ref(false)
const addingRow = ref(false)
const sorting = ref(false)
const title = ref('报名名单')
const extraColumns = ref<RosterColumn[]>([])
const entries = ref<RosterEntry[]>([])
const keyword = ref('')

// 记录每行上次与服务端同步时的快照，避免未修改就触发保存请求
const snapshots = new Map<number, string>()
const gameIdInputs = new Map<number, HTMLInputElement>()

function setGameIdRef(id: number, el: unknown) {
  if (el instanceof HTMLInputElement) {
    gameIdInputs.set(id, el)
  } else {
    gameIdInputs.delete(id)
  }
}

function rowFingerprint(row: RosterEntry): string {
  const extra: Record<string, string> = {}
  for (const col of extraColumns.value) {
    extra[col.key] = (row.extra_values[col.key] || '').trim()
  }
  return JSON.stringify({
    game_id: (row.game_id || '').trim(),
    rank_text: (row.rank_text || '').trim(),
    role_text: (row.role_text || '').trim(),
    extra_values: extra,
  })
}

function normalizeEntry(row: RosterEntry): RosterEntry {
  const extra: Record<string, string> = {}
  for (const col of extraColumns.value) {
    extra[col.key] = row.extra_values?.[col.key] ?? ''
  }
  return {
    ...row,
    extra_values: extra,
  }
}

function applyPayload(data: RosterPayload) {
  title.value = data.title
  extraColumns.value = data.extra_columns
  entries.value = data.entries.map(normalizeEntry)
  snapshots.clear()
  for (const row of entries.value) {
    snapshots.set(row.id, rowFingerprint(row))
  }
}

async function load() {
  loading.value = true
  try {
    applyPayload(await rosterApi.get())
  } catch {
    // http 拦截器已提示错误
  } finally {
    loading.value = false
  }
}

const filteredEntries = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return entries.value
  return entries.value.filter((r) => {
    const parts = [
      r.game_id || '',
      r.rank_text || '',
      r.role_text || '',
      ...extraColumns.value.map((c) => r.extra_values[c.key] || ''),
    ]
    return parts.join(' ').toLowerCase().includes(kw)
  })
})

const summaryText = computed(() => {
  const emptyRank = entries.value.filter((r) => !(r.rank_text || '').trim()).length
  if (keyword.value.trim()) {
    return `当前显示 ${filteredEntries.value.length} / ${entries.value.length} 人（未填段位 ${emptyRank} 人）`
  }
  return `共 ${entries.value.length} 人（未填段位 ${emptyRank} 人）· 点击任意单元格直接编辑，失焦自动全店同步`
})

function getRankClass(rankStr: string): string {
  const s = (rankStr || '').trim()
  if (!s) return 'tier-empty'
  if (s.includes('千分') || s.includes('王者')) return 'tier-challenger'
  const lpMatch = s.match(/(\d+)\s*分/)
  if (lpMatch && parseInt(lpMatch[1] || '0', 10) >= 500) return 'tier-gm'
  if (s.includes('宗师')) return 'tier-gm'
  if (s.includes('大师') || lpMatch) return 'tier-master'
  if (s.includes('钻')) return 'tier-diamond'
  if (s.includes('翡翠')) return 'tier-emerald'
  if (s.includes('黄金')) return 'tier-gold'
  return 'tier-other'
}

function blurTarget(e: KeyboardEvent) {
  ;(e.target as HTMLInputElement | null)?.blur()
}

async function saveRowIfChanged(row: RosterEntry) {
  const current = rowFingerprint(row)
  if (snapshots.get(row.id) === current) return
  try {
    const extra: Record<string, string> = {}
    for (const col of extraColumns.value) {
      extra[col.key] = (row.extra_values[col.key] || '').trim()
    }
    const saved = await rosterApi.updateEntry(row.id, {
      game_id: (row.game_id || '').trim(),
      rank_text: (row.rank_text || '').trim(),
      role_text: (row.role_text || '').trim(),
      extra_values: extra,
    })
    const normalized = normalizeEntry(saved)
    row.game_id = normalized.game_id
    row.rank_text = normalized.rank_text
    row.role_text = normalized.role_text
    row.extra_values = normalized.extra_values
    row.updated_at = normalized.updated_at
    snapshots.set(row.id, rowFingerprint(row))
  } catch {
    await load()
  }
}

async function addRow() {
  addingRow.value = true
  try {
    if (keyword.value.trim()) {
      keyword.value = ''
    }
    const created = normalizeEntry(await rosterApi.createEntry({}))
    entries.value.push(created)
    snapshots.set(created.id, rowFingerprint(created))
    await nextTick()
    const input = gameIdInputs.get(created.id)
    if (input) {
      input.focus()
      input.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  } catch {
    // http 拦截器已提示错误
  } finally {
    addingRow.value = false
  }
}

async function removeRow(row: RosterEntry) {
  const label = row.game_id.trim() || '这一空行'
  try {
    if (row.game_id.trim() || row.rank_text.trim() || row.role_text.trim()) {
      await ElMessageBox.confirm(`确定删除「${label}」吗？`, '删除确认', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    }
    await rosterApi.deleteEntry(row.id)
    entries.value = entries.value.filter((item) => item.id !== row.id)
    snapshots.delete(row.id)
    ElMessage.success('已删除')
  } catch {
    // 用户取消或拦截器已提示
  }
}

async function editTitle() {
  try {
    const res = (await ElMessageBox.prompt('请输入新的名单标题', '修改标题', {
      inputValue: title.value,
      inputPlaceholder: '例如：极光杯 S2 报名名单',
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValidator: (v) => (v && v.trim().length > 0 ? true : '标题不能为空'),
    })) as { value: string }
    applyPayload(await rosterApi.updateTitle(res.value.trim()))
    ElMessage.success('标题已更新')
  } catch {
    // 用户取消或拦截器已提示
  }
}

async function openAddColumn() {
  try {
    const res = (await ElMessageBox.prompt(
      '新增一列后，所有玩家都会出现该列，并支持按该列排序与导出',
      '新增自定义列',
      {
        inputPlaceholder: '例如：积分、队伍、备注',
        confirmButtonText: '新增',
        cancelButtonText: '取消',
        inputValidator: (v) => (v && v.trim().length > 0 ? true : '列名不能为空'),
      },
    )) as { value: string }
    applyPayload(await rosterApi.addColumn(res.value.trim()))
    ElMessage.success(`已新增列「${res.value.trim()}」`)
  } catch {
    // 用户取消或拦截器已提示
  }
}

async function renameColumn(col: RosterColumn) {
  try {
    const res = (await ElMessageBox.prompt('请输入新的列名', '重命名列', {
      inputValue: col.label,
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValidator: (v) => (v && v.trim().length > 0 ? true : '列名不能为空'),
    })) as { value: string }
    applyPayload(await rosterApi.renameColumn(col.key, res.value.trim()))
    ElMessage.success('列名已修改')
  } catch {
    // 用户取消或拦截器已提示
  }
}

async function removeColumn(col: RosterColumn) {
  try {
    await ElMessageBox.confirm(
      `确定删除列「${col.label}」吗？该列在所有行里的数据也会一并清空。`,
      '删除列确认',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
      },
    )
    applyPayload(await rosterApi.deleteColumn(col.key))
    ElMessage.success(`已删除列「${col.label}」`)
  } catch {
    // 用户取消或拦截器已提示
  }
}

async function sortBy(by: string) {
  sorting.value = true
  try {
    applyPayload(await rosterApi.sort(by))
    if (by === 'rank') {
      ElMessage.success('已按段位从高到低排序并同步全店')
    } else {
      const col = extraColumns.value.find((c) => c.key === by)
      ElMessage.success(`已按「${col?.label || by}」从高到低排序并同步全店`)
    }
  } catch {
    // http 拦截器已提示错误
  } finally {
    sorting.value = false
  }
}

async function copyText() {
  const header = ['序号', '游戏ID', '段位', '位置', ...extraColumns.value.map((c) => c.label)].join('\t')
  const lines = entries.value.map((r, i) => {
    const cols = [
      `${i + 1}. ${r.game_id}`,
      r.rank_text || '（空）',
      r.role_text || '（空）',
      ...extraColumns.value.map((c) => r.extra_values[c.key] || '（空）'),
    ]
    return cols.join('\t')
  })
  const text = `${header}\n${lines.join('\n')}`
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    ElMessage.success('已复制到剪贴板')
  }
}

function exportCsv() {
  const esc = (v: string) => `"${String(v || '').replace(/"/g, '""')}"`
  const header = ['游戏ID', '段位', '位置', ...extraColumns.value.map((c) => c.label)]
    .map(esc)
    .join(',')
  const body = entries.value.map((r) =>
    [r.game_id, r.rank_text, r.role_text, ...extraColumns.value.map((c) => r.extra_values[c.key] || '')]
      .map(esc)
      .join(','),
  )
  const csv = '\uFEFF' + [header, ...body].join('\r\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${title.value || '报名名单'}.csv`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('已导出 CSV 文件')
}

onMounted(load)
</script>

<style scoped>
.roster-view .page-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 14px;
}

.title-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.title-edit-btn {
  color: var(--app-text-muted);
}

.spacer {
  flex: 1;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  padding: 12px 14px;
  margin-bottom: 14px;
  box-shadow: var(--app-shadow);
}

.search-input {
  flex: 1;
  min-width: 200px;
}

.btn-inline {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.table-card {
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  overflow: hidden;
  box-shadow: var(--app-shadow);
}

.table-scroll {
  overflow-x: auto;
}

.roster-table {
  width: 100%;
  min-width: 680px;
  border-collapse: collapse;
}

.roster-table thead th {
  background: var(--app-bg-subtle);
  border-bottom: 1px solid var(--app-border);
  padding: 11px 12px;
  text-align: left;
  font-size: 13px;
  font-weight: 700;
  color: var(--app-text-muted);
  white-space: nowrap;
}

.roster-table tbody tr {
  border-bottom: 1px solid var(--app-border);
  transition: background 0.12s;
}

.roster-table tbody tr:last-child {
  border-bottom: none;
}

.roster-table tbody tr:hover {
  background: var(--app-bg-subtle);
}

.roster-table td {
  padding: 6px 8px;
  vertical-align: middle;
  font-size: 14px;
}

.col-idx-h,
.col-idx {
  width: 56px;
  text-align: center !important;
  color: var(--app-text-muted);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  user-select: none;
}

.col-id-h {
  min-width: 180px;
}

.col-rank-h {
  width: 140px;
  min-width: 120px;
}

.col-role-h {
  min-width: 160px;
}

.col-extra-h {
  min-width: 130px;
}

.col-act-h,
.col-act {
  width: 66px;
  text-align: center !important;
}

.extra-th {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.extra-th-label {
  overflow: hidden;
  text-overflow: ellipsis;
}

.extra-th-ops {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex: none;
}

.th-icon-btn {
  border: none;
  background: transparent;
  color: var(--app-text-muted);
  cursor: pointer;
  padding: 3px;
  border-radius: 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  transition: color 0.15s, background 0.15s;
}

.th-icon-btn:hover {
  color: var(--el-color-primary);
  background: rgba(64, 158, 255, 0.12);
}

.th-icon-btn.danger:hover {
  color: var(--el-color-danger);
  background: rgba(245, 108, 108, 0.12);
}

.cell-input {
  width: 100%;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  font-size: 14px;
  font-family: inherit;
  color: var(--app-text);
  outline: none;
  transition: border-color 0.15s, background 0.15s, box-shadow 0.15s;
}

.cell-input:hover {
  background: rgba(148, 163, 184, 0.12);
}

.cell-input:focus {
  background: var(--app-bg-panel);
  border-color: var(--el-color-primary);
  box-shadow: 0 0 0 3px rgba(64, 158, 255, 0.14);
}

.cell-input::placeholder {
  color: #94a3b8;
  opacity: 0.7;
}

.rank-input {
  font-weight: 600;
}

/* 保留原极光杯名单的段位配色高亮 */
.tier-challenger {
  color: #b45309;
  background: #fef3c7;
}
.tier-gm {
  color: #b91c1c;
  background: #fee2e2;
}
.tier-master {
  color: #7e22ce;
  background: #f3e8ff;
}
.tier-diamond {
  color: #1d4ed8;
  background: #dbeafe;
}
.tier-emerald {
  color: #047857;
  background: #d1fae5;
}
.tier-gold {
  color: #a16207;
  background: #fef9c3;
}
.tier-other {
  color: #475569;
  background: #f1f5f9;
}
.tier-empty {
  color: #94a3b8;
  background: transparent;
}

.btn-danger-ghost {
  color: var(--app-text-muted);
  border: none;
  background: transparent;
  padding: 4px 8px;
  border-radius: 6px;
  font-size: 13px;
  cursor: pointer;
  transition: color 0.15s, background 0.15s;
}

.btn-danger-ghost:hover {
  color: var(--el-color-danger);
  background: rgba(245, 108, 108, 0.12);
}

.empty-cell {
  text-align: center;
  padding: 36px 16px !important;
  color: var(--app-text-muted);
  font-size: 13px;
}
</style>
