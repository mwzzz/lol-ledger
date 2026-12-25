<template>
  <div class="player-portal">
    <!-- 顶部栏 -->
    <header class="portal-header">
      <div class="header-inner">
        <div class="brand">
          <img :src="brandIcon" alt="LOL" class="brand-dot-img" />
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
            v-if="myHonor?.enabled"
            type="button"
            class="tab-btn"
            :class="{ active: activeTab === 'honors' }"
            @click="switchTab('honors')"
          >
            荣誉榜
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

        <!-- 我的荣誉徽章卡片 -->
        <section
          v-if="myHonor?.enabled"
          class="card-panel honor-hero-card"
          @click="switchTab('honors')"
        >
          <template v-if="myHonor.has_record && myHonor.entry">
            <img
              :src="myHonor.entry.is_ranked ? myHonor.entry.tier_icon : myHonor.entry.provisional_tier_icon"
              :alt="myHonor.entry.tier_label"
              class="hh-badge"
              :class="{ muted: !myHonor.entry.is_ranked }"
            />
            <div class="hh-body">
              <div class="hh-top">
                <span class="hh-tier" :style="{ color: myHonor.entry.is_ranked ? myHonor.entry.tier_color : '#5b7570' }">
                  {{ myHonor.entry.tier_label }}
                </span>
                <span v-if="myHonor.entry.is_ranked" class="hh-rank mono">
                  第 {{ myHonor.entry.rank }} 名 / {{ myHonor.total_ranked }} 人
                </span>
                <span v-else class="hh-rank mono">
                  {{ myHonor.entry.games }}/{{ myHonor.entry.min_games }} 局定级
                </span>
              </div>
              <div class="hh-score-line">
                <b class="mono hh-score">{{ myHonor.entry.score }}</b>
                <span class="hh-score-name">{{ myHonor.score_name }}</span>
                <span class="hh-rec mono">
                  {{ myHonor.entry.wins }}胜{{ myHonor.entry.losses }}负 · {{ myHonor.entry.win_rate.toFixed(1) }}%
                </span>
              </div>
            </div>
            <span class="hh-go">看榜单 ›</span>
          </template>
          <template v-else>
            <img src="/horse-icons/middle-horse.png" alt="荣誉榜" class="hh-badge muted" />
            <div class="hh-body">
              <div class="hh-top">
                <span class="panel-title">{{ myHonor.score_name }}荣誉榜</span>
              </div>
              <div class="checkin-tip">
                参与清包对局满 {{ myHonor.min_games }} 局即可定级亮徽章，点此查看全店排行
              </div>
            </div>
            <span class="hh-go">看榜单 ›</span>
          </template>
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

      <!-- Tab 2: 荣誉榜 -->
      <template v-else-if="activeTab === 'honors'">
        <section class="card-panel p-honor-panel">
          <div class="panel-head">
            <div>
              <span class="panel-title">{{ honorBoard.score_name || myHonor?.score_name || '荣誉榜' }}</span>
              <span class="muted small" style="margin-left: 8px">
                {{ honorBoard.period_label || '全部历史' }} · {{ honorBoard.total_sessions }} 场
              </span>
            </div>
            <el-button link size="small" :loading="honorLoading" @click="loadHonors">刷新</el-button>
          </div>

          <div class="p-honor-controls">
            <div class="p-seg">
              <button
                v-for="opt in honorPeriodOptions"
                :key="opt.value"
                type="button"
                class="p-seg-btn"
                :class="{ active: honorPeriod === opt.value }"
                @click="switchHonorPeriod(opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
            <div class="p-seg">
              <button
                v-for="opt in honorSortOptions"
                :key="opt.value"
                type="button"
                class="p-seg-btn"
                :class="{ active: honorSort === opt.value }"
                @click="switchHonorSort(opt.value)"
              >
                {{ opt.value === 'score' ? (honorBoard.score_name || '积分') : opt.label }}
              </button>
            </div>
            <el-input
              v-model="honorQuery"
              placeholder="搜玩家 ID…"
              clearable
              size="small"
              class="p-honor-search"
              @input="onHonorSearchInput"
              @clear="loadHonors"
            />
          </div>

          <div class="p-tier-chips">
            <button
              type="button"
              class="p-tier-btn"
              :class="{ active: honorTier === '' }"
              @click="selectHonorTier('')"
            >
              全部 {{ honorBoard.total_players }}
            </button>
            <button
              v-for="t in honorBoard.tiers"
              :key="t.key"
              type="button"
              class="p-tier-btn"
              :class="{ active: honorTier === t.key }"
              @click="selectHonorTier(t.key)"
            >
              <img :src="t.icon" :alt="t.label" class="p-tier-ico" />
              {{ t.label }} {{ honorBoard.tier_counts[t.key] || 0 }}
            </button>
          </div>

          <div v-loading="honorLoading" class="p-honor-list">
            <div
              v-for="item in honorBoard.items"
              :key="item.game_id"
              class="p-honor-row"
              :class="{ 'is-me': item.game_id === profile?.game_id }"
            >
              <span class="p-rank mono" :class="item.rank && item.rank <= 3 ? `top-${item.rank}` : ''">
                {{ item.rank }}
              </span>
              <img :src="item.tier_icon" :alt="item.tier_label" class="p-row-horse" />
              <div class="p-row-mid">
                <div class="p-row-name">
                  <b>{{ item.game_id }}</b>
                  <span v-if="item.game_id === profile?.game_id" class="me-tag">我</span>
                </div>
                <div class="p-row-meta mono">
                  <span :style="{ color: item.tier_color }">{{ item.tier_label }}</span>
                  · {{ item.wins }}胜{{ item.losses }}负（{{ item.win_rate.toFixed(1) }}%）
                  <span v-if="item.current_streak >= 2" class="streak-win">· {{ item.current_streak }}连胜</span>
                  <span v-else-if="item.current_streak <= -2" class="streak-loss">· {{ Math.abs(item.current_streak) }}连败</span>
                </div>
              </div>
              <div class="p-row-right mono">
                <b>{{ item.score }}</b>
                <span :class="item.net_wins > 0 ? 'amt-in' : item.net_wins < 0 ? 'amt-out' : 'muted'">
                  净{{ item.net_wins > 0 ? `+${item.net_wins}` : item.net_wins }}
                </span>
              </div>
            </div>
            <el-empty
              v-if="!honorLoading && !honorBoard.items.length"
              description="暂无正式上榜玩家"
              :image-size="68"
            />
          </div>

          <div v-if="honorBoard.unranked_items.length && !honorTier" class="p-unranked-wrap">
            <div class="cr-title">定级中（{{ honorBoard.unranked_items.length }} 人 · 满 {{ honorBoard.config.min_games }} 局上榜）</div>
            <div class="p-unranked-list">
              <div v-for="u in honorBoard.unranked_items" :key="u.game_id" class="p-unranked-pill">
                <img :src="u.provisional_tier_icon" :alt="u.provisional_tier_label" class="p-tier-ico" />
                <span>{{ u.game_id }}</span>
                <span class="mono muted">{{ u.games }}/{{ u.min_games }}局 · {{ u.score }}分</span>
              </div>
            </div>
          </div>
        </section>
      </template>

      <!-- Tab 3: 全员 ID 玩家墙 -->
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

