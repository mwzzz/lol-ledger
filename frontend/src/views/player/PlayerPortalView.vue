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
            v-if="myLottery?.enabled"
            type="button"
            class="tab-btn"
            :class="{ active: activeTab === 'lottery' }"
            @click="switchTab('lottery')"
          >
            抽奖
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

        <section
          v-if="myLottery?.enabled"
          class="card-panel lottery-hero-card"
          :class="{ ready: myLottery.can_draw }"
          @click="switchTab('lottery')"
        >
          <div class="lh-card-icon" aria-hidden="true">🎁</div>
          <div class="hh-body">
            <div class="hh-top">
              <span class="panel-title">幸运九宫格抽奖</span>
              <el-tag v-if="myLottery.pool_exhausted" type="info" size="small" effect="plain">
                奖池已空
              </el-tag>
              <el-tag v-else-if="myLottery.can_draw" type="warning" size="small" effect="dark">
                可抽 {{ myLottery.remaining_draws ?? 0 }} 次
              </el-tag>
              <el-tag v-else-if="myLottery.daily_cap_reached" type="info" size="small" effect="plain">
                已达上限
              </el-tag>
              <el-tag v-else-if="(myLottery.games_today ?? 0) > 0" type="success" size="small" effect="light">
                已抽 {{ myLottery.today_draws_count ?? 0 }} / {{ myLottery.games_today ?? 0 }}
              </el-tag>
              <el-tag v-else type="info" size="small" effect="plain">
                打 1 局抽 1 次
              </el-tag>
            </div>
            <div class="checkin-tip">
              <template v-if="myLottery.pool_exhausted">
                今日奖池已全部抽完，等待店长补货后开放
              </template>
              <template v-else-if="myLottery.can_draw">
                今日 <b>{{ myLottery.games_today ?? 0 }}</b> 局，还有 <b>{{ myLottery.remaining_draws ?? 0 }}</b> 次可抽<template v-if="(myLottery.bonus_draws_remaining ?? 0) > 0">（含管理赠送 <b>{{ myLottery.bonus_draws_remaining }}</b> 次，长期有效）</template>
              </template>
              <template v-else-if="myLottery.daily_cap_reached">
                今日对局已达上限（{{ myLottery.max_draws_per_day }} 次），可联系管理添加额外次数
              </template>
              <template v-else-if="(myLottery.games_today ?? 0) > 0">
                今日 {{ myLottery.games_today }} 局次数已用完，再打 1 局或联系管理添加
              </template>
              <template v-else>
                每打 <b>1</b> 局得 <b>1</b> 次（当日有效）；也支持找管理手动加次数
              </template>
            </div>
          </div>
          <span class="hh-go lottery-go">{{ myLottery.can_draw ? '去抽奖 ›' : '查看 ›' }}</span>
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

      <!-- Tab 2: 幸运抽奖 -->
      <template v-else-if="activeTab === 'lottery' && myLottery?.enabled">
        <PlayerLotteryPanel :lottery="myLottery" @drawn="onLotteryDrawn" />
      </template>

      <!-- Tab 3: 荣誉榜 -->
      <template v-else-if="activeTab === 'honors'">
        <section class="card-panel p-honor-panel">
          <div class="panel-head">
            <div class="p-honor-title-wrap">
              <span class="panel-title">{{ honorBoard.score_name || myHonor?.score_name || '荣誉榜' }}</span>
              <span class="muted small">
                {{ honorBoard.period_label || '全部历史' }} · {{ honorBoard.total_sessions }} 场
              </span>
            </div>
            <div class="p-head-actions">
              <button
                type="button"
                class="p-rule-toggle"
                @click="showHonorRule = !showHonorRule"
              >
                {{ showHonorRule ? '收起规则' : '积分规则' }}
              </button>
              <el-button link size="small" :loading="honorLoading" @click="loadHonors">刷新</el-button>
            </div>
          </div>

          <!-- 一句话积分规则（动态读配置） -->
          <div class="p-score-rule-bar">
            <span>
              初始 <b>{{ honorBoard.config.base_score }}</b> 分 · 赢
              <b class="amt-in">+{{ honorBoard.config.win_delta }}</b> / 输
              <b class="amt-out">-{{ honorBoard.config.loss_delta }}</b>
              <template v-if="honorBoard.config.floor_enabled">
                · 保底 <b>{{ honorBoard.config.min_score }}</b>
              </template>
              · 满 <b>{{ honorBoard.config.min_games }}</b> 局定级
            </span>
            <button
              type="button"
              class="p-motto-trigger"
              @click="openMottoDialog"
            >
              <template v-if="myMotto">
                宣言：「{{ myMotto }}」<span>修改</span>
              </template>
              <template v-else>
                + 设我的荣誉宣言
              </template>
            </button>
          </div>

          <!-- 展开后的五档门槛与口径说明 -->
          <div v-if="showHonorRule" class="p-rule-detail">
            <div class="p-rule-tiers">
              <span v-for="t in honorBoard.tiers" :key="t.key" class="p-rule-tier-chip">
                <img :src="t.icon" :alt="t.label" class="p-tier-ico" />
                <b :style="{ color: t.color }">{{ t.label }}</b>
                <span class="mono muted">{{ t.range_text }}</span>
              </span>
            </div>
            <div class="p-rule-note">
              同分依次按：胜率 → 胜场 → 总局数 → 游戏 ID 排序；切换周期按该时段重新回放计算。
            </div>
          </div>

          <!-- #9 频道荣誉快讯小喇叭 -->
          <div
            v-if="currentHighlight"
            class="p-ticker"
            :class="`kind-${currentHighlight.kind}`"
            @click="nextHighlight"
          >
            <span class="p-ticker-badge">快讯</span>
            <span class="p-ticker-icon">{{ currentHighlight.icon }}</span>
            <span class="p-ticker-text">{{ currentHighlight.text }}</span>
            <span v-if="currentHighlight.played_at" class="p-ticker-time">
              {{ formatRelativeActive(currentHighlight.played_at) }}
            </span>
            <button
              v-if="currentHighlight.player_id"
              type="button"
              class="p-ticker-go"
              @click.stop="openHonorProfile(currentHighlight.player_id)"
            >
              看TA ›
            </button>
          </div>

          <!-- #2 频道趣味称号墙 -->
          <div v-if="honorBoard.title_leaders && honorBoard.title_leaders.length" class="p-titles-strip">
            <button
              v-for="leader in honorBoard.title_leaders"
              :key="leader.key"
              type="button"
              class="p-title-card"
              :style="{ '--tc': leader.color }"
              @click="leader.player_id && openHonorProfile(leader.player_id)"
            >
              <div class="ptc-head">
                <span class="ptc-icon">{{ leader.icon }}</span>
                <span class="ptc-label" :style="{ color: leader.color }">{{ leader.label }}</span>
              </div>
              <div class="ptc-player">
                <img v-if="leader.tier_icon" :src="leader.tier_icon" alt="" class="ptc-horse" />
                <b>{{ leader.game_id }}</b>
              </div>
              <div class="ptc-desc mono">{{ leader.desc }}</div>
            </button>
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
              全部 {{ honorBoard.total_ranked }}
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
            <button
              type="button"
              class="p-tier-btn"
              :class="{ active: honorTier === 'unranked' }"
              @click="selectHonorTier('unranked')"
            >
              定级中 {{ honorBoard.tier_counts.unranked || 0 }}
            </button>
          </div>

          <div v-loading="honorLoading" class="p-honor-content">
            <!-- #1 前三名领奖台（默认积分排序无筛选时展示） -->
            <div v-if="showPodium" class="p-podium">
              <div
                v-for="item in podiumItems"
                :key="item.game_id"
                class="p-pod-card"
                :class="[`rank-${item.rank}`, { 'is-me': item.game_id === profile?.game_id }]"
              >
                <span class="p-pod-rank mono">
                  {{ item.rank === 1 ? '👑 #1' : item.rank === 2 ? '🥈 #2' : '🥉 #3' }}
                </span>
                <button
                  type="button"
                  class="p-pod-click"
                  @click="item.player_id && openHonorProfile(item.player_id)"
                >
                  <img :src="item.tier_icon" :alt="item.tier_label" class="p-pod-horse" />
                  <div class="p-pod-name">
                    <b>{{ item.game_id }}</b>
                    <span v-if="item.game_id === profile?.game_id" class="me-tag">我</span>
                  </div>
                  <div v-if="item.titles && item.titles.length" class="p-badge-row center">
                    <span
                      v-for="tb in item.titles.slice(0, 2)"
                      :key="tb.key"
                      class="p-mini-title"
                      :style="{ color: tb.color, borderColor: `${tb.color}44`, background: `${tb.color}12` }"
                    >
                      {{ tb.icon }} {{ tb.label }}
                    </span>
                  </div>
                  <div v-if="item.honor_motto" class="p-pod-motto">“{{ item.honor_motto }}”</div>
                  <div class="p-pod-score mono">{{ item.score }}</div>
                  <div class="p-pod-meta mono">
                    {{ item.wins }}胜{{ item.losses }}负 · {{ item.win_rate.toFixed(1) }}%
                    <span v-if="item.max_win_streak >= 3"> · 最高{{ item.max_win_streak }}连</span>
                  </div>
                </button>

                <!-- #6 领奖台热评外露 -->
                <button
                  v-if="item.top_comment && item.player_id"
                  type="button"
                  class="p-pod-comment"
                  @click="openHonorWall(item)"
                >
                  <span class="ppc-quote">“{{ item.top_comment.content }}”</span>
                  <span class="ppc-meta">
                    — {{ item.top_comment.author_name }}
                    <template v-if="item.top_comment.like_count > 0">
                      · 👍 {{ item.top_comment.like_count }}
                    </template>
                  </span>
                </button>

                <!-- #7 表态 + #6 评论直达 -->
                <div class="p-pod-actions">
                  <button
                    v-for="rt in reactionDefs"
                    :key="rt.type"
                    type="button"
                    class="p-react-btn"
                    :class="[rt.type, { active: (item.my_reactions || []).includes(rt.type) }]"
                    :title="rt.title"
                    @click="onReactHonor(item, rt.type)"
                  >
                    <span>{{ rt.icon }}</span>
                    <span v-if="reactionCount(item, rt.type) > 0" class="mono">
                      {{ reactionCount(item, rt.type) }}
                    </span>
                  </button>
                  <button
                    type="button"
                    class="p-react-btn comment"
                    title="打开玩家墙评论区"
                    @click="openHonorWall(item)"
                  >
                    <span>💬</span>
                    <span v-if="(item.comment_count || 0) > 0" class="mono">
                      {{ item.comment_count }}
                    </span>
                  </button>
                </div>
              </div>
            </div>

            <!-- 正式榜单列表 -->
            <div v-if="honorTier !== 'unranked'" class="p-honor-list">
              <div
                v-for="item in listHonorItems"
                :key="item.game_id"
                class="p-honor-row"
                :class="{ 'is-me': item.game_id === profile?.game_id }"
              >
                <span class="p-rank mono" :class="item.rank && item.rank <= 3 ? `top-${item.rank}` : ''">
                  {{ item.rank }}
                </span>
                <img
                  :src="item.tier_icon"
                  :alt="item.tier_label"
                  class="p-row-horse"
                  @click="item.player_id && openHonorProfile(item.player_id)"
                />
                <div class="p-row-mid">
                  <div class="p-row-name">
                    <button
                      type="button"
                      class="p-name-btn"
                      @click="item.player_id && openHonorProfile(item.player_id)"
                    >
                      <b>{{ item.game_id }}</b>
                    </button>
                    <span v-if="item.game_id === profile?.game_id" class="me-tag">我</span>
                    <span
                      v-for="tb in (item.titles || []).slice(0, 2)"
                      :key="tb.key"
                      class="p-mini-title"
                      :style="{ color: tb.color, borderColor: `${tb.color}44`, background: `${tb.color}12` }"
                    >
                      {{ tb.icon }} {{ tb.label }}
                    </span>
                  </div>
                  <div v-if="item.honor_motto" class="p-row-motto">“{{ item.honor_motto }}”</div>
                  <div class="p-row-meta mono">
                    <span :style="{ color: item.tier_color }">{{ item.tier_label }}</span>
                    · {{ item.wins }}胜{{ item.losses }}负（{{ item.win_rate.toFixed(1) }}%）
                    <span v-if="item.current_streak >= 2" class="streak-win">· {{ item.current_streak }}连胜</span>
                    <span v-else-if="item.current_streak <= -2" class="streak-loss">· {{ Math.abs(item.current_streak) }}连败</span>
                    <span v-if="item.max_win_streak >= 3" class="muted">· 最高{{ item.max_win_streak }}连胜</span>
                    <span v-if="item.last_played_at" class="muted">
                      · {{ formatRelativeActive(item.last_played_at) }}
                    </span>
                  </div>

                  <!-- #6 行内热评外露（前 10 或有热评者） -->
                  <button
                    v-if="item.top_comment && item.player_id && ((item.rank || 999) <= 10 || item.top_comment.like_count > 0)"
                    type="button"
                    class="p-row-top-comment"
                    @click="openHonorWall(item)"
                  >
                    热评：“{{ item.top_comment.content }}” — {{ item.top_comment.author_name }}
                  </button>

                  <!-- #7 行内表态 + #6 评论直达 -->
                  <div class="p-row-actions">
                    <button
                      v-for="rt in reactionDefs"
                      :key="rt.type"
                      type="button"
                      class="p-react-btn"
                      :class="[rt.type, { active: (item.my_reactions || []).includes(rt.type) }]"
                      :title="rt.title"
                      @click="onReactHonor(item, rt.type)"
                    >
                      <span>{{ rt.icon }}</span>
                      <span>{{ rt.short }}</span>
                      <span v-if="reactionCount(item, rt.type) > 0" class="mono">
                        {{ reactionCount(item, rt.type) }}
                      </span>
                    </button>
                    <button
                      type="button"
                      class="p-react-btn comment"
                      title="打开玩家墙评论区"
                      @click="openHonorWall(item)"
                    >
                      <span>💬</span>
                      <span>{{ (item.comment_count || 0) > 0 ? item.comment_count : '评论' }}</span>
                    </button>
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

            <!-- 定级中区块（在「全部」底部或单独选「定级中」时显示） -->
            <div v-if="honorBoard.unranked_items.length && (!honorTier || honorTier === 'unranked')" class="p-unranked-wrap">
              <div class="cr-title">定级中（{{ honorBoard.unranked_items.length }} 人 · 满 {{ honorBoard.config.min_games }} 局上榜）</div>
              <div class="p-unranked-list">
                <button
                  v-for="u in honorBoard.unranked_items"
                  :key="u.game_id"
                  type="button"
                  class="p-unranked-pill"
                  :class="{ 'is-me': u.game_id === profile?.game_id }"
                  @click="u.player_id && openHonorProfile(u.player_id)"
                >
                  <img :src="u.provisional_tier_icon" :alt="u.provisional_tier_label" class="p-tier-ico" />
                  <span>{{ u.game_id }}</span>
                  <span class="mono muted">{{ u.games }}/{{ u.min_games }}局 · {{ u.score }}分</span>
                  <span v-if="(u.comment_count || 0) > 0" class="mono muted">💬{{ u.comment_count }}</span>
                </button>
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

    <!-- #8 玩家荣誉档案弹窗（含搭档/宿敌、称号、宣言、实名表态名单、直达玩家墙） -->
    <el-dialog
      v-model="profileDialogOpen"
      :title="activeHonorProfile ? `${activeHonorProfile.game_id} 的荣誉档案` : '荣誉档案'"
      width="min(94vw, 520px)"
      destroy-on-close
    >
      <div v-loading="profileLoading" class="hp-wrap">
        <template v-if="activeHonorProfile">
          <div class="hp-hero">
            <img
              v-if="activeHonorProfile.entry"
              :src="activeHonorProfile.entry.is_ranked ? activeHonorProfile.entry.tier_icon : activeHonorProfile.entry.provisional_tier_icon"
              :alt="activeHonorProfile.entry.tier_label"
              class="hp-horse"
            />
            <img v-else src="/horse-icons/middle-horse.png" alt="荣誉档案" class="hp-horse muted" />
            <div class="hp-hero-body">
              <div class="hp-name-line">
                <b>{{ activeHonorProfile.game_id }}</b>
                <span v-if="activeHonorProfile.entry?.is_ranked && activeHonorProfile.entry.rank" class="hp-rank mono">
                  #{{ activeHonorProfile.entry.rank }}
                </span>
                <span v-if="activeHonorProfile.entry" class="hp-tier" :style="{ color: activeHonorProfile.entry.tier_color }">
                  {{ activeHonorProfile.entry.tier_label }}
                </span>
              </div>
              <div v-if="activeHonorProfile.entry?.titles?.length" class="p-badge-row">
                <span
                  v-for="tb in activeHonorProfile.entry.titles"
                  :key="tb.key"
                  class="p-mini-title"
                  :style="{ color: tb.color, borderColor: `${tb.color}44`, background: `${tb.color}12` }"
                >
                  {{ tb.icon }} {{ tb.label }}
                </span>
              </div>
              <div class="hp-motto-line">
                <span v-if="activeHonorProfile.honor_motto" class="hp-motto">
                  “{{ activeHonorProfile.honor_motto }}”
                </span>
                <span v-else class="muted small">暂未设置荣誉宣言</span>
                <button
                  v-if="activeHonorProfile.player_id === profile?.id"
                  type="button"
                  class="hp-edit-link"
                  @click="openMottoDialog"
                >
                  编辑宣言
                </button>
              </div>
            </div>
            <div v-if="activeHonorProfile.entry" class="hp-score-box mono">
              <b>{{ activeHonorProfile.entry.score }}</b>
              <span>{{ activeHonorProfile.score_name }}</span>
            </div>
          </div>

          <div v-if="activeHonorProfile.entry" class="hp-stats-grid mono">
            <div class="hp-stat-cell">
              <span>战绩</span>
              <b>{{ activeHonorProfile.entry.wins }}胜{{ activeHonorProfile.entry.losses }}负</b>
            </div>
            <div class="hp-stat-cell">
              <span>胜率</span>
              <b>{{ activeHonorProfile.entry.win_rate.toFixed(1) }}%</b>
            </div>
            <div class="hp-stat-cell">
              <span>最高连胜</span>
              <b>{{ activeHonorProfile.entry.max_win_streak }} 连</b>
            </div>
            <div class="hp-stat-cell">
              <span>最近活跃</span>
              <b>{{ formatRelativeActive(activeHonorProfile.entry.last_played_at) || '-' }}</b>
            </div>
          </div>

          <!-- 黄金搭档 / 卧龙凤雏 / 一生宿敌 / 提款机 -->
          <div class="hp-section-title">
            搭档与宿敌（{{ activeHonorProfile.period_label }} · 优先 ≥3 局）
          </div>
          <div class="hp-rel-grid">
            <div class="hp-rel-card good">
              <div class="hpr-label">🤝 黄金搭档</div>
              <template v-if="activeHonorProfile.relations.best_partner">
                <button
                  type="button"
                  class="hpr-name"
                  @click="openHonorProfile(activeHonorProfile.relations.best_partner.player_id)"
                >
                  {{ activeHonorProfile.relations.best_partner.game_id }}
                </button>
                <div class="hpr-meta mono">
                  同队 {{ activeHonorProfile.relations.best_partner.wins }}胜{{ activeHonorProfile.relations.best_partner.losses }}负
                  （{{ activeHonorProfile.relations.best_partner.win_rate.toFixed(1) }}%）
                </div>
              </template>
              <span v-else class="muted small">共局样本不足</span>
            </div>

            <div class="hp-rel-card warn">
              <div class="hpr-label">🤡 卧龙凤雏</div>
              <template v-if="activeHonorProfile.relations.worst_partner">
                <button
                  type="button"
                  class="hpr-name"
                  @click="openHonorProfile(activeHonorProfile.relations.worst_partner.player_id)"
                >
                  {{ activeHonorProfile.relations.worst_partner.game_id }}
                </button>
                <div class="hpr-meta mono">
                  同队 {{ activeHonorProfile.relations.worst_partner.wins }}胜{{ activeHonorProfile.relations.worst_partner.losses }}负
                  （{{ activeHonorProfile.relations.worst_partner.win_rate.toFixed(1) }}%）
                </div>
              </template>
              <span v-else class="muted small">共局样本不足</span>
            </div>

            <div class="hp-rel-card bad">
              <div class="hpr-label">⚔️ 一生宿敌</div>
              <template v-if="activeHonorProfile.relations.nemesis">
                <button
                  type="button"
                  class="hpr-name"
                  @click="openHonorProfile(activeHonorProfile.relations.nemesis.player_id)"
                >
                  {{ activeHonorProfile.relations.nemesis.game_id }}
                </button>
                <div class="hpr-meta mono">
                  交手 {{ activeHonorProfile.relations.nemesis.wins }}胜{{ activeHonorProfile.relations.nemesis.losses }}负
                  （{{ activeHonorProfile.relations.nemesis.win_rate.toFixed(1) }}%）
                </div>
              </template>
              <span v-else class="muted small">交手样本不足</span>
            </div>

            <div class="hp-rel-card win">
              <div class="hpr-label">💰 提款机</div>
              <template v-if="activeHonorProfile.relations.prey">
                <button
                  type="button"
                  class="hpr-name"
                  @click="openHonorProfile(activeHonorProfile.relations.prey.player_id)"
                >
                  {{ activeHonorProfile.relations.prey.game_id }}
                </button>
                <div class="hpr-meta mono">
                  交手 {{ activeHonorProfile.relations.prey.wins }}胜{{ activeHonorProfile.relations.prey.losses }}负
                  （{{ activeHonorProfile.relations.prey.win_rate.toFixed(1) }}%）
                </div>
              </template>
              <span v-else class="muted small">交手样本不足</span>
            </div>
          </div>

          <!-- 实名一键表态 -->
          <div class="hp-section-title">实名趣味表态（每人每日限一次，再点取消）</div>
          <div class="hp-react-bar">
            <button
              v-for="rt in reactionDefs"
              :key="rt.type"
              type="button"
              class="hp-react-btn"
              :class="[rt.type, { active: activeHonorProfile.my_reactions.includes(rt.type) }]"
              @click="onReactProfile(rt.type)"
            >
              <span>{{ rt.icon }} {{ rt.label }}</span>
              <b class="mono">{{ activeHonorProfile.reactions[rt.type] || 0 }}</b>
            </button>
          </div>
          <div class="hp-reactors">
            <template v-for="rt in reactionDefs" :key="rt.type">
              <div
                v-if="activeHonorProfile.recent_reactors[rt.type]?.length"
                class="hp-reactor-line"
              >
                <span class="hp-reactor-label">{{ rt.icon }} {{ rt.short }}过：</span>
                <span>{{ activeHonorProfile.recent_reactors[rt.type].join('、') }}</span>
              </div>
            </template>
          </div>

          <!-- 热评与玩家墙直达 -->
          <div class="hp-wall-box">
            <div v-if="activeHonorProfile.top_comment" class="hp-top-comment">
              “{{ activeHonorProfile.top_comment.content }}”
              <span class="muted small">
                — {{ activeHonorProfile.top_comment.author_name }}
                <template v-if="activeHonorProfile.top_comment.like_count > 0">
                  · 👍 {{ activeHonorProfile.top_comment.like_count }}
                </template>
              </span>
            </div>
            <el-button
              type="primary"
              plain
              size="small"
              style="width: 100%"
              @click="openWallFromProfile"
            >
              💬 去玩家墙评论 / 围观（共 {{ activeHonorProfile.comment_count }} 条）
            </el-button>
          </div>
        </template>
      </div>
    </el-dialog>

    <!-- #11 编辑荣誉宣言弹窗 -->
    <el-dialog
      v-model="mottoDialogOpen"
      title="我的荣誉宣言"
      width="min(92vw, 400px)"
    >
      <el-input
        v-model="mottoDraft"
        maxlength="20"
        show-word-limit
        clearable
        placeholder="写一句装X/整活短签名，比如：只玩亚索、求个辅助…"
        @keyup.enter="saveHonorMotto"
      />
      <div class="muted small" style="margin-top: 8px">
        实名展示在荣誉榜你的 ID 下方，最多 20 字；留空保存即可清除。
      </div>
      <template #footer>
        <el-button @click="mottoDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="mottoSaving" @click="saveHonorMotto">保存宣言</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import brandIcon from '@/assets/brand-icon.png'
