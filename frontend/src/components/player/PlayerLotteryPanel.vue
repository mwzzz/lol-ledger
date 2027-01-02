<template>
  <div class="lottery-panel">
    <!-- 顶部资格与进度卡片 -->
    <section class="card-panel lottery-hero">
      <div class="lh-head">
        <div>
          <div class="lh-title">今日幸运抽奖</div>
          <div class="lh-sub">
            打几局抽几局（仅计实扣茶水未撤回对局）· {{ lottery.reset_hint || '每天 00:00 重置（不跨天累加）' }}
          </div>
        </div>
        <el-tag v-if="lottery.pool_exhausted" type="info" size="small" effect="plain">
          奖池已空
        </el-tag>
        <el-tag v-else-if="lottery.can_draw" type="warning" size="small" effect="dark">
          可抽 {{ lottery.remaining_draws ?? 0 }} 次
        </el-tag>
        <el-tag v-else-if="lottery.daily_cap_reached" type="info" size="small" effect="plain">
          已达今日上限
        </el-tag>
        <el-tag v-else-if="(lottery.games_today ?? 0) > 0" type="success" size="small" effect="light">
          已全部抽完
        </el-tag>
        <el-tag v-else type="info" size="small" effect="plain">
          打 1 局解锁
        </el-tag>
      </div>

      <div class="lh-progress-row">
        <span class="lh-prog-label">
          今日对局 <b class="mono">{{ lottery.games_today ?? 0 }}</b> 局
          · 已抽 <b class="mono">{{ lottery.game_drawn_today ?? lottery.today_draws_count ?? 0 }}</b> 次
          <template v-if="lottery.max_draws_per_day">
            （上限 {{ lottery.max_draws_per_day }}）
          </template>
          <span v-if="(lottery.bonus_draws_remaining ?? 0) > 0" class="bonus-grant-pill">
            赠 {{ lottery.bonus_draws_remaining }} 次 · 长期有效
          </span>
        </span>
        <span class="lh-prog-pct mono">
          共剩 {{ lottery.remaining_draws ?? 0 }} 次
        </span>
      </div>
      <el-progress
        :percentage="progressPercent"
        :stroke-width="10"
        :show-text="false"
        color="#0f766e"
      />
      <div v-if="lottery.today_draw" class="lh-today-win">
        最近一次：<b>{{ lottery.today_draw.prize_name }}</b>
        <span v-if="lottery.today_draw.prize_type === 'deposit'" class="win-tag">
          +¥{{ formatYuanShort(lottery.today_draw.amount_cents) }} 已入账
        </span>
        <span v-else-if="lottery.today_draw.prize_type === 'custom'" class="win-tag pending">
          {{ lottery.today_draw.status === 'redeemed' ? '已核销' : '待店长核销' }}
        </span>
      </div>
      <div class="lh-expire-tip">
        <template v-if="(lottery.bonus_draws_remaining ?? 0) > 0">
          优先消耗今日对局次数（重置清零），再消耗管理赠送次数（长期有效）
        </template>
        <template v-else>
          对局次数须在重置前使用不跨天；支持联系管理手动添加抽奖次数（长期有效）
        </template>
      </div>
    </section>

    <!-- 九宫格跑马灯主体 -->
    <section class="card-panel board-card">
      <div class="lottery-grid" role="group" aria-label="幸运抽奖九宫格">
        <div
          v-for="cell in gridLayout"
          :key="cell.key"
          class="grid-cell-wrap"
          :class="{ 'is-center': cell.isCenter }"
        >
          <!-- 中间抽奖按钮 -->
          <button
            v-if="cell.isCenter"
            type="button"
            class="draw-btn"
            :class="{
              ready: lottery.can_draw && !spinning,
              spinning,
            }"
            :disabled="!canClickDraw"
            @click="onStartDraw"
          >
            <template v-if="spinning">
              <span class="draw-btn-main">抽奖中</span>
              <span class="draw-btn-sub">祝你好运</span>
            </template>
            <template v-else-if="lottery.pool_exhausted">
              <span class="draw-btn-main">已抽完</span>
              <span class="draw-btn-sub">等店长补货</span>
            </template>
            <template v-else-if="lottery.can_draw">
              <span class="draw-btn-main">立即抽奖</span>
              <span class="draw-btn-sub">剩 {{ lottery.remaining_draws ?? 0 }} 次</span>
            </template>
            <template v-else-if="lottery.daily_cap_reached">
              <span class="draw-btn-main">已达上限</span>
              <span class="draw-btn-sub">明日再来</span>
            </template>
            <template v-else-if="(lottery.games_today ?? 0) > 0">
              <span class="draw-btn-main">已抽完</span>
              <span class="draw-btn-sub">再打1局再抽</span>
            </template>
            <template v-else>
              <span class="draw-btn-main">暂无次数</span>
              <span class="draw-btn-sub">打1局或找管理加</span>
            </template>
          </button>

          <!-- 8 个奖品格子 -->
          <div
            v-else-if="cell.slot"
            class="prize-cell"
            :class="[
              `type-${cell.slot.prize_type}`,
              {
                active: activeIndex === cell.slot.slot_index,
                disabled: !cell.slot.enabled,
                soldout: cell.slot.is_sold_out,
              },
            ]"
          >
            <span v-if="cell.slot.is_sold_out" class="slot-corner soldout">已抽完</span>
            <span
              v-else-if="lottery.show_probability && cell.slot.enabled && cell.slot.probability_percent !== undefined"
              class="slot-corner prob mono"
            >
              {{ formatProb(cell.slot.probability_percent) }}%
            </span>

            <div class="prize-icon" aria-hidden="true">
              {{ prizeIcon(cell.slot) }}
            </div>
            <div class="prize-name">
              {{ cell.slot.enabled ? cell.slot.name : '未投放' }}
            </div>
            <div v-if="cell.slot.enabled && cell.slot.prize_type === 'deposit'" class="prize-amt mono">
              ¥{{ formatYuanShort(cell.slot.amount_cents) }}
            </div>
            <div
              v-else-if="lottery.show_probability && cell.slot.enabled && cell.slot.remaining !== null && cell.slot.remaining !== undefined"
              class="prize-stock"
            >
              余 {{ cell.slot.remaining }}
            </div>
          </div>
        </div>
      </div>

      <div class="board-foot">
        <span v-if="lottery.show_probability">
          已展示配置概率与剩余库存；奖品抽完时权重自动归入「谢谢参与」
        </span>
        <span v-else>现金押金自动入账，实物奖品中奖后请联系店长核销</span>
      </div>
    </section>

    <!-- 近期中奖播报 -->
    <section
      v-if="lottery.show_winners && lottery.recent_winners && lottery.recent_winners.length"
      class="card-panel winners-card"
    >
      <div class="panel-head">
        <span class="panel-title">近期手气播报</span>
        <span class="muted small">最近 {{ lottery.recent_winners.length }} 笔现金入账</span>
      </div>
      <div class="winners-list">
        <div v-for="w in lottery.recent_winners" :key="w.id" class="winner-row">
          <div class="w-left">
            <span class="w-name">{{ w.game_id }}</span>
            <span class="w-verb">抽中</span>
            <b class="w-prize">{{ w.prize_name }}</b>
          </div>
          <b class="w-amt amt-in mono">+¥{{ formatYuanShort(w.amount_cents) }}</b>
        </div>
      </div>
    </section>

    <!-- 我的中奖记录 -->
    <section class="card-panel history-card">
      <div class="panel-head">
        <span class="panel-title">我的抽奖记录</span>
        <span class="muted small">共 {{ (lottery.my_draws || []).length }} 条</span>
      </div>
      <div v-if="lottery.my_draws && lottery.my_draws.length" class="draw-history">
        <div v-for="d in lottery.my_draws" :key="d.id" class="dh-row">
          <div class="dh-left">
            <div class="dh-title">
              <b>{{ d.prize_name }}</b>
              <el-tag
                size="small"
                :type="statusTagType(d)"
                :effect="d.status === 'pending' ? 'dark' : 'light'"
              >
                {{ statusLabel(d) }}
              </el-tag>
              <el-tag v-if="d.source === 'grant'" size="small" type="primary" effect="plain">
                管理赠送
              </el-tag>
            </div>
            <div class="dh-meta muted small">
              {{ d.lottery_day }}<template v-if="d.draw_seq"> · 第 {{ d.draw_seq }} 次</template> · 当日 {{ d.games_count }} 局 · {{ formatShort(d.created_at) }}
              <span v-if="d.redeem_note"> · {{ d.redeem_note }}</span>
            </div>
          </div>
          <div class="dh-right mono">
            <span v-if="d.prize_type === 'deposit'" class="amt-in">
              +¥{{ formatYuanShort(d.amount_cents) }}
            </span>
            <span v-else-if="d.prize_type === 'custom'" class="amt-custom">实物</span>
            <span v-else class="muted">—</span>
          </div>
        </div>
      </div>
      <el-empty v-else description="还没有抽奖记录，今天打满局数来试试手气吧" :image-size="64" />
    </section>

    <!-- 中奖结果弹窗 -->
    <el-dialog
      v-model="resultVisible"
      :title="resultDraw?.prize_type === 'empty' ? '本次结果' : '恭喜中奖'"
      width="min(340px, 90vw)"
      align-center
      class="lottery-result-dialog"
    >
      <div v-if="resultDraw" class="result-body">
        <div class="result-icon">
          {{
            resultDraw.prize_type === 'deposit'
              ? '💰'
              : resultDraw.prize_type === 'custom'
                ? '🎁'
                : '🍀'
          }}
        </div>
        <div class="result-name">{{ resultDraw.prize_name }}</div>
        <div v-if="resultDraw.prize_type === 'deposit'" class="result-desc">
          <b class="amt-in mono">+¥{{ formatYuanShort(resultDraw.amount_cents) }}</b>
          已自动入账到你的现金押金余额
        </div>
        <div v-else-if="resultDraw.prize_type === 'custom'" class="result-desc">
          请联系店长或门店管理员出示此记录完成核销领取
        </div>
        <div v-else class="result-desc muted">差一点点就中大奖啦，明天满局数继续来抽！</div>
      </div>
      <template #footer>
        <el-button @click="resultVisible = false">关闭</el-button>
        <el-button
          v-if="lottery.can_draw"
          type="primary"
          @click="drawAgainFromDialog"
        >
          再抽 1 次（剩 {{ lottery.remaining_draws ?? 0 }} 次）
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onUnmounted, ref } from 'vue'

