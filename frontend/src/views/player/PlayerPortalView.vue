<template>
  <div class="player-portal">
    <!-- 顶部栏 -->
    <header class="portal-header">
      <div class="header-inner">
        <div class="brand">
          <span class="brand-dot">L</span>
          <div class="brand-text">
            <div class="shop-name">{{ profile?.merchant_name || '玩家端' }}</div>
            <div class="player-id">{{ profile?.game_id || '-' }}</div>
          </div>
        </div>
        <div class="header-tabs" role="tablist">
          <button
            type="button"
            class="tab-btn"
            :class="{ active: activeTab === 'account' }"
            @click="switchTab('account')"
          >
            我的账单
          </button>
          <button
            type="button"
            class="tab-btn"
            :class="{ active: activeTab === 'wall' }"
            @click="switchTab('wall')"
          >
            玩家墙
          </button>
        </div>
        <el-button link size="small" class="logout-btn" @click="doLogout">退出</el-button>
      </div>
    </header>

    <main class="portal-main">
      <!-- Tab 1: 我的账单 -->
      <template v-if="activeTab === 'account'">
        <section class="balance-hero">
          <div class="hero-top">
            <span class="hero-label">当前总余额</span>
            <el-button
              link
              size="small"
              class="hero-refresh"
              :loading="accountLoading"
              @click="loadAccountAndLedger"
            >
              刷新
            </el-button>
          </div>
          <div class="hero-amount mono">
            ¥{{ formatCents(profile?.total_balance_cents ?? 0) }}
          </div>
          <div class="hero-stats">
            <div class="hs-item">
              <span>现金押金</span>
              <b class="mono">¥{{ formatCents(profile?.deposit_cents ?? 0) }}</b>
            </div>
            <div class="hs-item">
              <span>赠金余额</span>
              <b class="mono">¥{{ formatCents(profile?.bonus_cents ?? 0) }}</b>
            </div>
            <div class="hs-item">
              <span>累计局数</span>
              <b class="mono">{{ profile?.games_played ?? 0 }} 局</b>
            </div>
          </div>
        </section>

        <section v-if="checkin?.enabled" class="card-panel checkin-card">
          <template v-if="checkin.enrolled === false">
            <div class="checkin-head">
              <span class="panel-title">频道连续签到活动</span>
              <el-tag type="info" size="small" effect="plain">未报名</el-tag>
            </div>
            <div class="checkin-milestones">
              <span v-for="m in checkin.milestones || []" :key="m.days" class="m-chip">
                连续 {{ m.days }} 天 · 送 ¥{{ formatYuanShort(m.reward_cents) }}
              </span>
            </div>
            <div class="checkin-tip">
              活动进行中！联系本店管理员报名绑定你的游戏 ID 后，每日正常扣茶水 1 局即自动打卡领奖。
            </div>
          </template>

          <template v-else>
            <div class="checkin-head">
              <div>
                <span class="panel-title">频道连续签到</span>
                <span class="checkin-streak mono">
                  {{ checkin.current_streak ?? 0 }} / {{ checkin.cycle_days ?? 20 }} 天
                </span>
              </div>
              <el-tag
                v-if="checkin.cycle_completed_today"
                type="success"
                size="small"
                effect="dark"
              >
                本轮已满 · 明日新一轮
              </el-tag>
              <el-tag
                v-else-if="checkin.checked_in_today"
                type="success"
                size="small"
                effect="light"
              >
                今日已打卡
              </el-tag>
              <el-tag v-else type="warning" size="small" effect="light">
                今日待打卡
              </el-tag>
            </div>

            <el-progress
              :percentage="checkinPercent"
              :stroke-width="10"
              :show-text="false"
              color="#0f766e"
            />

            <div class="checkin-milestones">
              <span
                v-for="m in checkin.milestones || []"
                :key="m.days"
                class="m-chip"
                :class="{ reached: (checkin.current_streak ?? 0) >= m.days }"
              >
                连续 {{ m.days }} 天 · 送 ¥{{ formatYuanShort(m.reward_cents) }}
              </span>
            </div>

            <div class="checkin-tip">
              <template v-if="checkin.cycle_completed_today">
                恭喜领满本轮奖励！明天正常对局 1 局自动开启新一轮。
              </template>
              <template v-else-if="checkin.next_milestone">
                再连续正常打卡 <b>{{ checkin.next_milestone.remaining_days }}</b> 天，自动送
                <b>¥{{ formatYuanShort(checkin.next_milestone.reward_cents) }}</b> 押金
              </template>
              <span class="muted small"> · 每日 00:00~23:59 正常扣茶水 1 局即算打卡</span>
            </div>

            <div v-if="checkin.rewards && checkin.rewards.length" class="checkin-rewards">
              <div class="cr-title">我的签到领奖记录</div>
              <div v-for="r in checkin.rewards.slice(0, 5)" :key="r.id" class="cr-row">
                <span>{{ r.achieved_on }} · 连续 {{ r.milestone_days }} 天</span>
                <b class="amt-in mono">+¥{{ formatYuanShort(r.reward_cents) }}</b>
              </div>
            </div>
          </template>
        </section>

        <section class="card-panel">
          <div class="panel-head">
            <span class="panel-title">我的押金与扣费流水</span>
            <span class="muted small">共 {{ ledgerTotal }} 条</span>
          </div>

          <div v-loading="ledgerLoading" class="ledger-list">
            <div v-for="item in ledgerItems" :key="item.id" class="ledger-row">
              <div class="lr-left">
                <div class="lr-title">
                  <span class="lr-reason">{{ reasonLabel(item.reason) }}</span>
                  <span v-if="item.session_name" class="lr-chip">{{ item.session_name }}</span>
                  <button
                    v-if="item.session_id && item.has_match_image && !item.match_image_expired"
                    type="button"
                    class="lr-img-btn"
                    @click="openMatchImage(item)"
                  >
                    战绩图
                  </button>
                  <span
                    v-else-if="item.session_id && item.has_match_image && item.match_image_expired"
                    class="lr-img-expired"
                  >
                    战绩图已过期
                  </span>
                  <span v-if="item.counterparty_game_id" class="lr-chip">
                    {{ item.reason === 'transfer_out' ? '→' : '←' }} {{ item.counterparty_game_id }}
                  </span>
                </div>
                <div class="lr-meta">
                  <span>{{ formatShort(item.created_at) }}</span>
                  <span v-if="item.operator_name">· 经办：{{ item.operator_name }}</span>
                  <span v-if="item.note">· {{ item.note }}</span>
                </div>
              </div>
              <div class="lr-right">
                <div
                  class="lr-amt mono"
                  :class="isLedgerCredit(item.reason) ? 'amt-in' : 'amt-out'"
                >
                  {{ isLedgerCredit(item.reason) ? '+' : '-' }}¥{{ formatCents(item.amount_cents) }}
                </div>
                <div class="lr-after mono">
                  余 ¥{{ formatCents(item.balance_after_cents) }}
                </div>
              </div>
            </div>
            <el-empty
              v-if="!ledgerLoading && !ledgerItems.length"
              description="暂无押金或消费流水"
              :image-size="68"
            />
          </div>

          <div v-if="ledgerTotal > ledgerPageSize" class="pager-wrap">
            <el-pagination
              v-model:current-page="ledgerPage"
              :page-size="ledgerPageSize"
              :total="ledgerTotal"
              layout="prev, pager, next"
              small
              @current-change="loadLedger"
            />
          </div>
        </section>
      </template>

      <!-- Tab 2: 全员 ID 玩家墙 -->
      <template v-else>
        <section class="wall-bar">
          <el-input
            v-model="wallQuery"
            placeholder="搜索玩家 ID…"
            clearable
            class="wall-search"
            @input="onWallSearchInput"
            @clear="loadWall"
          />
          <div class="wall-legend">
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

        <section v-loading="wallLoading" class="wall-canvas">
          <div v-if="wallData.items.length" class="id-cloud">
            <button
              v-for="item in wallData.items"
              :key="item.id"
              type="button"
              class="id-pill"
              :class="`tier-${wallHeatTier(item.comment_count, wallData.max_comment_count)}`"
              @click="openComments(item)"
            >
              <span class="pill-name">{{ item.game_id }}</span>
              <span v-if="item.comment_count > 0" class="pill-count">{{ item.comment_count }}</span>
            </button>
          </div>
          <el-empty
            v-else-if="!wallLoading"
            description="没有匹配的玩家 ID"
            :image-size="72"
          />
        </section>
      </template>
    </main>

    <!-- 评论抽屉 -->
    <el-drawer
      v-model="drawerVisible"
      :title="activeTarget ? `${activeTarget.game_id} 的评论区（${commentsData.total_count}）` : '评论区'"
      size="min(480px, 100vw)"
      destroy-on-close
    >
      <div class="comment-drawer">
        <!-- 发表主评论 -->
        <div class="composer">
          <el-input
            v-model="newContent"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="写下对 TA 的评价或留言…"
          />
          <div class="composer-foot">
            <el-checkbox v-model="newAnonymous">匿名发布</el-checkbox>
            <el-button
              type="primary"
              size="small"
              :loading="posting"
              @click="submitComment()"
            >
              发布评论
            </el-button>
          </div>
        </div>

        <!-- 评论列表 -->
        <div v-loading="commentsLoading" class="comment-list">
          <div v-for="c in commentsData.items" :key="c.id" class="comment-card">
            <div class="c-head">
              <span class="c-author" :class="{ anon: c.is_anonymous }">
                {{ c.author_name }}
              </span>
              <span class="c-time">{{ formatShort(c.created_at) }}</span>
            </div>
            <div class="c-body">{{ c.content }}</div>
            <div class="c-actions">
              <button
                type="button"
                class="act-btn"
                :class="{ liked: c.liked }"
                @click="onToggleLike(c)"
              >
                👍 {{ c.like_count > 0 ? c.like_count : '赞' }}
              </button>
              <button
                type="button"
                class="act-btn"
                @click="startReply(c.id, c.author_player_id, c.author_name)"
              >
                回复
              </button>
              <button
                v-if="c.can_delete"
                type="button"
                class="act-btn danger"
                @click="onDeleteComment(c.id)"
              >
                删除
              </button>
            </div>

            <!-- 楼中楼回复 -->
            <div v-if="c.replies && c.replies.length" class="reply-list">
              <div v-for="r in c.replies" :key="r.id" class="reply-item">
                <div class="c-head">
                  <span class="c-author" :class="{ anon: r.is_anonymous }">
                    {{ r.author_name }}
                  </span>
                  <span v-if="r.reply_to_name" class="reply-to">
                    回复 {{ r.reply_to_name }}
                  </span>
                  <span class="c-time">{{ formatShort(r.created_at) }}</span>
                </div>
                <div class="c-body">{{ r.content }}</div>
                <div class="c-actions">
                  <button
                    type="button"
                    class="act-btn"
                    :class="{ liked: r.liked }"
                    @click="onToggleLike(r)"
                  >
                    👍 {{ r.like_count > 0 ? r.like_count : '赞' }}
                  </button>
                  <button
                    type="button"
                    class="act-btn"
                    @click="startReply(c.id, r.author_player_id, r.author_name)"
                  >
                    回复
                  </button>
                  <button
                    v-if="r.can_delete"
                    type="button"
                    class="act-btn danger"
                    @click="onDeleteComment(r.id)"
                  >
                    删除
                  </button>
                </div>
              </div>
            </div>

            <!-- 行内回复框 -->
            <div v-if="replyParentId === c.id" class="reply-composer">
              <el-input
                v-model="replyContent"
                size="small"
                maxlength="200"
                :placeholder="`回复 ${replyToLabel}…`"
                @keyup.enter="submitReply(c.id)"
              />
              <div class="reply-foot">
                <el-checkbox v-model="replyAnonymous" size="small">匿名</el-checkbox>
                <div class="spacer"></div>
                <el-button size="small" @click="cancelReply">取消</el-button>
                <el-button
                  type="primary"
                  size="small"
                  :loading="replyPosting"
                  @click="submitReply(c.id)"
                >
                  发送
                </el-button>
              </div>
            </div>
          </div>

          <el-empty
            v-if="!commentsLoading && !commentsData.items.length"
            description="还没有人评论 TA，来抢沙发吧"
            :image-size="68"
          />
        </div>
      </div>
    </el-drawer>

    <el-dialog
      v-model="imageDialogOpen"
      :title="`战绩图 · ${imageSessionTitle}`"
      width="min(92vw, 760px)"
      @closed="releaseImagePreview"
    >
      <div v-loading="imageLoading" class="match-image-wrap">
        <img v-if="imagePreviewUrl" :src="imagePreviewUrl" alt="场次战绩图" class="match-image-full" />
        <el-alert v-else-if="imageError" :title="imageError" type="info" show-icon :closable="false" />
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { playerErrorMessage, playerPortalApi } from '@/api/playerPortal'
import type {
  PlayerCheckinStatus,
  PlayerCommentItem,
  PlayerCommentsPayload,
  PlayerPortalLedgerItem,
  PlayerWallItem,
  PlayerWallPayload,
} from '@/api/types'
import { usePlayerAuthStore } from '@/stores/playerAuth'
import { formatShort } from '@/utils/datetime'
import { formatCents } from '@/utils/money'
import { isPlayerPortalHost, PLAYER_HOST_PATH } from '@/utils/playerDomain'
import { isLedgerCredit, LEDGER_REASON_LABELS, wallHeatTier } from '@/utils/wallHeat'