import brandIcon from '@/assets/brand-icon.png'
import { playerErrorMessage, playerPortalApi } from '@/api/playerPortal'
import type {
  HonorBoardPayload,
  HonorPeriod,
  HonorSort,
  PlayerCheckinStatus,
  PlayerCommentItem,
  PlayerCommentsPayload,
  PlayerHonorStatus,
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
const activeTab = ref<'account' | 'honors' | 'wall'>('account')

// 账单 & 流水 & 频道签到 & 荣誉榜
const accountLoading = ref(false)
const ledgerLoading = ref(false)
const ledgerItems = ref<PlayerPortalLedgerItem[]>([])
const ledgerTotal = ref(0)
const ledgerPage = ref(1)
const ledgerPageSize = 30
const checkin = ref<PlayerCheckinStatus | null>(null)
const myHonor = ref<PlayerHonorStatus | null>(null)
const honorLoading = ref(false)
const honorPeriod = ref<HonorPeriod>('season')
const honorSort = ref<HonorSort>('score')
const honorTier = ref('')
const honorQuery = ref('')
let honorSearchTimer: number | null = null
const honorPeriodOptions: { value: HonorPeriod; label: string }[] = [
  { value: 'season', label: '赛季' },
  { value: 'all', label: '全部' },
  { value: 'month', label: '本月' },
  { value: 'week', label: '本周' },
  { value: '30d', label: '近30天' },
]
const honorSortOptions: { value: HonorSort; label: string }[] = [
  { value: 'score', label: '积分' },
  { value: 'net_wins', label: '净胜' },
  { value: 'win_rate', label: '胜率' },
]
const honorBoard = ref<HonorBoardPayload>({
  merchant_name: '',
  config: {
    enabled: false,
    public_enabled: false,
    score_name: '极光分',
    base_score: 1000,
    win_delta: 25,
    loss_delta: 20,
    floor_enabled: true,
    min_score: 0,
    min_games: 5,
    season_start_date: '',
  },
  total_sessions: 0,
  total_ranked: 0,
  total_unranked: 0,
  total_players: 0,
  tier_counts: { unicorn: 0, top: 0, middle: 0, low: 0, niuma: 0, unranked: 0 },
  tiers: [],
  items: [],
  unranked_items: [],
})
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

async function loadMyHonor() {
  try {
    myHonor.value = await playerPortalApi.myHonor(honorPeriod.value)
  } catch {
    myHonor.value = null
  }
}

async function loadHonors() {
  honorLoading.value = true
  try {
    honorBoard.value = await playerPortalApi.honors({
      period: honorPeriod.value,
      sort: honorSort.value,
      tier: honorTier.value || undefined,
      q: honorQuery.value.trim() || undefined,
    })
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    honorLoading.value = false
  }
}

function switchHonorPeriod(next: HonorPeriod) {
  honorPeriod.value = next
  void loadHonors()
}

function switchHonorSort(next: HonorSort) {
  honorSort.value = next
  void loadHonors()
}

function selectHonorTier(next: string) {
  honorTier.value = next
  void loadHonors()
}

function onHonorSearchInput() {
  if (honorSearchTimer) window.clearTimeout(honorSearchTimer)
  honorSearchTimer = window.setTimeout(() => {
    void loadHonors()
  }, 220)
}

async function loadAccountAndLedger() {
  await Promise.all([loadAccount(), loadLedger(), loadCheckin(), loadMyHonor()])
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

function switchTab(next: 'account' | 'honors' | 'wall') {
  activeTab.value = next
  if (next === 'wall' && !wallData.value.items.length) {
    void loadWall()
  }
  if (next === 'honors' && !honorBoard.value.items.length && !honorBoard.value.unranked_items.length) {
    void loadHonors()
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

.brand-dot-img {
  width: 34px;
  height: 34px;
  object-fit: contain;
  flex: none;
  display: block;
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

.honor-hero-card {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  background: linear-gradient(125deg, #ffffff 0%, #f6f3ff 100%);
  border-color: #dfd6fb;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.honor-hero-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 18px rgba(109, 93, 252, 0.12);
}

.hh-badge {
  width: 56px;
  height: 56px;
  object-fit: contain;
  flex: none;
}

.hh-badge.muted {
  opacity: 0.7;
}

.hh-body {
  flex: 1;
  min-width: 0;
}

.hh-top {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.hh-tier {
  font-size: 14px;
  font-weight: 700;
}

.hh-rank {
  font-size: 12px;
  color: #5b7570;
}

.hh-score-line {
  margin-top: 2px;
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}

.hh-score {
  font-size: 22px;
  color: #16302d;
}

.hh-score-name {
  font-size: 12px;
  color: #6b7f7b;
}

.hh-rec {
  font-size: 12px;
  color: #294c47;
}

.hh-go {
  flex: none;
  font-size: 12.5px;
  font-weight: 600;
  color: #6d28d9;
}

.p-honor-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.p-honor-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.p-seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 999px;
  background: #edf4f2;
  gap: 2px;
}

.p-seg-btn {
  border: none;
  background: transparent;
  padding: 4px 10px;
  border-radius: 999px;
  font: inherit;
  font-size: 12px;
  color: #486460;
  cursor: pointer;
}

.p-seg-btn.active {
  background: #ffffff;
  color: #0f766e;
  font-weight: 700;
  box-shadow: 0 1px 4px rgba(15, 118, 110, 0.14);
}

.p-honor-search {
  width: 170px;
  margin-left: auto;
}

.p-tier-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.p-tier-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 9px;
  border-radius: 999px;
  border: 1px solid #dfeae7;
  background: #f7faf9;
  font: inherit;
  font-size: 12px;
  color: #2d4c47;
  cursor: pointer;
}

.p-tier-btn.active {
  border-color: #7c3aed;
  background: #f3efff;
  color: #5b21b6;
  font-weight: 600;
}

.p-tier-ico {
  width: 20px;
  height: 20px;
  object-fit: contain;
}

.p-honor-list {
  display: flex;
  flex-direction: column;
}

.p-honor-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 6px;
  border-bottom: 1px solid #eef4f2;
  border-radius: 8px;
}

.p-honor-row:last-child {
  border-bottom: none;
}

.p-honor-row.is-me {
  background: #f3efff;
}

.p-rank {
  width: 26px;
  height: 26px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  font-size: 12.5px;
  font-weight: 700;
  background: #edf4f2;
  flex: none;
}

.p-rank.top-1 {
  background: linear-gradient(135deg, #fde047, #f59e0b);
  color: #451a03;
}

.p-rank.top-2 {
  background: linear-gradient(135deg, #e2e8f0, #94a3b8);
  color: #0f172a;
}

.p-rank.top-3 {
  background: linear-gradient(135deg, #fed7aa, #c2410c);
  color: #ffffff;
}

.p-row-horse {
  width: 40px;
  height: 40px;
  object-fit: contain;
  flex: none;
}

.p-row-mid {
  flex: 1;
  min-width: 0;
}

.p-row-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
}

.p-row-name b {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.me-tag {
  font-size: 10px;
  padding: 0 5px;
  border-radius: 999px;
  background: #7c3aed;
  color: #fff;
  font-weight: 600;
}

.p-row-meta {
  font-size: 11.5px;
  color: #6b7f7b;
  margin-top: 2px;
}

.streak-win {
  color: #0d8a5f;
  font-weight: 600;
}

.streak-loss {
  color: #d14343;
  font-weight: 600;
}

.p-row-right {
  text-align: right;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 1px;
  flex: none;
}

.p-row-right b {
  font-size: 16px;
}

.p-row-right span {
  font-size: 11.5px;
}

.p-unranked-wrap {
  padding-top: 10px;
  border-top: 1px dashed #dfeae7;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.p-unranked-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.p-unranked-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  border-radius: 999px;
  background: #f4f7f6;
  font-size: 12px;
}

@media (max-width: 600px) {
  .wall-search,
  .p-honor-search {
    width: 100%;
    margin-left: 0;
  }
  .hero-amount {
    font-size: 26px;
  }
}
</style>