import { playerErrorMessage, playerPortalApi } from '@/api/playerPortal'
import type {
  LotteryDrawRow,
  PlayerLotteryDrawResult,
  PlayerLotterySlot,
  PlayerLotteryStatus,
} from '@/api/types'
import { formatShort } from '@/utils/datetime'
import { formatYuanShort } from '@/utils/money'

const props = defineProps<{
  lottery: PlayerLotteryStatus
}>()

const emit = defineEmits<{
  (e: 'drawn', result: PlayerLotteryDrawResult): void
}>()

// 九宫格顺时针布局：Row1(0,1,2) / Row2(7, 按钮, 3) / Row3(6,5,4)
const RING_LAYOUT = [0, 1, 2, 7, -1, 3, 6, 5, 4] as const

const spinning = ref(false)
const activeIndex = ref<number | null>(null)
const frozenSlots = ref<PlayerLotterySlot[] | null>(null)
const resultVisible = ref(false)
const resultDraw = ref<LotteryDrawRow | null>(null)

let spinTimer: number | null = null

const displaySlots = computed<PlayerLotterySlot[]>(() => {
  const source = frozenSlots.value ?? props.lottery.slots ?? []
  const byIndex = new Map<number, PlayerLotterySlot>()
  for (const s of source) byIndex.set(s.slot_index, s)
  const arr: PlayerLotterySlot[] = []
  for (let i = 0; i < 8; i++) {
    arr.push(
      byIndex.get(i) ?? {
        slot_index: i,
        name: '',
        prize_type: 'empty',
        amount_cents: 0,
        enabled: false,
        is_sold_out: false,
      },
    )
  }
  return arr
})