const route = useRoute()
const router = useRouter()
const playerAuth = usePlayerAuthStore()

const profile = computed(() => playerAuth.profile)
const activeTab = ref<'account' | 'wall'>('account')

// 账单 & 流水 & 频道签到
const accountLoading = ref(false)
const ledgerLoading = ref(false)
const ledgerItems = ref<PlayerPortalLedgerItem[]>([])
const ledgerTotal = ref(0)
const ledgerPage = ref(1)
const ledgerPageSize = 30
const checkin = ref<PlayerCheckinStatus | null>(null)
const imageDialogOpen = ref(false)
const imageSessionTitle = ref('')
const imageLoading = ref(false)
const imagePreviewUrl = ref('')
const imageError = ref('')

function releaseImagePreview() {
  if (imagePreviewUrl.value) {
    URL.revokeObjectURL(imagePreviewUrl.value)
    imagePreviewUrl.value = ''
  }
  imageError.value = ''
}

async function openMatchImage(item: PlayerPortalLedgerItem) {
  if (!item.session_id) return
  releaseImagePreview()
  imageSessionTitle.value = item.session_name || `场次 #${item.session_id}`
  imageDialogOpen.value = true
  imageLoading.value = true
  try {
    const blob = await playerPortalApi.fetchSessionMatchImageBlob(item.session_id)
    imagePreviewUrl.value = URL.createObjectURL(blob)
  } catch (err) {
    imageError.value = playerErrorMessage(err)
  } finally {
    imageLoading.value = false
  }
}