import PlayerLotteryPanel from '@/components/player/PlayerLotteryPanel.vue'
import { playerErrorMessage, playerPortalApi } from '@/api/playerPortal'
import type {
  HonorBoardPayload,
  HonorHighlight,
  HonorPeriod,
  HonorProfilePayload,
  HonorReactionType,
  HonorRow,
  HonorSort,
  PlayerCheckinStatus,
  PlayerCommentItem,
  PlayerCommentsPayload,
  PlayerHonorStatus,
  PlayerLotteryDrawResult,
  PlayerLotteryStatus,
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
const activeTab = ref<'account' | 'honors' | 'lottery' | 'wall'>('account')

// 账单 & 流水 & 频道签到 & 荣誉榜
const accountLoading = ref(false)
const ledgerLoading = ref(false)
const ledgerItems = ref<PlayerPortalLedgerItem[]>([])
const ledgerTotal = ref(0)
const ledgerPage = ref(1)
const ledgerPageSize = 30
const checkin = ref<PlayerCheckinStatus | null>(null)
const myLottery = ref<PlayerLotteryStatus | null>(null)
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
  title_leaders: [],
  highlights: [],
  items: [],
  unranked_items: [],
})
const showHonorRule = ref(false)
const highlightIndex = ref(0)
let highlightTimer: number | null = null
const reactionDefs: {
  type: HonorReactionType
  icon: string
  short: string
  label: string
  title: string
}[] = [
  { type: 'worship', icon: '🙏', short: '膜拜', label: '膜拜大神', title: '实名膜拜（求带飞）' },
  { type: 'challenge', icon: '⚡', short: '约战', label: '约战一波', title: '实名约战（排对面必锤）' },
  { type: 'cheer', icon: '🌹', short: '加油', label: '加油致敬', title: '实名加油鼓励' },
]