const gridLayout = computed(() =>
  RING_LAYOUT.map((slotIndex) => ({
    key: slotIndex === -1 ? 'center' : `slot-${slotIndex}`,
    isCenter: slotIndex === -1,
    slot: slotIndex === -1 ? null : displaySlots.value[slotIndex],
  })),
)

const progressPercent = computed(() => {
  const total = Number(props.lottery.total_chances_today ?? props.lottery.games_today ?? 0)
  const drawn = Number(props.lottery.game_drawn_today ?? props.lottery.today_draws_count ?? 0)
  if (total <= 0) return 0
  return Math.min(100, Math.round((drawn / total) * 100))
})

const canClickDraw = computed(() => Boolean(props.lottery.can_draw) && !spinning.value)

function prizeIcon(slot: PlayerLotterySlot): string {
  if (!slot.enabled) return '·'
  if (slot.prize_type === 'deposit') return '💰'
  if (slot.prize_type === 'custom') return '🎁'
  return '🍀'
}

function formatProb(val: number): string {
  return Number(val.toFixed(2)).toString()
}

function statusLabel(d: LotteryDrawRow): string {
  if (d.prize_type === 'empty') return '谢谢参与'
  if (d.prize_type === 'deposit') return '已入账'
  return d.status === 'redeemed' ? '已核销' : '待核销'
}

