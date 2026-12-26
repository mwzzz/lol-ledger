<template>
  <div class="page player-wall-admin">
    <div class="page-head">
      <el-button link @click="router.push({ name: 'tools' })">← 返回小工具</el-button>
      <span class="page-title">玩家墙</span>
      <span class="page-sub">
        按评论数量由深到浅展示本店玩家 ID
        <template v-if="auth.isAdmin"> · 管理员可查看匿名真实作者并删除评论</template>
      </span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="loadWall">刷新</el-button>
    </div>

    <section class="panel wall-bar">
      <el-input
        v-model="keyword"
        placeholder="搜索玩家 ID…"
        clearable
        style="width: 240px"
        @input="onSearch"
        @clear="loadWall"
      />
      <div class="wall-meta">
        <span class="muted small">
          共 {{ wallData.total_players }} 人 · {{ wallData.total_comments }} 条评论
        </span>
        <div class="heat-legend" title="颜色越深表示评论越多">
          <span class="muted small">热</span>
          <span class="swatch tier-5"></span>
          <span class="swatch tier-4"></span>
          <span class="swatch tier-3"></span>
          <span class="swatch tier-2"></span>
          <span class="swatch tier-1"></span>
          <span class="swatch tier-0"></span>
          <span class="muted small">冷</span>
        </div>
      </div>
    </section>

    <section v-loading="loading" class="panel wall-canvas">
      <div v-if="wallData.items.length" class="id-cloud">
        <button
          v-for="item in wallData.items"
          :key="item.id"
          type="button"
          class="id-pill"
          :class="`tier-${wallHeatTier(item.comment_count, wallData.max_comment_count)}`"
          @click="openComments(item)"
        >
          <span>{{ item.game_id }}</span>
          <span v-if="item.comment_count > 0" class="pill-count">{{ item.comment_count }}</span>
        </button>
      </div>
      <el-empty v-else-if="!loading" description="暂无匹配玩家" :image-size="72" />
    </section>

    <el-drawer
      v-model="drawerVisible"
      :title="activeTarget ? `${activeTarget.game_id} 的评论区（${commentsData.total_count}）` : '评论区'"
      size="min(500px, 100vw)"
      destroy-on-close
    >
      <div v-if="commentsData.target.honor_motto" class="motto-admin-bar">
        <span class="motto-admin-text">荣誉宣言：「{{ commentsData.target.honor_motto }}」</span>
        <el-button
          v-if="auth.isAdmin"
          link
          type="danger"
          size="small"
          @click="onClearMotto"
        >
          清空宣言
        </el-button>
      </div>

      <div v-loading="commentsLoading" class="comment-list">
        <div v-for="c in commentsData.items" :key="c.id" class="comment-card">
          <div class="c-head">
            <span class="c-author" :class="{ anon: c.is_anonymous }">{{ c.author_name }}</span>
            <el-tag
              v-if="c.is_anonymous && c.real_author_game_id"
              size="small"
              type="warning"
              effect="plain"
            >
              真实：{{ c.real_author_game_id }}
            </el-tag>
            <span class="c-time">{{ formatShort(c.created_at) }}</span>
          </div>
          <div class="c-body">{{ c.content }}</div>
          <div class="c-actions">
            <span class="muted small">👍 {{ c.like_count }}</span>
            <el-button
              v-if="c.can_delete"
              link
              type="danger"
              size="small"
              @click="onDelete(c.id)"
            >
              删除
            </el-button>
          </div>

          <div v-if="c.replies && c.replies.length" class="reply-list">
            <div v-for="r in c.replies" :key="r.id" class="reply-item">
              <div class="c-head">
                <span class="c-author" :class="{ anon: r.is_anonymous }">{{ r.author_name }}</span>
                <el-tag
                  v-if="r.is_anonymous && r.real_author_game_id"
                  size="small"
                  type="warning"
                  effect="plain"
                >
                  真实：{{ r.real_author_game_id }}
                </el-tag>
                <span v-if="r.reply_to_name" class="muted small">回复 {{ r.reply_to_name }}</span>
                <span class="c-time">{{ formatShort(r.created_at) }}</span>
              </div>
              <div class="c-body">{{ r.content }}</div>
              <div class="c-actions">
                <span class="muted small">👍 {{ r.like_count }}</span>
                <el-button
                  v-if="r.can_delete"
                  link
                  type="danger"
                  size="small"
                  @click="onDelete(r.id)"
                >
                  删除
                </el-button>
              </div>
            </div>
          </div>
        </div>

        <el-empty
          v-if="!commentsLoading && !commentsData.items.length"
          description="暂无评论"
          :image-size="68"
        />
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { playerWallApi } from '@/api'
import type { PlayerCommentsPayload, PlayerWallItem, PlayerWallPayload } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { formatShort } from '@/utils/datetime'
import { wallHeatTier } from '@/utils/wallHeat'