// #8 玩家荣誉档案弹窗
const profileDialogOpen = ref(false)
const profileLoading = ref(false)
const activeHonorProfile = ref<HonorProfilePayload | null>(null)

// #11 荣誉宣言编辑
const mottoDialogOpen = ref(false)
const mottoDraft = ref('')
const mottoSaving = ref(false)

const myMotto = computed(() => {
  const fromProfile = (profile.value?.honor_motto || '').trim()
  if (fromProfile) return fromProfile
  const meRow = [...honorBoard.value.items, ...honorBoard.value.unranked_items].find(
    (i) => i.game_id === profile.value?.game_id,
  )
  return (meRow?.honor_motto || '').trim()
})

const currentHighlight = computed<HonorHighlight | null>(() => {
  const list = honorBoard.value.highlights || []
  if (!list.length) return null
  return list[highlightIndex.value % list.length] || list[0]
})

const showPodium = computed(
  () =>
    honorSort.value === 'score' &&
    !honorTier.value &&
    !honorQuery.value.trim() &&
    honorBoard.value.items.length > 0,
)

const podiumItems = computed<HonorRow[]>(() => {
  const top3 = honorBoard.value.items.slice(0, 3)
  if (top3.length === 3) return [top3[1], top3[0], top3[2]]
  return top3
})