function statusTagType(d: LotteryDrawRow): 'success' | 'warning' | 'info' {
  if (d.prize_type === 'empty') return 'info'
  if (d.prize_type === 'deposit') return 'success'
  return d.status === 'redeemed' ? 'success' : 'warning'
}

function clearSpinTimer() {
  if (spinTimer !== null) {
    window.clearTimeout(spinTimer)
    spinTimer = null
  }
}

function runDecelToTarget(targetSlot: number, onDone: () => void) {
  const current = activeIndex.value ?? 0
  const steps = 4 * 8 + ((targetSlot - current + 8) % 8)
  let step = 0

  const tick = () => {
    step += 1
    activeIndex.value = (current + step) % 8
    if (step >= steps) {
      spinTimer = window.setTimeout(onDone, 420)
      return
    }
    const remaining = steps - step
    let delay = 68
    if (remaining <= 2) delay = 300
    else if (remaining <= 4) delay = 210
    else if (remaining <= 7) delay = 145
    else if (remaining <= 12) delay = 100
    spinTimer = window.setTimeout(tick, delay)
  }

  tick()
}

async function onStartDraw() {
  if (!canClickDraw.value) return
  clearSpinTimer()
  spinning.value = true
  frozenSlots.value = [...displaySlots.value]
  activeIndex.value = 0

  // 请求进行中先匀速预转，避免接口耗时导致界面僵住
  let idleTick = true
  const preSpin = () => {
    if (!idleTick) return
    activeIndex.value = ((activeIndex.value ?? 0) + 1) % 8
    spinTimer = window.setTimeout(preSpin, 85)
  }
  spinTimer = window.setTimeout(preSpin, 85)

  let res: PlayerLotteryDrawResult
  try {
    res = await playerPortalApi.drawLottery()
  } catch (err) {
    idleTick = false
    clearSpinTimer()
    spinning.value = false
    activeIndex.value = null
    frozenSlots.value = null
    ElMessage.error(playerErrorMessage(err))
    return
  }

  idleTick = false
  clearSpinTimer()
  runDecelToTarget(res.draw.slot_index, () => {
    spinning.value = false
    frozenSlots.value = null
    resultDraw.value = res.draw
    resultVisible.value = true
    emit('drawn', res)
  })
}