const checkinPercent = computed(() => {
  if (!checkin.value?.enabled) return 0
  const cycle = checkin.value.cycle_days || 20
  const cur = checkin.value.current_streak || 0
  return Math.min(100, Math.round((cur / cycle) * 100))
})

function formatYuanShort(cents: number): string {
  return (cents / 100).toFixed(2).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1')
}

// 玩家墙
const wallLoading = ref(false)
const wallQuery = ref('')
const wallData = ref<PlayerWallPayload>({
  items: [],
  max_comment_count: 0,
  total_players: 0,
  total_comments: 0,
})
let searchTimer: number | null = null

// 评论抽屉
const drawerVisible = ref(false)
const activeTarget = ref<PlayerWallItem | null>(null)
const commentsLoading = ref(false)
const commentsData = ref<PlayerCommentsPayload>({
  target: { id: 0, game_id: '' },
  total_count: 0,
  items: [],
})
const newContent = ref('')
const newAnonymous = ref(false)
const posting = ref(false)

// 楼中楼回复
const replyParentId = ref<number | null>(null)
const replyToPlayerId = ref<number | null>(null)
const replyToLabel = ref('')
const replyContent = ref('')
const replyAnonymous = ref(false)
const replyPosting = ref(false)

function reasonLabel(reason: string): string {
  return LEDGER_REASON_LABELS[reason] || reason
}