const listHonorItems = computed<HonorRow[]>(() =>
  showPodium.value ? honorBoard.value.items.slice(3) : honorBoard.value.items,
)

function reactionCount(item: HonorRow, type: HonorReactionType): number {
  return item.reactions?.[type] ?? 0
}

function formatRelativeActive(iso?: string): string {
  if (!iso) return ''
  const normalized = iso.replace('T', ' ').slice(0, 19)
  const dt = new Date(normalized.replace(' ', 'T') + '+08:00')
  if (Number.isNaN(dt.getTime())) return iso.slice(5, 16).replace('T', ' ')
  const diffSec = Math.floor((Date.now() - dt.getTime()) / 1000)
  if (diffSec < 60) return '刚刚'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}分钟前`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}小时前`
  const days = Math.floor(diffSec / 86400)
  if (days === 1) return '昨天'
  if (days < 7) return `${days}天前`
  return iso.slice(5, 10)
}

function nextHighlight() {
  const len = (honorBoard.value.highlights || []).length
  if (len <= 1) return
  highlightIndex.value = (highlightIndex.value + 1) % len
}

function startHighlightTicker() {
  if (highlightTimer) window.clearInterval(highlightTimer)
  highlightTimer = window.setInterval(() => {
    if (activeTab.value === 'honors' && (honorBoard.value.highlights?.length || 0) > 1) {
      nextHighlight()
    }
  }, 4500)
}