function drawAgainFromDialog() {
  resultVisible.value = false
  void onStartDraw()
}

onUnmounted(() => {
  clearSpinTimer()
})
</script>

<style scoped>
.lottery-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card-panel {
  background: #ffffff;
  border: 1px solid #e2ece9;
  border-radius: 16px;
  padding: 16px 18px;
  box-shadow: 0 2px 10px rgba(15, 118, 110, 0.04);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.panel-title {
  font-size: 14.5px;
  font-weight: 700;
  color: #13312e;
}

.lh-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.lh-title {
  font-size: 16px;
  font-weight: 700;
  color: #13312e;
}

.lh-sub {
  margin-top: 3px;
  font-size: 12px;
  color: #6b807c;
}

.lh-progress-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 13px;
  color: #35524e;
}

.lh-prog-pct {
  font-size: 12.5px;
  font-weight: 700;
  color: #0f766e;
}

.lh-today-win {
  margin-top: 10px;
  font-size: 13px;
  color: #13312e;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.lh-expire-tip {
  margin-top: 8px;
  font-size: 12px;
  color: #7c918e;
}

.bonus-grant-pill {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  color: #0369a1;
  background: #e0f2fe;
}

.win-tag {
  font-size: 11.5px;
  font-weight: 600;
  color: #047857;
  background: #ecfdf5;
  padding: 2px 8px;
  border-radius: 999px;
}

.win-tag.pending {
  color: #b45309;
  background: #fffbeb;
}

.board-card {
  background: linear-gradient(160deg, #fffdf8 0%, #f1f8f6 100%);
  border-color: #d7e8e3;
}

.lottery-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  max-width: 440px;
  margin: 0 auto;
}

.grid-cell-wrap {
  aspect-ratio: 1 / 0.92;
  min-width: 0;
}

.prize-cell {
  position: relative;
  width: 100%;
  height: 100%;
  border-radius: 14px;
  padding: 10px 6px 8px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  background: #ffffff;
  border: 2px solid #e1ece8;
  transition: transform 0.08s ease, border-color 0.08s ease, box-shadow 0.08s ease, background 0.08s ease;
}

