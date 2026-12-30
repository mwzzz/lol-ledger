<template>
  <div class="page">
    <div class="page-head">
      <span class="page-title">小工具</span>
      <span class="page-sub">
        {{ sorting ? '拖动卡片调整顺序，或使用箭头微调，保存后同商家全员云端同步。' : '日常用得到的小功能，会陆续增加。' }}
      </span>
      <div class="spacer"></div>
      <template v-if="sorting">
        <el-button size="small" @click="resetOrder">恢复默认</el-button>
        <el-button size="small" type="primary" @click="sorting = false">完成</el-button>
      </template>
      <el-button v-else size="small" @click="sorting = true">调整排序</el-button>
    </div>

    <div class="tool-grid" :class="{ 'is-sorting': sorting }">
      <div
        v-for="(tool, idx) in orderedTools"
        :key="tool.id"
        class="tool-card"
        :class="{
          'is-draggable': sorting,
          'is-dragging': draggingId === tool.id,
          'is-drag-over': sorting && dragOverId === tool.id && draggingId !== tool.id,
        }"
        :draggable="sorting"
        :role="sorting ? undefined : 'button'"
        :tabindex="sorting ? undefined : 0"
        @click="onCardClick(tool)"
        @keydown.enter="onCardClick(tool)"
        @dragstart="onDragStart($event, tool.id)"
        @dragover.prevent="onDragOver(tool.id)"
        @dragleave="onDragLeave(tool.id)"
        @drop.prevent="onDrop(tool.id)"
        @dragend="onDragEnd"
      >
        <div class="tool-icon" :class="tool.iconClass">
          <img
            v-if="tool.iconImg"
            :src="tool.iconImg"
            :alt="tool.title"
            class="tool-icon-img"
            draggable="false"
          />
          <el-icon v-else><component :is="tool.iconComp" /></el-icon>
        </div>
        <div class="tool-body">
          <div class="tool-title">
            {{ tool.title }}
            <span class="tool-badge">已上线</span>
          </div>
          <p class="tool-desc">{{ tool.desc }}</p>
        </div>

        <div v-if="sorting" class="sort-controls" @click.stop>
          <el-button
            circle
            size="small"
            :disabled="idx === 0"
            title="前移"
            aria-label="前移"
            @click="moveTool(idx, -1)"
          >
            <el-icon><ArrowUp /></el-icon>
          </el-button>
          <el-button
            circle
            size="small"
            :disabled="idx === orderedTools.length - 1"
            title="后移"
            aria-label="后移"
            @click="moveTool(idx, 1)"
          >
            <el-icon><ArrowDown /></el-icon>
          </el-button>
          <span class="drag-handle" title="按住拖动">
            <el-icon><Rank /></el-icon>
          </span>
        </div>
        <el-icon v-else class="tool-go"><ArrowRight /></el-icon>
      </div>

      <div v-if="!sorting" class="tool-card ghost">
        <div class="tool-icon"><el-icon><Plus /></el-icon></div>
        <div class="tool-body">
          <div class="tool-title">更多工具</div>
          <p class="tool-desc">有想要的小功能，告诉管理员。</p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  Calendar,
  ChatDotRound,
  Notebook,
  Plus,
  Present,
  Rank,
  Tickets,
  Trophy,
} from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, ref, watch, type Component } from 'vue'
import { useRouter } from 'vue-router'

import { settingsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'

interface ToolDef {
  id: string
  routeName: string
  title: string
  desc: string
  iconClass: string
  iconComp?: Component
  iconImg?: string
}

const DEFAULT_TOOLS: ToolDef[] = [
  {
    id: 'queue',
    routeName: 'queue',
    title: '排队登记',
    desc: '登记等位的玩家、叫号上机，一键生成排队阵容图发到群里。',
    iconClass: 'queue',
    iconComp: Tickets,
  },
  {
    id: 'name-lists',
    routeName: 'name-lists',
    title: '常用名单',
    desc: '打手、免茶水、免押金这类名单，随时查、随时改。',
    iconClass: 'names',
    iconComp: Notebook,
  },
  {
    id: 'roster',
    routeName: 'roster',
    title: '报名名单',
    desc: '比赛 / 活动报名表，支持段位高亮、自定义列（如积分）、排序与导出。',
    iconClass: 'roster',
    iconComp: Trophy,
  },
  {
    id: 'player-wall',
    routeName: 'player-wall',
    title: '玩家墙',
    desc: '全员 ID 热度墙与评论区，按评论数颜色由深到浅；管理员可看匿名真实作者并删评。',
    iconClass: 'wall',
    iconComp: ChatDotRound,
  },
  {
    id: 'checkin',
    routeName: 'checkin',
    title: '频道签到',
    desc: '连续打卡 10 天送 28 / 20 天送 38，循环累计，达标自动加押金并记频道支出。',
    iconClass: 'checkin',
    iconComp: Calendar,
  },
  {
    id: 'honors',
    routeName: 'honors',
    title: '荣誉榜',
    desc: '清包胜负排位榜，自定义积分名与 5 档马匹徽章，支持赛季、群播报与官网公开。',
    iconClass: 'honors',
    iconImg: '/horse-icons/unicorn.png',
  },
  {
    id: 'lottery',
    routeName: 'lottery',
    title: '幸运抽奖',
    desc: '玩家端九宫格抽奖，满局数解锁、自定义 8 格奖池权重与库存，现金自动入账记支出。',
    iconClass: 'lottery',
    iconComp: Present,
  },
]

const router = useRouter()
const auth = useAuthStore()

const sorting = ref(false)
const draggingId = ref<string | null>(null)
const dragOverId = ref<string | null>(null)
const orderIds = ref<string[]>(DEFAULT_TOOLS.map((t) => t.id))

function storageKey(): string {
  return `lol_tools_order_m${auth.user?.merchant_id || 'default'}`
}

function normalizeOrder(raw: unknown): string[] {
  const valid = new Set(DEFAULT_TOOLS.map((t) => t.id))
  const seen = new Set<string>()
  const next: string[] = []
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item === 'string' && valid.has(item) && !seen.has(item)) {
        seen.add(item)
        next.push(item)
      }
    }
  }
  for (const t of DEFAULT_TOOLS) {
    if (!seen.has(t.id)) next.push(t.id)
  }
  return next
}

let syncReqId = 0

function readLocalOrder(): string[] | null {
  try {
    const raw = localStorage.getItem(storageKey())
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed) || !parsed.length) return null
    return normalizeOrder(parsed)
  } catch {
    return null
  }
}

function writeLocalOrder(ids: string[]) {
  try {
    localStorage.setItem(storageKey(), JSON.stringify(ids))
  } catch {
    // 忽略无痕模式或存储空间限制
  }
}

async function loadOrder() {
  const reqId = ++syncReqId
  const local = readLocalOrder()
  orderIds.value = local ?? DEFAULT_TOOLS.map((t) => t.id)
  if (!auth.user) return

  try {
    const res = await settingsApi.getToolsOrder()
    if (reqId !== syncReqId) return
    if (Array.isArray(res?.order) && res.order.length > 0) {
      const normalized = normalizeOrder(res.order)
      orderIds.value = normalized
      writeLocalOrder(normalized)
    } else if (local) {
      // 首次从本地迁移到云端，保留用户原有排序
      await settingsApi.saveToolsOrder(local)
    }
  } catch {
    // 网络异常时先保留本地缓存顺序
  }
}

function saveOrder() {
  const snapshot = [...orderIds.value]
  writeLocalOrder(snapshot)
  if (!auth.user) return
  void settingsApi.saveToolsOrder(snapshot).catch(() => {
    // http 拦截器已提示错误
  })
}

const orderedTools = computed<ToolDef[]>(() => {
  const byId = new Map(DEFAULT_TOOLS.map((t) => [t.id, t]))
  return orderIds.value.map((id) => byId.get(id)).filter((t): t is ToolDef => Boolean(t))
})

function onCardClick(tool: ToolDef) {
  if (sorting.value) return
  void router.push({ name: tool.routeName })
}

function moveTool(idx: number, delta: -1 | 1) {
  const target = idx + delta
  if (target < 0 || target >= orderIds.value.length) return
  const next = [...orderIds.value]
  const [moved] = next.splice(idx, 1)
  next.splice(target, 0, moved)
  orderIds.value = next
  saveOrder()
}