function patchBoardRowReactions(
  targetPlayerId: number,
  reactions: HonorRow['reactions'],
  myReactions: HonorReactionType[],
) {
  for (const row of [...honorBoard.value.items, ...honorBoard.value.unranked_items]) {
    if (row.player_id === targetPlayerId) {
      row.reactions = { ...(reactions || { worship: 0, challenge: 0, cheer: 0 }) }
      row.my_reactions = [...myReactions]
    }
  }
}

async function onReactHonor(item: HonorRow, type: HonorReactionType) {
  if (!item.player_id) return
  if (item.player_id === profile.value?.id) {
    ElMessage.info('不能给自己表态哦，去给其他玩家点一个吧')
    return
  }
  try {
    const res = await playerPortalApi.reactHonor(item.player_id, type)
    patchBoardRowReactions(item.player_id, res.reactions, res.my_reactions)
    if (activeHonorProfile.value?.player_id === item.player_id) {
      activeHonorProfile.value.reactions = res.reactions
      activeHonorProfile.value.my_reactions = res.my_reactions
    }
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  }
}

async function onReactProfile(type: HonorReactionType) {
  const target = activeHonorProfile.value
  if (!target) return
  if (target.player_id === profile.value?.id) {
    ElMessage.info('不能给自己表态哦，去给其他玩家点一个吧')
    return
  }
  try {
    const res = await playerPortalApi.reactHonor(target.player_id, type)
    target.reactions = res.reactions
    target.my_reactions = res.my_reactions
    patchBoardRowReactions(target.player_id, res.reactions, res.my_reactions)
    // 同步最新实名名单
    const refreshed = await playerPortalApi.honorProfile(target.player_id, honorPeriod.value)
    if (activeHonorProfile.value?.player_id === target.player_id) {
      activeHonorProfile.value = refreshed
    }
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  }
}