async function loadAccount() {
  accountLoading.value = true
  try {
    await playerAuth.fetchMe()
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    accountLoading.value = false
  }
}

async function loadLedger() {
  ledgerLoading.value = true
  try {
    const res = await playerPortalApi.myLedger(ledgerPage.value, ledgerPageSize)
    ledgerItems.value = res.items
    ledgerTotal.value = res.total
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    ledgerLoading.value = false
  }
}

async function loadCheckin() {
  try {
    checkin.value = await playerPortalApi.myCheckin()
  } catch {
    checkin.value = null
  }
}

async function loadAccountAndLedger() {
  await Promise.all([loadAccount(), loadLedger(), loadCheckin()])
}

async function loadWall() {
  wallLoading.value = true
  try {
    wallData.value = await playerPortalApi.wall(wallQuery.value.trim())
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    wallLoading.value = false
  }
}

function onWallSearchInput() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    void loadWall()
  }, 220)
}

function switchTab(next: 'account' | 'wall') {
  activeTab.value = next
  if (next === 'wall' && !wallData.value.items.length) {
    void loadWall()
  }
}

async function openComments(item: PlayerWallItem) {
  activeTarget.value = item
  drawerVisible.value = true
  newContent.value = ''
  cancelReply()
  await loadComments(item.id)
}