function onDragStart(e: DragEvent, id: string) {
  if (!sorting.value) {
    e.preventDefault()
    return
  }
  draggingId.value = id
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', id)
  }
}

function onDragOver(id: string) {
  if (!sorting.value || !draggingId.value || draggingId.value === id) return
  dragOverId.value = id
}

function onDragLeave(id: string) {
  if (dragOverId.value === id) dragOverId.value = null
}

function onDrop(targetId: string) {
  const fromId = draggingId.value
  dragOverId.value = null
  draggingId.value = null
  if (!sorting.value || !fromId || fromId === targetId) return
  const fromIdx = orderIds.value.indexOf(fromId)
  const toIdx = orderIds.value.indexOf(targetId)
  if (fromIdx === -1 || toIdx === -1) return
  const next = [...orderIds.value]
  const [moved] = next.splice(fromIdx, 1)
  next.splice(toIdx, 0, moved)
  orderIds.value = next
  saveOrder()
}

function onDragEnd() {
  draggingId.value = null
  dragOverId.value = null
}

async function resetOrder() {
  orderIds.value = DEFAULT_TOOLS.map((t) => t.id)
  try {
    localStorage.removeItem(storageKey())
  } catch {
    // ignore
  }
  if (auth.user) {
    try {
      await settingsApi.saveToolsOrder([])
    } catch {
      return
    }
  }
  ElMessage.success('已恢复默认顺序（已同步至本商家云端）')
}

watch(
  () => auth.user?.merchant_id,
  () => {
    void loadOrder()
  },
  { immediate: true },
)
</script>

<style scoped>
.tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}

.tool-card {
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
  padding: 18px;
  text-align: left;
  border-radius: 12px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  cursor: pointer;
  transition: border-color 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease, opacity 0.15s ease;
  font: inherit;
  color: inherit;
  user-select: none;
}

.tool-card:hover {
  border-color: var(--el-color-primary);
  transform: translateY(-1px);
  box-shadow: var(--app-shadow);
}

.tool-card.is-draggable {
  cursor: grab;
  border-style: dashed;
}

.tool-card.is-draggable:active {
  cursor: grabbing;
}

.tool-card.is-dragging {
  opacity: 0.45;
  transform: scale(0.98);
}

.tool-card.is-drag-over {
  border-color: var(--el-color-primary);
  border-style: solid;
  box-shadow: 0 0 0 2px var(--el-color-primary-light-7, rgba(64, 158, 255, 0.28));
  transform: translateY(-2px);
}

.tool-card.ghost {
  cursor: default;
  opacity: 0.7;
}

.tool-card.ghost:hover {
  border-color: var(--app-border);
  transform: none;
  box-shadow: none;
}

.tool-icon {
  flex: none;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  font-size: 21px;
  background: var(--app-bg-subtle);
  color: var(--app-text-muted);
}

.tool-icon.queue {
  background: rgba(64, 158, 255, 0.12);
  color: var(--el-color-primary);
}

.tool-icon.names {
  background: var(--app-success-soft);
  color: var(--el-color-success);
}

.tool-icon.roster {
  background: rgba(245, 158, 11, 0.14);
  color: #d97706;
}

.tool-icon.wall {
  background: rgba(15, 118, 110, 0.14);
  color: #0f766e;
}

.tool-icon.checkin {
  background: rgba(236, 72, 153, 0.12);
  color: #db2777;
}

.tool-icon.honors {
  background: rgba(168, 85, 247, 0.12);
  padding: 2px;
}

.tool-icon.lottery {
  background: rgba(249, 115, 22, 0.14);
  color: #ea580c;
}

.tool-icon-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}

.tool-body {
  flex: 1;
  min-width: 0;
}

.tool-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 4px;
}

.tool-badge {
  padding: 0 7px;
  height: 18px;
  line-height: 18px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  color: var(--el-color-success);
  background: var(--app-success-soft);
  border: 1px solid rgba(103, 194, 58, 0.3);
}

.tool-desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--app-text-muted);
}

.tool-go {
  flex: none;
  color: var(--app-text-muted);
}

.sort-controls {
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
}

.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  color: var(--app-text-muted);
  font-size: 16px;
}

@media (max-width: 768px) {
  .tool-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