.prize-cell.type-deposit {
  background: linear-gradient(180deg, #ffffff 0%, #fff9eb 100%);
  border-color: #f3dfb0;
}

.prize-cell.type-custom {
  background: linear-gradient(180deg, #ffffff 0%, #fdf2f8 100%);
  border-color: #f5d0e3;
}

.prize-cell.type-empty {
  background: #f8faf9;
}

.prize-cell.disabled {
  background: #f4f6f6;
  border-style: dashed;
  border-color: #dce4e2;
  color: #9aa9a6;
}

.prize-cell.soldout {
  opacity: 0.62;
  filter: grayscale(0.35);
}

.prize-cell.active {
  border-color: #f59e0b;
  background: linear-gradient(180deg, #fff7d6 0%, #fde68a 100%);
  box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.28), 0 8px 18px rgba(245, 158, 11, 0.24);
  transform: scale(1.04);
  z-index: 2;
}

.slot-corner {
  position: absolute;
  top: 5px;
  right: 5px;
  font-size: 10px;
  line-height: 1;
  padding: 2px 5px;
  border-radius: 999px;
}

.slot-corner.prob {
  color: #0f766e;
  background: rgba(15, 118, 110, 0.1);
}

.slot-corner.soldout {
  color: #991b1b;
  background: #fee2e2;
}

.prize-icon {
  font-size: 24px;
  line-height: 1.1;
  margin-bottom: 4px;
}

.prize-name {
  font-size: 12.5px;
  font-weight: 700;
  color: #1c3532;
  line-height: 1.25;
  max-width: 100%;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.prize-cell.disabled .prize-name {
  color: #94a3a0;
  font-weight: 500;
}

.prize-amt {
  margin-top: 2px;
  font-size: 11.5px;
  font-weight: 700;
  color: #b45309;
}

.prize-stock {
  margin-top: 2px;
  font-size: 10.5px;
  color: #6b807c;
}

.draw-btn {
  width: 100%;
  height: 100%;
  border: none;
  border-radius: 14px;
  background: #cbd8d5;
  color: #546966;
  cursor: not-allowed;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  font-family: inherit;
  transition: transform 0.12s ease, box-shadow 0.15s ease;
}

.draw-btn.ready {
  cursor: pointer;
  color: #ffffff;
  background: linear-gradient(145deg, #f59e0b 0%, #ea580c 100%);
  box-shadow: 0 8px 20px rgba(234, 88, 12, 0.34);
  animation: drawPulse 2s ease-in-out infinite;
}

.draw-btn.ready:hover {
  transform: scale(1.03);
}

.draw-btn.ready:active {
  transform: scale(0.97);
}

.draw-btn.spinning {
  cursor: wait;
  color: #ffffff;
  background: linear-gradient(145deg, #0f766e 0%, #0d9488 100%);
  box-shadow: 0 6px 16px rgba(15, 118, 110, 0.3);
}

.draw-btn-main {
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0.5px;
}

.draw-btn-sub {
  font-size: 11px;
  opacity: 0.9;
}

@keyframes drawPulse {
  0%, 100% {
    box-shadow: 0 8px 20px rgba(234, 88, 12, 0.32), 0 0 0 0 rgba(245, 158, 11, 0.4);
  }
  50% {
    box-shadow: 0 8px 24px rgba(234, 88, 12, 0.42), 0 0 0 6px rgba(245, 158, 11, 0);
  }
}

.board-foot {
  margin-top: 12px;
  text-align: center;
  font-size: 11.5px;
  color: #6b807c;
}

.winners-list,
.draw-history {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.winner-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #f6fbf9;
  font-size: 13px;
}

.w-left {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  flex-wrap: wrap;
}

.w-name {
  font-weight: 600;
  color: #13312e;
}

.w-verb {
  color: #6b807c;
  font-size: 12px;
}

.w-prize {
  color: #c2410c;
}

.dh-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid #edf3f1;
}

.dh-row:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.dh-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  color: #13312e;
}

.dh-meta {
  margin-top: 3px;
}

.dh-right {
  flex: none;
  font-size: 13.5px;
  font-weight: 700;
}

.amt-in {
  color: #059669;
}

.amt-custom {
  color: #db2777;
  font-size: 12px;
}

.muted {
  color: #7c918e;
}

.small {
  font-size: 12px;
}

.mono {
  font-variant-numeric: tabular-nums;
}

.result-body {
  text-align: center;
  padding: 12px 6px 4px;
}

.result-icon {
  font-size: 48px;
  line-height: 1.1;
  margin-bottom: 10px;
}

.result-name {
  font-size: 20px;
  font-weight: 800;
  color: #13312e;
  margin-bottom: 8px;
}

.result-desc {
  font-size: 13.5px;
  line-height: 1.6;
  color: #46605c;
}

@media (max-width: 420px) {
  .lottery-grid {
    gap: 7px;
  }

  .prize-cell {
    padding: 8px 4px 6px;
    border-radius: 12px;
  }

  .prize-icon {
    font-size: 20px;
  }

  .prize-name {
    font-size: 11.5px;
  }

  .draw-btn-main {
    font-size: 14px;
  }
}
</style>