async function openHonorProfile(targetPlayerId: number) {
  profileDialogOpen.value = true
  profileLoading.value = true
  try {
    activeHonorProfile.value = await playerPortalApi.honorProfile(
      targetPlayerId,
      honorPeriod.value,
    )
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
    profileDialogOpen.value = false
  } finally {
    profileLoading.value = false
  }
}

function openHonorWall(item: HonorRow) {
  if (!item.player_id) return
  void openComments({
    id: item.player_id,
    game_id: item.game_id,
    comment_count: item.comment_count || 0,
  })
}

function openWallFromProfile() {
  const target = activeHonorProfile.value
  if (!target) return
  profileDialogOpen.value = false
  void openComments({
    id: target.player_id,
    game_id: target.game_id,
    comment_count: target.comment_count || 0,
  })
}

function openMottoDialog() {
  mottoDraft.value = myMotto.value
  mottoDialogOpen.value = true
}

async function saveHonorMotto() {
  mottoSaving.value = true
  try {
    const res = await playerPortalApi.updateHonorMotto(mottoDraft.value)
    if (playerAuth.profile) {
      playerAuth.profile.honor_motto = res.honor_motto
    }
    for (const row of [...honorBoard.value.items, ...honorBoard.value.unranked_items]) {
      if (row.player_id === res.player_id) {
        row.honor_motto = res.honor_motto
      }
    }
    if (activeHonorProfile.value?.player_id === res.player_id) {
      activeHonorProfile.value.honor_motto = res.honor_motto
    }
    mottoDialogOpen.value = false
    ElMessage.success(res.honor_motto ? '荣誉宣言已更新' : '荣誉宣言已清空')
  } catch (err) {
    ElMessage.error(playerErrorMessage(err))
  } finally {
    mottoSaving.value = false
  }
}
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

async function loadMyLottery() {
  try {
    myLottery.value = await playerPortalApi.myLottery()
  } catch {
    myLottery.value = null
  }
}

