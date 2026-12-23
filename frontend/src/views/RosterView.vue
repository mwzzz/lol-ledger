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
        placeholder="搜索游戏ID / 段位 / 位置 / 操作人 / 自定义列..."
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
      <el-button :icon="Picture" @click="openPosterDialog">
        {{ hasPoster ? '赛事海报 · 已自定义' : '赛事海报' }}
      </el-button>
      <el-button
        type="danger"
        plain
        :icon="Delete"
        :disabled="!entries.length || clearing"
        :loading="clearing"
        @click="clearAllEntries"
      >
        清空数据
      </el-button>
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
              <th class="col-op-h">操作人</th>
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
              <td class="col-op">
                <el-tooltip
                  v-if="row.updated_by && row.operator && row.updated_by.id !== row.operator.id"
                  :content="`添加：${row.operator.display_name} · 最后编辑：${row.updated_by.display_name}`"
                  placement="top"
                >
                  <span class="op-text">
                    {{ row.operator.display_name }}<span class="op-edited">*</span>
                  </span>
                </el-tooltip>
                <span v-else class="op-text" :title="row.operator?.display_name || ''">
                  {{ row.operator?.display_name || '-' }}
                </span>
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
              <td :colspan="6 + extraColumns.length" class="empty-cell">
                {{ keyword.trim() ? '没有匹配的报名记录' : '还没有报名记录，点击上方「新增一行」开始登记' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <el-dialog v-model="posterDialogVisible" title="赛事海报设置" width="460px">
      <div v-loading="posterPreviewLoading" class="poster-dialog-body">
        <div v-if="hasPoster && posterPreviewUrl" class="poster-preview-box">
          <img
            :src="posterPreviewUrl"
            alt="自定义赛事海报预览"
            class="poster-preview-img"
            title="点击放大查看"
            @click="posterZoomVisible = true"
          />
          <div class="poster-preview-tip">当前使用自定义海报（点击缩略图可放大预览）</div>
        </div>
        <div v-else class="poster-empty-box">
          当前未上传自定义海报，官网赛事页将使用默认海报
        </div>

        <input
          ref="posterFileInputRef"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif"
          style="display: none"
          @change="onPosterFileChange"
        />

        <div class="poster-actions">
          <el-button
            type="primary"
            :icon="Picture"
            :loading="posterUploading"
            @click="triggerPosterUpload"
          >
            {{ hasPoster ? '更换海报' : '上传自定义海报' }}
          </el-button>
          <el-button
            v-if="hasPoster"
            type="danger"
            plain
            :icon="Delete"
            :loading="posterDeleting"
            @click="removePoster"
          >
            移除自定义海报（恢复默认）
          </el-button>
        </div>

        <div class="poster-sync-hint">
          上传后会立即同步到官网赛事页（/events），点开即可查看大图与扫码。支持 JPG / PNG / WEBP / GIF，最大 8 MB。
        </div>
      </div>
    </el-dialog>

    <el-dialog v-model="posterZoomVisible" title="赛事海报大图" width="min(760px, 92vw)">
      <div v-if="posterPreviewUrl" class="poster-zoom-wrap">
        <img :src="posterPreviewUrl" alt="赛事海报大图" class="poster-zoom-img" />
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft,
  CopyDocument,
  Delete,
  Download,
  EditPen,
  FolderAdd,
  Picture,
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
const clearing = ref(false)
const hasPoster = ref(false)
const posterDialogVisible = ref(false)
const posterZoomVisible = ref(false)
const posterPreviewUrl = ref('')
const posterPreviewLoading = ref(false)
const posterUploading = ref(false)
const posterDeleting = ref(false)
const posterFileInputRef = ref<HTMLInputElement | null>(null)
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
  hasPoster.value = Boolean(data.has_poster)
  snapshots.clear()
  for (const row of entries.value) {
    snapshots.set(row.id, rowFingerprint(row))
  }
}

function revokePosterPreview() {
  if (posterPreviewUrl.value) {
    URL.revokeObjectURL(posterPreviewUrl.value)
    posterPreviewUrl.value = ''
  }
}

async function loadPosterPreview() {
  if (!hasPoster.value) {
    revokePosterPreview()
    return
  }
  posterPreviewLoading.value = true
  try {
    const blob = await rosterApi.fetchPosterBlob()
    revokePosterPreview()
    posterPreviewUrl.value = URL.createObjectURL(blob)
  } catch {
    revokePosterPreview()
  } finally {
    posterPreviewLoading.value = false
  }
}

function openPosterDialog() {
  posterDialogVisible.value = true
  void loadPosterPreview()
}

function triggerPosterUpload() {
  posterFileInputRef.value?.click()
}

async function onPosterFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 8 * 1024 * 1024) {
    ElMessage.warning('赛事海报图片不能超过 8 MB')
    return
  }
  posterUploading.value = true
  try {
    const payload = await rosterApi.uploadPoster(file)
    applyPayload(payload)
    await loadPosterPreview()
    ElMessage.success('赛事海报已上传并同步到官网赛事页')
  } catch {
    // http 拦截器已提示错误
  } finally {
    posterUploading.value = false
  }
}