async function loadComments(targetId: number) {
  commentsLoading.value = true
  try {
    commentsData.value = await playerPortalApi.comments(targetId)
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    commentsLoading.value = false
  }
}

async function submitComment() {
  if (!activeTarget.value) return
  const text = newContent.value.trim()
  if (!text) {
    ElMessage.warning('请先写点内容')
    return
  }
  posting.value = true
  try {
    await playerPortalApi.createComment(activeTarget.value.id, {
      content: text,
      is_anonymous: newAnonymous.value,
    })
    newContent.value = ''
    ElMessage.success('评论已发布')
    await Promise.all([loadComments(activeTarget.value.id), loadWall()])
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    posting.value = false
  }
}

function startReply(parentId: number, authorId: number | null, authorName: string) {
  replyParentId.value = parentId
  replyToPlayerId.value = authorId
  replyToLabel.value = authorName
  replyContent.value = ''
  replyAnonymous.value = newAnonymous.value
}

function cancelReply() {
  replyParentId.value = null
  replyToPlayerId.value = null
  replyToLabel.value = ''
  replyContent.value = ''
}

async function submitReply(parentId: number) {
  if (!activeTarget.value) return
  const text = replyContent.value.trim()
  if (!text) {
    ElMessage.warning('请填写回复内容')
    return
  }
  replyPosting.value = true
  try {
    await playerPortalApi.createComment(activeTarget.value.id, {
      content: text,
      is_anonymous: replyAnonymous.value,
      parent_id: parentId,
      reply_to_player_id: replyToPlayerId.value,
    })
    cancelReply()
    ElMessage.success('回复成功')
    await Promise.all([loadComments(activeTarget.value.id), loadWall()])
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    replyPosting.value = false
  }
}

async function onToggleLike(item: PlayerCommentItem) {
  try {
    const res = await playerPortalApi.toggleLike(item.id)
    item.liked = res.liked
    item.like_count = res.like_count
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  }
}