const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const keyword = ref('')
const wallData = ref<PlayerWallPayload>({
  items: [],
  max_comment_count: 0,
  total_players: 0,
  total_comments: 0,
})
let searchTimer: number | null = null

const drawerVisible = ref(false)
const activeTarget = ref<PlayerWallItem | null>(null)
const commentsLoading = ref(false)
const commentsData = ref<PlayerCommentsPayload>({
  target: { id: 0, game_id: '' },
  total_count: 0,
  items: [],
})

async function loadWall() {
  loading.value = true
  try {
    wallData.value = await playerWallApi.wall(keyword.value.trim())
  } finally {
    loading.value = false
  }
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    void loadWall()
  }, 220)
}

async function openComments(item: PlayerWallItem) {
  activeTarget.value = item
  drawerVisible.value = true
  await loadComments(item.id)
}

async function loadComments(targetId: number) {
  commentsLoading.value = true
  try {
    commentsData.value = await playerWallApi.comments(targetId)
  } finally {
    commentsLoading.value = false
  }
}

async function onDelete(commentId: number) {
  if (!activeTarget.value) return
  try {
    await ElMessageBox.confirm('确认删除这条评论吗？（如为主评论，其下回复也会一并移除）', '删除评论', {
      type: 'warning',
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  await playerWallApi.deleteComment(commentId)
  ElMessage.success('已删除评论')
  await Promise.all([loadComments(activeTarget.value.id), loadWall()])
}

async function onClearMotto() {
  if (!activeTarget.value) return
  try {
    await ElMessageBox.confirm(
      `确认清空 ${activeTarget.value.game_id} 的荣誉宣言吗？`,
      '清空荣誉宣言',
      {
        type: 'warning',
        confirmButtonText: '确认清空',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  await playerWallApi.clearHonorMotto(activeTarget.value.id)
  ElMessage.success('已清空荣誉宣言')
  await loadComments(activeTarget.value.id)
}

onMounted(() => {
  void loadWall()
})
</script>

<style scoped>
.player-wall-admin {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.wall-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 14px;
}

.motto-admin-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--app-surface-subtle, #f7f8fa);
  border: 1px solid var(--app-border, #e5e7eb);
  font-size: 13px;
}

.motto-admin-text {
  color: var(--app-text-main, #1f2937);
  word-break: break-word;
}

.wall-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.heat-legend {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.swatch {
  width: 14px;
  height: 14px;
  border-radius: 4px;
  display: inline-block;
}

.wall-canvas {
  padding: 16px;
  min-height: 260px;
}

.id-cloud {
  display: flex;
  flex-wrap: wrap;
  gap: 9px;
}

.id-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: transform 0.12s ease, box-shadow 0.12s ease;
  font-family: inherit;
}

.id-pill:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(15, 86, 79, 0.14);
}

.pill-count {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.24);
  font-weight: 700;
}

.tier-0 {
  background: #f3f5f6;
  color: #6b7280;
  border-color: #e5e7eb;
}
.tier-1 {
  background: #e6f4f2;
  color: #1b5e58;
  border-color: #bde2dc;
}
.tier-1 .pill-count,
.tier-2 .pill-count {
  background: rgba(15, 86, 79, 0.12);
}
.tier-2 {
  background: #bce5df;
  color: #134e48;
  border-color: #88cfc5;
}
.tier-3 {
  background: #5cb6ab;
  color: #ffffff;
  border-color: #469f94;
}
.tier-4 {
  background: #1d8277;
  color: #ffffff;
  border-color: #156a61;
}
.tier-5 {
  background: #0e534c;
  color: #ffffff;
  border-color: #093d37;
}

.comment-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.comment-card {
  padding: 12px;
  border-radius: 10px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.c-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12.5px;
}

.c-author {
  font-weight: 700;
}

.c-author.anon {
  color: var(--app-text-muted);
}

.c-time {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--app-text-muted);
}

.c-body {
  margin-top: 6px;
  font-size: 14px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}

.c-actions {
  margin-top: 6px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.reply-list {
  margin-top: 10px;
  padding-left: 10px;
  border-left: 2px solid var(--app-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reply-item {
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
}
</style>