async function removePoster() {
  try {
    await ElMessageBox.confirm(
      '确定移除自定义赛事海报并恢复官网默认海报吗？',
      '移除海报确认',
      {
        type: 'warning',
        confirmButtonText: '确认移除',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
      },
    )
  } catch {
    return
  }
  posterDeleting.value = true
  try {
    const payload = await rosterApi.deletePoster()
    applyPayload(payload)
    revokePosterPreview()
    ElMessage.success('已移除自定义海报，已恢复官网默认海报')
  } catch {
    // http 拦截器已提示错误
  } finally {
    posterDeleting.value = false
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
      r.operator?.display_name || '',
      r.operator?.username || '',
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
    row.operator = normalized.operator
    row.updated_by = normalized.updated_by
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

async function clearAllEntries() {
  if (!entries.value.length) return
  try {
    await ElMessageBox.confirm(
      `确定清空当前全部 ${entries.value.length} 条报名记录吗？清空后不可恢复，名单标题与自定义列结构会保留。`,
      '清空报名名单',
      {
        type: 'warning',
        confirmButtonText: '确认清空',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
      },
    )
  } catch {
    return
  }
  clearing.value = true
  try {
    const res = await rosterApi.clearEntries()
    applyPayload(res)
    ElMessage.success(`已清空 ${res.cleared_count ?? 0} 条报名记录`)
  } catch {
    // http 拦截器已提示错误
  } finally {
    clearing.value = false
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
  const header = ['游戏ID', '段位', '位置', ...extraColumns.value.map((c) => c.label), '操作人']
    .map(esc)
    .join(',')
  const body = entries.value.map((r) =>
    [
      r.game_id,
      r.rank_text,
      r.role_text,
      ...extraColumns.value.map((c) => r.extra_values[c.key] || ''),
      r.operator?.display_name || '',
    ]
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
onBeforeUnmount(revokePosterPreview)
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

.col-op-h,
.col-op {
  width: 96px;
  max-width: 112px;
  white-space: nowrap;
  color: var(--app-text-muted);
  font-size: 12.5px;
}

.op-text {
  display: inline-block;
  max-width: 92px;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: middle;
}

.op-edited {
  margin-left: 2px;
  color: var(--el-color-primary);
  font-weight: 600;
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

.poster-dialog-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.poster-preview-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.poster-preview-img {
  max-height: 220px;
  max-width: 100%;
  border-radius: 8px;
  object-fit: contain;
  cursor: zoom-in;
}

.poster-preview-tip {
  font-size: 12px;
  color: var(--app-text-muted);
}

.poster-empty-box {
  padding: 24px 16px;
  text-align: center;
  border-radius: 10px;
  border: 1px dashed var(--app-border-strong);
  color: var(--app-text-muted);
  font-size: 13px;
  background: var(--app-bg-subtle);
}

.poster-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.poster-sync-hint {
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-muted);
}

.poster-zoom-wrap {
  display: flex;
  justify-content: center;
}

.poster-zoom-img {
  max-width: 100%;
  max-height: 74vh;
  object-fit: contain;
  border-radius: 8px;
}
</style>