async function onDeleteComment(commentId: number) {
  if (!activeTarget.value) return
  try {
    await ElMessageBox.confirm('确认删除这条评论吗？', '删除评论', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await playerPortalApi.deleteComment(commentId)
    ElMessage.success('已删除')
    await Promise.all([loadComments(activeTarget.value.id), loadWall()])
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  }
}

async function doLogout() {
  playerAuth.logout()
  if (!isPlayerPortalHost()) {
    await router.replace({ name: 'player-login' })
  }
}

onMounted(async () => {
  const token = typeof route.query.t === 'string' ? route.query.t.trim() : ''
  if (token) {
    try {
      await playerAuth.loginByToken(token)
      await router.replace(isPlayerPortalHost() ? PLAYER_HOST_PATH : { name: 'player-portal' })
    } catch (err) {
      ElMessage.error(playerErrorMessage(err))
      if (isPlayerPortalHost()) {
        await router.replace(PLAYER_HOST_PATH)
      } else {
        await router.replace({ name: 'player-login' })
      }
      return
    }
  }
  if (!playerAuth.isLoggedIn) {
    if (!isPlayerPortalHost()) {
      await router.replace({ name: 'player-login' })
    }
    return
  }
  await loadAccountAndLedger()
})

onUnmounted(() => {
  releaseImagePreview()
})
</script>

<style scoped>
.player-portal {
  min-height: 100vh;
  background: #f4f7f6;
  color: #16302d;
}

.portal-header {
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid #dfeae7;
}

.header-inner {
  max-width: 980px;
  margin: 0 auto;
  padding: 10px 14px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.brand-dot {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #0f766e, #115e59);
  color: #fff;
  font-weight: 800;
  display: grid;
  place-items: center;
  flex: none;
}

.brand-text {
  min-width: 0;
}

.shop-name {
  font-size: 13px;
  font-weight: 700;
  line-height: 1.2;
}

.player-id {
  font-size: 12px;
  color: #5b7570;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 140px;
}

.header-tabs {
  margin-left: auto;
  display: inline-flex;
  background: #eaf2f0;
  padding: 3px;
  border-radius: 10px;
  gap: 2px;
}

.tab-btn {
  border: none;
  background: transparent;
  padding: 6px 14px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #4b6863;
  cursor: pointer;
  transition: all 0.15s ease;
}

.tab-btn.active {
  background: #ffffff;
  color: #0f6b63;
  box-shadow: 0 1px 4px rgba(15, 86, 79, 0.12);
}

.logout-btn {
  color: #6b7f7b;
}

.portal-main {
  max-width: 980px;
  margin: 0 auto;
  padding: 16px 14px 36px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.balance-hero {
  background: linear-gradient(135deg, #0f6b63 0%, #11524d 100%);
  color: #ffffff;
  border-radius: 16px;
  padding: 18px 20px;
  box-shadow: 0 10px 24px rgba(15, 86, 79, 0.18);
}

.hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.hero-label {
  font-size: 13px;
  opacity: 0.85;
}

.hero-refresh {
  color: rgba(255, 255, 255, 0.9);
}

.hero-amount {
  font-size: 32px;
  font-weight: 800;
  margin: 6px 0 14px;
  letter-spacing: -0.5px;
}

.hero-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.18);
}

.hs-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.hs-item span {
  font-size: 11.5px;
  opacity: 0.8;
}

.hs-item b {
  font-size: 15px;
}

.card-panel {
  background: #ffffff;
  border: 1px solid #e1ece9;
  border-radius: 14px;
  padding: 14px 16px;
}

.checkin-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.checkin-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.checkin-streak {
  margin-left: 8px;
  font-size: 14px;
  font-weight: 700;
  color: #0f766e;
}

.checkin-milestones {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.m-chip {
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 999px;
  background: #f2f6f5;
  color: #5b7570;
  border: 1px solid #dfeae7;
}

.m-chip.reached {
  background: #e3f5f1;
  color: #0f6b63;
  border-color: #9ed7cd;
  font-weight: 600;
}

.checkin-tip {
  font-size: 12.5px;
  color: #294c47;
  line-height: 1.5;
}

.checkin-rewards {
  padding-top: 8px;
  border-top: 1px dashed #dfeae7;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.cr-title {
  font-size: 12px;
  font-weight: 600;
  color: #5b7570;
}

.cr-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12.5px;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.panel-title {
  font-size: 15px;
  font-weight: 700;
}

.ledger-list {
  display: flex;
  flex-direction: column;
}

.ledger-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 2px;
  border-bottom: 1px solid #eef4f2;
}

.ledger-row:last-child {
  border-bottom: none;
}

.lr-left {
  min-width: 0;
  flex: 1;
}

.lr-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.lr-reason {
  font-size: 14px;
  font-weight: 600;
}

.lr-chip {
  font-size: 11.5px;
  padding: 1px 7px;
  border-radius: 999px;
  background: #edf5f3;
  color: #2f615b;
}

.lr-meta {
  margin-top: 4px;
  font-size: 12px;
  color: #6b7f7b;
  word-break: break-word;
}

.lr-right {
  text-align: right;
  flex: none;
}

.lr-amt {
  font-size: 15px;
  font-weight: 700;
}

.amt-in {
  color: #0d8a5f;
}

.amt-out {
  color: #d14343;
}

.lr-after {
  font-size: 11.5px;
  color: #7c8f8b;
  margin-top: 2px;
}

.pager-wrap {
  display: flex;
  justify-content: center;
  margin-top: 12px;
}

/* 玩家墙 */
.wall-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  background: #ffffff;
  border: 1px solid #e1ece9;
  border-radius: 14px;
  padding: 12px 14px;
}

.wall-search {
  width: 240px;
  max-width: 100%;
}

.wall-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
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
  background: #ffffff;
  border: 1px solid #e1ece9;
  border-radius: 14px;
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

/* 评论抽屉 */
.comment-drawer {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 12px;
  border-bottom: 1px solid #e6efed;
}

.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.comment-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.comment-card {
  padding: 12px;
  border-radius: 12px;
  background: #f7faf9;
  border: 1px solid #e4eeec;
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
  color: #134e48;
}

.c-author.anon {
  color: #6b7f7b;
}

.reply-to {
  font-size: 12px;
  color: #5b7570;
}

.c-time {
  margin-left: auto;
  font-size: 11.5px;
  color: #879b97;
}

.c-body {
  margin-top: 6px;
  font-size: 14px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}

.c-actions {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.act-btn {
  border: none;
  background: transparent;
  padding: 2px 4px;
  font-size: 12px;
  color: #5f7873;
  cursor: pointer;
}

.act-btn:hover {
  color: #0f6b63;
}

.act-btn.liked {
  color: #0f6b63;
  font-weight: 700;
}

.act-btn.danger {
  color: #d14343;
}

.reply-list {
  margin-top: 10px;
  padding-left: 10px;
  border-left: 2px solid #d5e6e2;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reply-item {
  padding: 8px 10px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid #e9f1ef;
}

.reply-composer {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.reply-foot {
  display: flex;
  align-items: center;
  gap: 6px;
}

.spacer {
  flex: 1;
}

.muted {
  color: #6b7f7b;
}

.small {
  font-size: 12px;
}

.mono {
  font-variant-numeric: tabular-nums;
}

.lr-img-btn {
  padding: 1px 8px;
  border-radius: 999px;
  border: 1px solid #0f766e;
  background: #ffffff;
  color: #0f766e;
  font: inherit;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.lr-img-btn:hover {
  background: #e6f4f1;
}

.lr-img-expired {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: #f2f4f3;
  color: #8b9a97;
}

.match-image-wrap {
  min-height: 150px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.match-image-full {
  max-width: 100%;
  max-height: 75vh;
  border-radius: 8px;
  object-fit: contain;
}

@media (max-width: 600px) {
  .wall-search {
    width: 100%;
  }
  .hero-amount {
    font-size: 26px;
  }
}
</style>