function onLotteryDrawn(res: PlayerLotteryDrawResult) {
  myLottery.value = res.status
  if (res.draw.prize_type === 'deposit') {
    void Promise.all([loadAccount(), loadLedger()])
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
  await Promise.all([loadAccount(), loadLedger(), loadCheckin(), loadMyHonor(), loadMyLottery()])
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

function switchTab(next: 'account' | 'honors' | 'lottery' | 'wall') {
  activeTab.value = next
  if (next === 'wall' && !wallData.value.items.length) {
    void loadWall()
  }
  if (next === 'honors' && !honorBoard.value.items.length && !honorBoard.value.unranked_items.length) {
    void loadHonors()
  }
  if (next === 'lottery') {
    void loadMyLottery()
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
    await Promise.all([
      loadComments(activeTarget.value.id),
      loadWall(),
      ...(activeTab.value === 'honors' ? [loadHonors()] : []),
    ])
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
    await Promise.all([
      loadComments(activeTarget.value.id),
      loadWall(),
      ...(activeTab.value === 'honors' ? [loadHonors()] : []),
    ])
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
    await Promise.all([
      loadComments(activeTarget.value.id),
      loadWall(),
      ...(activeTab.value === 'honors' ? [loadHonors()] : []),
    ])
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
  startHighlightTicker()
})

onUnmounted(() => {
  releaseImagePreview()
  if (highlightTimer) window.clearInterval(highlightTimer)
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

.lottery-hero-card {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  background: linear-gradient(125deg, #ffffff 0%, #fff7ed 100%);
  border-color: #fed7aa;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.lottery-hero-card.ready {
  background: linear-gradient(125deg, #fffbeb 0%, #ffedd5 100%);
  border-color: #fb923c;
}

.lottery-hero-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 18px rgba(234, 88, 12, 0.14);
}

.lh-card-icon {
  flex: none;
  width: 48px;
  height: 48px;
  border-radius: 14px;
  background: rgba(249, 115, 22, 0.12);
  display: grid;
  place-items: center;
  font-size: 26px;
}

.lottery-go {
  color: #c2410c;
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
  border: 1px solid #e1ece9;
  background: #f4f7f6;
  font: inherit;
  font-size: 12px;
  color: #2d4c47;
  cursor: pointer;
}

.p-unranked-pill.is-me {
  background: #f3efff;
  border-color: #c4b5fd;
}

.p-honor-title-wrap {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}

.p-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.p-rule-toggle {
  border: 1px solid #d5e6e2;
  background: #f4f9f8;
  color: #0f766e;
  border-radius: 999px;
  padding: 2px 10px;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.p-score-rule-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 10px;
  background: #f5f8f7;
  border: 1px solid #e2ece9;
  font-size: 12px;
  color: #486460;
}

.p-motto-trigger {
  border: 1px dashed #c4b5fd;
  background: #faf8ff;
  color: #6d28d9;
  border-radius: 999px;
  padding: 2px 10px;
  font: inherit;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-motto-trigger span {
  margin-left: 4px;
  text-decoration: underline;
}

.p-rule-detail {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f9fbfe;
  border: 1px solid #e4e9f5;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.p-rule-tiers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.p-rule-tier-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid #e6ebf2;
  font-size: 11.5px;
}

.p-rule-note {
  font-size: 11.5px;
  line-height: 1.5;
  color: #5b7570;
}

/* #9 频道荣誉快讯小喇叭 */
.p-ticker {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  background: linear-gradient(90deg, #faf5ff 0%, #fffbeb 100%);
  border: 1px solid #e9d5ff;
  font-size: 12.5px;
  color: #3b0764;
  cursor: pointer;
}

.p-ticker.kind-loss_streak {
  background: linear-gradient(90deg, #f1f5f9 0%, #eff6ff 100%);
  border-color: #cbd5e1;
  color: #334155;
}

.p-ticker-badge {
  flex: none;
  font-size: 10.5px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  background: #7c3aed;
  color: #ffffff;
}

.p-ticker-icon {
  flex: none;
}

.p-ticker-text {
  flex: 1;
  min-width: 0;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-ticker-time {
  flex: none;
  font-size: 11px;
  color: #6b7f7b;
}

.p-ticker-go {
  flex: none;
  border: none;
  background: transparent;
  color: #6d28d9;
  font: inherit;
  font-size: 11.5px;
  font-weight: 700;
  cursor: pointer;
}

/* #2 频道趣味称号墙 */
.p-titles-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px;
}

.p-title-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid #e5ecea;
  background: linear-gradient(155deg, #ffffff 0%, #f8fafc 100%);
  text-align: left;
  font: inherit;
  cursor: pointer;
  transition: transform 0.12s ease, box-shadow 0.12s ease;
}

.p-title-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08);
}

.ptc-head {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  font-weight: 700;
}

.ptc-player {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  color: #16302d;
  min-width: 0;
}

.ptc-player b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ptc-horse {
  width: 20px;
  height: 20px;
  object-fit: contain;
  flex: none;
}

.ptc-desc {
  font-size: 11px;
  color: #64748b;
}

/* #1 前三名领奖台 */
.p-podium {
  display: grid;
  grid-template-columns: 1fr 1.15fr 1fr;
  gap: 10px;
  align-items: end;
  margin-bottom: 12px;
}

.p-pod-card {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
  padding: 12px 10px 10px;
  border-radius: 14px;
  border: 1px solid #e2e8f0;
  background: linear-gradient(175deg, #ffffff 0%, #f8fafc 100%);
  text-align: center;
}

.p-pod-card.rank-1 {
  padding-top: 18px;
  border-color: #c084fc;
  background: linear-gradient(170deg, #faf5ff 0%, #fffbeb 100%);
  box-shadow: 0 8px 22px -12px rgba(147, 51, 234, 0.45);
}

.p-pod-card.rank-2 {
  border-color: #cbd5e1;
  background: linear-gradient(175deg, #ffffff 0%, #f1f5f9 100%);
}

.p-pod-card.rank-3 {
  border-color: #fed7aa;
  background: linear-gradient(175deg, #ffffff 0%, #fff7ed 100%);
}

.p-pod-card.is-me {
  box-shadow: 0 0 0 2px #7c3aed44;
}

.p-pod-rank {
  position: absolute;
  top: 7px;
  left: 8px;
  font-size: 11px;
  font-weight: 800;
  color: #475569;
}

.p-pod-card.rank-1 .p-pod-rank {
  color: #7e22ce;
}

.p-pod-click {
  border: none;
  background: transparent;
  padding: 4px 2px 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  font: inherit;
  cursor: pointer;
}

.p-pod-horse {
  width: 60px;
  height: 60px;
  object-fit: contain;
}

.p-pod-card.rank-1 .p-pod-horse {
  width: 76px;
  height: 76px;
}

.p-pod-name {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: 13.5px;
  color: #16302d;
  max-width: 100%;
}

.p-pod-name b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-pod-motto {
  font-size: 11px;
  color: #6d28d9;
  font-style: italic;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-pod-score {
  font-size: 20px;
  font-weight: 800;
  color: #1e293b;
  margin-top: 2px;
}

.p-pod-card.rank-1 .p-pod-score {
  font-size: 24px;
  color: #6b21a8;
}

.p-pod-meta {
  font-size: 11px;
  color: #64748b;
}

.p-pod-comment {
  border: 1px dashed #d8b4fe;
  background: rgba(255, 255, 255, 0.8);
  border-radius: 8px;
  padding: 5px 8px;
  text-align: left;
  font: inherit;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ppc-quote {
  font-size: 11.5px;
  color: #334155;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ppc-meta {
  font-size: 10.5px;
  color: #64748b;
}

.p-pod-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 4px;
}

.p-badge-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
}

.p-badge-row.center {
  justify-content: center;
}

.p-mini-title {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 10.5px;
  font-weight: 700;
  padding: 0 6px;
  border-radius: 999px;
  border: 1px solid transparent;
  white-space: nowrap;
}

.p-name-btn {
  border: none;
  background: transparent;
  padding: 0;
  font: inherit;
  color: inherit;
  cursor: pointer;
  text-align: left;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-name-btn:hover b {
  color: #6d28d9;
  text-decoration: underline;
}

.p-row-horse {
  cursor: pointer;
}

.p-row-motto {
  font-size: 11.5px;
  color: #6d28d9;
  font-style: italic;
  margin-top: 1px;
}

.p-row-top-comment {
  display: inline-block;
  margin-top: 3px;
  padding: 2px 7px;
  border-radius: 6px;
  border: none;
  background: #f5f3ff;
  color: #5b21b6;
  font: inherit;
  font-size: 11px;
  text-align: left;
  cursor: pointer;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.p-row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 5px;
}

.p-react-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 999px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #475569;
  font: inherit;
  font-size: 11px;
  cursor: pointer;
  transition: all 0.12s ease;
}

.p-react-btn:hover {
  border-color: #cbd5e1;
  background: #f8fafc;
}

.p-react-btn.worship.active {
  border-color: #c084fc;
  background: #faf5ff;
  color: #7e22ce;
  font-weight: 700;
}

.p-react-btn.challenge.active {
  border-color: #fbbf24;
  background: #fffbeb;
  color: #b45309;
  font-weight: 700;
}

.p-react-btn.cheer.active {
  border-color: #fda4af;
  background: #fff1f2;
  color: #be123c;
  font-weight: 700;
}

.p-react-btn.comment:hover {
  border-color: #99f6e4;
  color: #0f766e;
}

/* #8 荣誉档案弹窗 */
.hp-wrap {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 160px;
}

.hp-hero {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border-radius: 12px;
  background: linear-gradient(135deg, #faf5ff 0%, #f0fdfa 100%);
  border: 1px solid #e9d5ff;
}

.hp-horse {
  width: 62px;
  height: 62px;
  object-fit: contain;
  flex: none;
}

.hp-horse.muted {
  opacity: 0.65;
}

.hp-hero-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.hp-name-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 16px;
}

.hp-rank {
  font-size: 12px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  background: #ede9fe;
  color: #6d28d9;
}

.hp-tier {
  font-size: 12.5px;
  font-weight: 700;
}

.hp-motto-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
}

.hp-motto {
  color: #6d28d9;
  font-style: italic;
}

.hp-edit-link {
  border: none;
  background: transparent;
  padding: 0;
  color: #0f766e;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
}

.hp-score-box {
  text-align: right;
  flex: none;
  display: flex;
  flex-direction: column;
}

.hp-score-box b {
  font-size: 24px;
  color: #6b21a8;
  line-height: 1.1;
}

.hp-score-box span {
  font-size: 11px;
  color: #6b7f7b;
}

.hp-stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.hp-stat-cell {
  padding: 8px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  font-size: 12px;
}

.hp-stat-cell span {
  font-size: 11px;
  color: #64748b;
}

.hp-section-title {
  font-size: 12px;
  font-weight: 700;
  color: #475569;
}

.hp-rel-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.hp-rel-card {
  padding: 9px 10px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.hp-rel-card.good {
  background: #f0fdf4;
  border-color: #bbf7d0;
}

.hp-rel-card.warn {
  background: #fffbeb;
  border-color: #fde68a;
}

.hp-rel-card.bad {
  background: #fef2f2;
  border-color: #fecaca;
}

.hp-rel-card.win {
  background: #eff6ff;
  border-color: #bfdbfe;
}

.hpr-label {
  font-size: 11.5px;
  font-weight: 700;
  color: #334155;
}

.hpr-name {
  border: none;
  background: transparent;
  padding: 0;
  text-align: left;
  font: inherit;
  font-size: 13.5px;
  font-weight: 700;
  color: #0f172a;
  cursor: pointer;
}

.hpr-name:hover {
  color: #6d28d9;
  text-decoration: underline;
}

.hpr-meta {
  font-size: 11px;
  color: #475569;
}

.hp-react-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.hp-react-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 6px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #334155;
  font: inherit;
  font-size: 12.5px;
  cursor: pointer;
}

.hp-react-btn.worship.active {
  border-color: #c084fc;
  background: #faf5ff;
  color: #7e22ce;
  font-weight: 700;
}

.hp-react-btn.challenge.active {
  border-color: #fbbf24;
  background: #fffbeb;
  color: #b45309;
  font-weight: 700;
}

.hp-react-btn.cheer.active {
  border-color: #fda4af;
  background: #fff1f2;
  color: #be123c;
  font-weight: 700;
}

.hp-reactors {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 11.5px;
  color: #475569;
}

.hp-reactor-label {
  font-weight: 700;
  color: #334155;
}

.hp-wall-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px dashed #e2e8f0;
}

.hp-top-comment {
  font-size: 12.5px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f5f3ff;
  color: #4c1d95;
  line-height: 1.5;
}

@media (max-width: 600px) {
  .p-podium {
    grid-template-columns: 1fr;
  }
  .p-pod-card.rank-1 {
    order: -1;
  }
  .hp-stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .hp-rel-grid {
    grid-template-columns: 1fr;
  }
  .hp-react-bar {
    grid-template-columns: 1fr;
  }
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
