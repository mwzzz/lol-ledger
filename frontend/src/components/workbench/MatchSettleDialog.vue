<template>
  <el-dialog
    :model-value="modelValue"
    :title="dialogTitle"
    width="940px"
    :close-on-click-modal="false"
    class="match-settle-dialog"
    @update:model-value="(val: boolean) => emit('update:modelValue', val)"
  >
    <div class="msd-body">
      <div class="msd-mode-tabs">
        <el-radio-group v-model="activeTab" size="small">
          <el-radio-button value="upload">上传战绩图</el-radio-button>
          <el-radio-button value="lookup">查战绩拉对局</el-radio-button>
        </el-radio-group>
        <span v-if="activeTab === 'lookup'" class="muted small">
          无需玩家截图，输入 ID 拉取对局后自动填入 10 人胜负核对
        </span>
      </div>

      <div class="msd-rate-bar">
        <span class="msd-rate-label">本局档位</span>
        <div class="msd-rate-chips">
          <button
            v-for="preset in SETTLE_PRESETS"
            :key="`${preset.stake}-${preset.tea}`"
            type="button"
            class="msd-rate-chip"
            :class="{ 'is-active': isPresetActive(preset) }"
            @click="applySettlePreset(preset)"
          >
            {{
              skipTea
                ? `${formatYuanShort(preset.stake)}元`
                : `${formatYuanShort(preset.stake)}元/${formatYuanShort(preset.tea)}茶`
            }}
          </button>
        </div>
        <div class="msd-rate-field">
          <span class="muted small">本金</span>
          <el-input v-model="stakeInput" size="small" class="msd-rate-input" autocomplete="off">
            <template #prefix>¥</template>
          </el-input>
        </div>
        <div class="msd-rate-field">
          <span class="muted small">茶水</span>
          <el-input
            :model-value="skipTea ? '0' : teaInput"
            size="small"
            class="msd-rate-input"
            :disabled="skipTea"
            autocomplete="off"
            @update:model-value="(val: string) => (teaInput = val)"
          >
            <template #prefix>¥</template>
          </el-input>
        </div>
        <span v-if="!feeValid" class="danger small">
          {{ skipTea ? '本金须 > 0' : '本金须 > 0，茶水须 ≥ 0' }}
        </span>
        <span v-else class="muted small">仅本局生效</span>
      </div>

      <el-alert
        v-if="skipTea"
        title="当前为「仅清包（不扣茶水）」模式：全员不扣任何茶水、不增加局数，发包玩家可直接点 × 移出，剩余胜负人数相等（1V1 ~ 5V5）即可清包；请确认已通过【开一局】扣过茶水！"
        type="warning"
        show-icon
        :closable="false"
      />

      <!-- Tab 1：上传战绩图 -->
      <template v-if="activeTab === 'upload'">
        <input
          ref="fileInput"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif"
          hidden
          @change="onInput"
        />

        <div
          class="msd-dropzone"
          :class="{ 'is-dragging': dragging, 'has-result': !!result }"
          @click="pick"
          @dragover.prevent="dragging = true"
          @dragleave.prevent="dragging = false"
          @drop.prevent="onDrop"
        >
          <div v-if="recognizing" class="msd-drop-inner">
            <el-icon class="is-loading"><Loading /></el-icon>
            <span>正在识别战绩图（胜方 / 败方 10 人）...</span>
          </div>
          <div v-else-if="previewUrl" class="msd-preview-bar">
            <img :src="previewUrl" alt="战绩截图" class="msd-thumb" />
            <div class="msd-preview-meta">
              <div>
                <b>{{ fileName || '剪贴板截图' }}</b>
                <span v-if="result" class="muted"> · {{ result.elapsed_ms }}ms</span>
              </div>
              <div class="muted small">点击、拖拽新截图，或直接 Ctrl+V 粘贴即可重新识别</div>
            </div>
            <el-button size="small" @click.stop="pick">换图</el-button>
          </div>
          <div v-else class="msd-drop-inner">
            <el-icon><MagicStick /></el-icon>
            <div>
              <div><b>点击上传、拖拽或直接 Ctrl+V 粘贴</b> WeGame / 英雄联盟战绩结算截图</div>
              <div class="muted small">
                {{
                  skipTea
                    ? '自动区分「胜方」与「败方」；纯清包模式下可直接点 × 移出发包玩家，剩余胜负人数相等（1V1 ~ 5V5）即可'
                    : '自动区分「胜方」与「败方」；发包玩家点「发包」标为只扣茶水，本局需满 10 人且胜负人数相等'
                }}
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- Tab 2：查战绩拉对局 -->
      <template v-else>
        <div v-if="loadedLookupLabel" class="msd-loaded-bar">
          <div>
            <b>已拉取对局：</b>{{ loadedLookupLabel }}
            <span v-if="result" class="muted small"> · {{ result.elapsed_ms }}ms</span>
          </div>
          <el-button size="small" @click="clearLookupResult">换一场</el-button>
        </div>

        <div v-else class="msd-lookup-panel">
          <el-alert
            v-if="lookupStatus && !lookupStatus.enabled"
            title="战绩查询服务尚未配置（需要后端配置 LOL_HELPER_INTERNAL_URL 与 LOL_HELPER_INTERNAL_KEY）。暂时可切回「上传战绩图」使用。"
            type="info"
            show-icon
            :closable="false"
          />

          <div class="msd-lookup-bar">
            <el-input
              v-model="lookupNickname"
              placeholder="输入玩家游戏 ID（如 做我女友鸭#46403）"
              clearable
              style="flex: 1; min-width: 220px"
              @keyup.enter="() => runLookupMatches(false)"
            />
            <el-select v-model="lookupAreaId" style="width: 126px" placeholder="大区">
              <el-option
                v-for="area in lookupAreas"
                :key="area.id"
                :value="area.id"
                :label="area.name"
              />
            </el-select>
            <el-select v-model="lookupCount" style="width: 96px">
              <el-option :value="10" label="10 场" />
              <el-option :value="20" label="20 场" />
              <el-option :value="30" label="30 场" />
              <el-option :value="50" label="50 场" />
            </el-select>
            <el-button
              type="primary"
              :loading="lookupLoading"
              :disabled="!lookupNickname.trim() || (lookupStatus !== null && !lookupStatus.enabled)"
              @click="() => runLookupMatches(false)"
            >
              查询
            </el-button>
            <el-button
              v-if="lookupPayload"
              :disabled="lookupLoading"
              title="跳过缓存强制刷新"
              @click="() => runLookupMatches(true)"
            >
              刷新
            </el-button>
          </div>

          <div v-if="roomPlayers.length > 0" class="msd-room-chips">
            <span class="muted small">当前房间快选：</span>
            <button
              v-for="p in roomPlayers"
              :key="p.id"
              type="button"
              class="msd-room-chip"
              :class="{ 'is-active': lookupNickname.trim() === p.game_id }"
              @click="pickRoomPlayer(p.game_id)"
            >
              {{ p.game_id }}
            </button>
          </div>

          <div v-if="lookupPayload" class="msd-lookup-meta">
            <div class="msd-lookup-profile">
              <img
                v-if="lookupPayload.profile?.iconUrl"
                :src="lookupPayload.profile.iconUrl"
                class="msd-profile-icon"
                alt=""
              />
              <b>{{ lookupPayload.profile?.name || lookupPayload.nickname }}</b>
              <span v-if="lookupPayload.area_name" class="muted small">{{ lookupPayload.area_name }}</span>
              <span v-if="lookupPayload.cached" class="muted small">· 缓存</span>
            </div>
            <el-switch
              v-model="onlyCustomMode"
              size="small"
              active-text="仅新模式（排除重开）"
              inactive-text="全部模式"
            />
          </div>

          <el-alert
            v-if="lookupPayload && lookupPayload.status === 'not_found_or_private'"
            :title="lookupPayload.message || '未查到该玩家战绩或已隐藏战绩'"
            type="warning"
            show-icon
            :closable="false"
          />

          <div v-else-if="lookupPayload && filteredMatches.length === 0" class="msd-lookup-empty">
            <template v-if="onlyCustomMode && lookupPayload.matches.length > 0">
              最近 {{ lookupPayload.matches.length }} 场里没有符合「新模式（五子登科 / 满载SUV，非重开）」的对局，
              <el-button link type="primary" size="small" @click="onlyCustomMode = false">
                点击显示全部模式
              </el-button>
            </template>
            <template v-else>未查到对局记录</template>
          </div>

          <div v-else-if="filteredMatches.length > 0" v-loading="detailLoading" class="msd-match-list">
            <div
              v-for="m in filteredMatches"
              :key="m.game_id || `${m.time_text}-${m.champion_id}`"
              class="msd-match-row"
              :class="{
                'is-win': m.result === 'win' && !m.is_remake,
                'is-loss': m.result === 'loss' && !m.is_remake,
                'is-settled': m.settled,
              }"
            >
              <img
                v-if="m.champion_icon"
                :src="m.champion_icon"
                class="msd-champ-icon"
                alt=""
              />
              <div class="msd-match-main">
                <div class="msd-match-top">
                  <el-tag
                    v-if="m.is_remake"
                    type="info"
                    size="small"
                    effect="plain"
                  >
                    重开局
                  </el-tag>
                  <el-tag
                    v-else-if="m.result === 'win'"
                    type="success"
                    size="small"
                    effect="dark"
                  >
                    胜 · {{ m.mode_label || '胜利' }}
                  </el-tag>
                  <el-tag
                    v-else-if="m.result === 'loss'"
                    type="danger"
                    size="small"
                    effect="dark"
                  >
                    败 · {{ m.mode_label || '失败' }}
                  </el-tag>
                  <el-tag v-else type="info" size="small" effect="plain">
                    {{ m.mode_label || '未知' }}
                  </el-tag>
                  <span class="msd-match-time">{{ m.time_text }}</span>
                  <span v-if="m.role_label" class="muted small">【{{ m.role_label }}】</span>
                  <span v-if="m.duration_text" class="muted small">{{ m.duration_text }}</span>
                  <span v-if="m.end_type" class="muted small">{{ m.end_type }}</span>
                  <el-tag v-if="m.settled" type="warning" size="small" effect="dark">
                    已清包{{ m.settled_session_name ? `：${m.settled_session_name}` : '' }}
                  </el-tag>
                </div>
                <div class="msd-match-sub muted small">
                  <span v-if="m.score !== null">评分 {{ m.score }}</span>
                  <span v-if="m.kills !== null">{{ m.kills }}/{{ m.deaths }}/{{ m.assists }}</span>
                  <span v-else-if="m.raw_text">{{ m.raw_text }}</span>
                  <span v-if="!m.is_custom" class="msd-mode-hint">非新模式</span>
                </div>
              </div>
              <el-button
                size="small"
                :type="m.settled ? 'warning' : 'primary'"
                :plain="m.settled"
                :disabled="!m.supports_detail || detailLoading || !lookupPayload?.open_id"
                :loading="detailLoadingGameId === m.game_id"
                @click="pickMatch(m)"
              >
                {{ m.settled ? '再次核对' : '拉取并核对' }}
              </el-button>
            </div>
          </div>
        </div>
      </template>

      <el-alert v-if="errorText" :title="errorText" type="error" show-icon :closable="false" />

      <div v-if="warnings.length" class="msd-warnings">
        <el-alert
          v-for="(w, idx) in warnings"
          :key="idx"
          :title="w"
          type="warning"
          show-icon
          :closable="false"
        />
      </div>

      <template v-if="result">
        <div class="msd-toolbar">
          <div class="msd-counts">
            <span class="cnt win">胜方：{{ resolvedWinnerIds.length }}</span>
            <span class="cnt loss">败方：{{ resolvedLoserIds.length }}</span>
            <span v-if="!skipTea && teaOnly.length > 0" class="cnt tea">
              发包（只扣茶水）：{{ resolvedTeaOnlyIds.length }}
            </span>
            <span v-if="!skipTea && totalResolvedCount !== 10" class="cnt err">
              需满 10 人（当前 {{ totalResolvedCount }}/10）
            </span>
            <span
              v-else-if="resolvedWinnerIds.length !== resolvedLoserIds.length"
              class="cnt err"
            >
              胜负人数需相等（当前 {{ resolvedWinnerIds.length }} vs {{ resolvedLoserIds.length }}）
            </span>
            <span v-if="duplicateIds.size > 0" class="cnt err">存在 {{ duplicateIds.size }} 个重复玩家</span>
            <span v-if="blacklistedNames.length > 0" class="cnt err">
              含黑名单：{{ blacklistedNames.join('、') }}
            </span>
          </div>
          <el-button size="small" @click="swapSides">胜负互换</el-button>
        </div>

        <div class="msd-columns">
          <div class="msd-col msd-col-win">
            <div class="msd-col-head">
              <b>胜方（+本金）</b>
              <span class="muted small">{{ winners.length }} 项 / 已匹配 {{ resolvedWinnerIds.length }}</span>
            </div>
            <div class="msd-items">
              <div
                v-for="(slot, idx) in winners"
                :key="slot.key"
                class="msd-slot"
                :class="{
                  'is-unmatched': !slot.playerId,
                  'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                  'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
                }"
              >
                <div class="msd-slot-top">
                  <div class="msd-raw-wrap">
                    <span class="msd-raw" :title="slotTooltip(slot)">{{ slot.rawName || '手动添加' }}</span>
                    <span v-if="slot.isMvp" class="msd-badge is-mvp" :title="slotTooltip(slot)">MVP</span>
                    <span v-else-if="slot.isSvp" class="msd-badge is-svp" :title="slotTooltip(slot)">SVP</span>
                    <span v-if="slot.scoreNum !== null && slot.scoreNum !== undefined" class="msd-score">
                      {{ slot.scoreNum }}
                    </span>
                  </div>
                  <div class="msd-slot-ops">
                    <el-button
                      v-if="!slot.playerId && slot.rawName"
                      link
                      type="primary"
                      size="small"
                      :loading="creatingKey === slot.key"
                      @click="quickCreate(slot)"
                    >
                      一键建档
                    </el-button>
                    <el-button
                      v-if="!skipTea"
                      link
                      type="warning"
                      size="small"
                      title="标为发包：只扣本局茶水、加局数，不加减清包本金"
                      @click="moveToTeaOnly('win', idx)"
                    >
                      发包
                    </el-button>
                    <el-button link size="small" @click="moveSlot('win', 'loss', idx)">→ 败方</el-button>
                    <el-button
                      v-if="skipTea || totalSlotCount > 10"
                      link
                      type="danger"
                      size="small"
                      :title="skipTea ? '移出发包或不参与清包的玩家' : '删除 AI 多余误识别项'"
                      @click="removeSlot('win', idx)"
                    >
                      ×
                    </el-button>
                  </div>
                </div>
                <el-select
                  v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                  v-model="slot.playerId"
                  size="small"
                  clearable
                  placeholder="请选择匹配玩家"
                  style="width: 100%"
                  @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
                >
                  <el-option
                    v-for="c in slot.candidates"
                    :key="c.player.id"
                    :value="c.player.id"
                    :label="candidateLabel(c)"
                  />
                </el-select>
                <PlayerSelect
                  v-else
                  :model-value="slot.playerId"
                  :exclude-ids="allUsedIdsExcept(slot.playerId)"
                  placeholder="搜索并选择玩家"
                  @change="(opt) => onPickManual(slot, opt)"
                />
                <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                  <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                    {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                  </el-button>
                </div>
              </div>
              <div v-if="winners.length < 5 && totalSlotCount < 10" class="msd-add-row">
                <PlayerSelect
                  :model-value="null"
                  :exclude-ids="allUsedIdsExcept(null)"
                  placeholder="+ 补录胜方玩家"
                  @change="(opt) => appendManualSlot('win', opt)"
                />
              </div>
            </div>
          </div>

          <div class="msd-col msd-col-loss">
            <div class="msd-col-head">
              <b>败方（−本金）</b>
              <span class="muted small">{{ losers.length }} 项 / 已匹配 {{ resolvedLoserIds.length }}</span>
            </div>
            <div class="msd-items">
              <div
                v-for="(slot, idx) in losers"
                :key="slot.key"
                class="msd-slot"
                :class="{
                  'is-unmatched': !slot.playerId,
                  'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                  'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
                }"
              >
                <div class="msd-slot-top">
                  <div class="msd-raw-wrap">
                    <span class="msd-raw" :title="slotTooltip(slot)">{{ slot.rawName || '手动添加' }}</span>
                    <span v-if="slot.isMvp" class="msd-badge is-mvp" :title="slotTooltip(slot)">MVP</span>
                    <span v-else-if="slot.isSvp" class="msd-badge is-svp" :title="slotTooltip(slot)">SVP</span>
                    <span v-if="slot.scoreNum !== null && slot.scoreNum !== undefined" class="msd-score">
                      {{ slot.scoreNum }}
                    </span>
                  </div>
                  <div class="msd-slot-ops">
                    <el-button
                      v-if="!slot.playerId && slot.rawName"
                      link
                      type="primary"
                      size="small"
                      :loading="creatingKey === slot.key"
                      @click="quickCreate(slot)"
                    >
                      一键建档
                    </el-button>
                    <el-button
                      v-if="!skipTea"
                      link
                      type="warning"
                      size="small"
                      title="标为发包：只扣本局茶水、加局数，不加减清包本金"
                      @click="moveToTeaOnly('loss', idx)"
                    >
                      发包
                    </el-button>
                    <el-button link size="small" @click="moveSlot('loss', 'win', idx)">← 胜方</el-button>
                    <el-button
                      v-if="skipTea || totalSlotCount > 10"
                      link
                      type="danger"
                      size="small"
                      :title="skipTea ? '移出发包或不参与清包的玩家' : '删除 AI 多余误识别项'"
                      @click="removeSlot('loss', idx)"
                    >
                      ×
                    </el-button>
                  </div>
                </div>
                <el-select
                  v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                  v-model="slot.playerId"
                  size="small"
                  clearable
                  placeholder="请选择匹配玩家"
                  style="width: 100%"
                  @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
                >
                  <el-option
                    v-for="c in slot.candidates"
                    :key="c.player.id"
                    :value="c.player.id"
                    :label="candidateLabel(c)"
                  />
                </el-select>
                <PlayerSelect
                  v-else
                  :model-value="slot.playerId"
                  :exclude-ids="allUsedIdsExcept(slot.playerId)"
                  placeholder="搜索并选择玩家"
                  @change="(opt) => onPickManual(slot, opt)"
                />
                <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                  <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                    {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                  </el-button>
                </div>
              </div>
              <div v-if="losers.length < 5 && totalSlotCount < 10" class="msd-add-row">
                <PlayerSelect
                  :model-value="null"
                  :exclude-ids="allUsedIdsExcept(null)"
                  placeholder="+ 补录败方玩家"
                  @change="(opt) => appendManualSlot('loss', opt)"
                />
              </div>
            </div>
          </div>
        </div>

        <div v-if="!skipTea" class="msd-col msd-col-tea">
          <div class="msd-col-head">
            <div>
              <b>发包·只扣茶水（{{ resolvedTeaOnlyIds.length }} 人 · 可选）</b>
              <span class="muted small"> · 不加减清包本金，仅同步扣本局茶水并计入局数与签到</span>
            </div>
            <span class="muted small">{{ teaOnly.length }} 项</span>
          </div>
          <div v-if="teaOnly.length > 0" class="msd-tea-grid">
            <div
              v-for="(slot, idx) in teaOnly"
              :key="slot.key"
              class="msd-slot"
              :class="{
                'is-unmatched': !slot.playerId,
                'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
              }"
            >
              <div class="msd-slot-top">
                <div class="msd-raw-wrap">
                  <span class="msd-raw" :title="slotTooltip(slot)">{{ slot.rawName || '手动添加' }}</span>
                  <span v-if="slot.isMvp" class="msd-badge is-mvp" :title="slotTooltip(slot)">MVP</span>
                  <span v-else-if="slot.isSvp" class="msd-badge is-svp" :title="slotTooltip(slot)">SVP</span>
                  <span v-if="slot.scoreNum !== null && slot.scoreNum !== undefined" class="msd-score">
                    {{ slot.scoreNum }}
                  </span>
                </div>
                <div class="msd-slot-ops">
                  <el-button
                    v-if="!slot.playerId && slot.rawName"
                    link
                    type="primary"
                    size="small"
                    :loading="creatingKey === slot.key"
                    @click="quickCreate(slot)"
                  >
                    一键建档
                  </el-button>
                  <el-button
                    link
                    size="small"
                    :disabled="winners.length >= 5"
                    @click="moveSlot('tea', 'win', idx)"
                  >
                    → 胜方
                  </el-button>
                  <el-button
                    link
                    size="small"
                    :disabled="losers.length >= 5"
                    @click="moveSlot('tea', 'loss', idx)"
                  >
                    → 败方
                  </el-button>
                  <el-button
                    v-if="totalSlotCount > 10"
                    link
                    type="danger"
                    size="small"
                    title="删除 AI 多余误识别项"
                    @click="removeSlot('tea', idx)"
                  >
                    ×
                  </el-button>
                </div>
              </div>
              <el-select
                v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                v-model="slot.playerId"
                size="small"
                clearable
                placeholder="请选择匹配玩家"
                style="width: 100%"
                @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
              >
                <el-option
                  v-for="c in slot.candidates"
                  :key="c.player.id"
                  :value="c.player.id"
                  :label="candidateLabel(c)"
                />
              </el-select>
              <PlayerSelect
                v-else
                :model-value="slot.playerId"
                :exclude-ids="allUsedIdsExcept(slot.playerId)"
                placeholder="搜索并选择玩家"
                @change="(opt) => onPickManual(slot, opt)"
              />
              <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                  {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                </el-button>
              </div>
            </div>
          </div>
          <div v-if="totalSlotCount < 10" class="msd-add-row">
            <PlayerSelect
              :model-value="null"
              :exclude-ids="allUsedIdsExcept(null)"
              placeholder="+ 添加发包玩家（只扣茶水，不参与清包）"
              @change="(opt) => appendManualSlot('tea', opt)"
            />
          </div>
        </div>
      </template>
    </div>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
      <el-button
        :type="skipTea ? 'warning' : 'primary'"
        :disabled="!canProceedSettle"
        @click="settleConfirmOpen = true"
      >
        {{ settleButtonText }}
      </el-button>
    </template>

    <SettleDialog
      v-model="settleConfirmOpen"
      :winner-ids="resolvedWinnerIds"
      :loser-ids="resolvedLoserIds"
      :tea-only-ids="skipTea ? [] : resolvedTeaOnlyIds"
      :skip-tea="skipTea"
      :syncable-player-ids="allResolvedIds"
      :default-sync-to-table="Boolean(activeTableName)"
      :active-table-name="activeTableName"
      :match-image-file="sourceFile"
      :external-game-id="externalGameId"
      :default-note="defaultSettleNote"
      :stake-cents="parsedStakeCents ?? undefined"
      :tea-fee-cents="skipTea ? 0 : (parsedTeaCents ?? undefined)"
      @settled="onSettleDone"
    />
  </el-dialog>
</template>

<script setup lang="ts">
import { Loading, MagicStick } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onUnmounted, ref, watch } from 'vue'

import { aiApi, matchLookupApi, playerApi, settingsApi } from '@/api'
import type {
  AiCandidate,
  AiMatchRecognizePayload,
  AiPlayerItem,
  AiPlayerRef,
  MatchLookupItem,
  MatchLookupListPayload,
  MatchLookupStatus,
  PlayerOption,
  SessionRow,
  WorkbenchPlayer,
} from '@/api/types'
import PlayerSelect from '@/components/common/PlayerSelect.vue'
import SettleDialog from '@/components/workbench/SettleDialog.vue'
import { useAppStore } from '@/stores/app'
import { formatBalance, formatYuanShort, parseYuan } from '@/utils/money'

interface MatchSlot {
  key: string
  rawName: string
  playerId: number | null
  selectedPlayer: AiPlayerRef | PlayerOption | null
  candidates: AiCandidate[]
  useManualSearch: boolean
  isMvp?: boolean
  isSvp?: boolean
  scoreInfo?: string
  scoreNum?: number | null
}

const app = useAppStore()

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    activeTableName?: string
    skipTea?: boolean
    roomPlayers?: WorkbenchPlayer[]
  }>(),
  {
    activeTableName: '',
    skipTea: false,
    roomPlayers: () => [],
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'settled', session: SessionRow, syncPlayerIds?: number[]): void
}>()

const MAX_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']

const activeTab = ref<'upload' | 'lookup'>('upload')
const fileInput = ref<HTMLInputElement>()
const recognizing = ref(false)
const dragging = ref(false)
const previewUrl = ref('')
const fileName = ref('')
const sourceFile = ref<File | null>(null)
const errorText = ref('')
const result = ref<AiMatchRecognizePayload | null>(null)
const winners = ref<MatchSlot[]>([])
const losers = ref<MatchSlot[]>([])
const teaOnly = ref<MatchSlot[]>([])
const creatingKey = ref<string | null>(null)
const settleConfirmOpen = ref(false)
const externalGameId = ref<string | null>(null)
const defaultSettleNote = ref('')
const loadedLookupLabel = ref('')

// 查战绩拉对局状态
const lookupStatus = ref<MatchLookupStatus | null>(null)
const lookupNickname = ref('')
const lookupAreaId = ref(1)
const lookupCount = ref(10)
const onlyCustomMode = ref(true)
const lookupLoading = ref(false)
const lookupPayload = ref<MatchLookupListPayload | null>(null)
const detailLoading = ref(false)
const detailLoadingGameId = ref('')

const dialogTitle = computed(() => {
  const base = activeTab.value === 'lookup' ? '查战绩拉对局清包' : '战绩图一键清包'
  return props.skipTea ? `${base}（纯清包 · 不扣茶水）` : base
})

const lookupAreas = computed(() =>
  lookupStatus.value?.areas?.length
    ? lookupStatus.value.areas
    : [{ id: 1, name: '艾欧尼亚' }],
)

const filteredMatches = computed(() => {
  const rows = lookupPayload.value?.matches || []
  if (!onlyCustomMode.value) return rows
  return rows.filter((m) => m.is_custom && !m.is_remake)
})

let seq = 0
let controller: AbortController | null = null

const warnings = computed(() => result.value?.warnings || [])

const resolvedWinnerIds = computed(() =>
  winners.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const resolvedLoserIds = computed(() =>
  losers.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const resolvedTeaOnlyIds = computed(() =>
  props.skipTea
    ? []
    : teaOnly.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const allResolvedIds = computed(() => [
  ...resolvedWinnerIds.value,
  ...resolvedLoserIds.value,
  ...resolvedTeaOnlyIds.value,
])
const totalSlotCount = computed(
  () => winners.value.length + losers.value.length + (props.skipTea ? 0 : teaOnly.value.length),
)
const totalResolvedCount = computed(() => allResolvedIds.value.length)

const duplicateIds = computed(() => {
  const counts = new Map<number, number>()
  for (const id of allResolvedIds.value) {
    counts.set(id, (counts.get(id) || 0) + 1)
  }
  return new Set([...counts.entries()].filter(([, n]) => n > 1).map(([id]) => id))
})

const blacklistedNames = computed(() =>
  [...winners.value, ...losers.value, ...(props.skipTea ? [] : teaOnly.value)]
    .filter((s) => s.selectedPlayer?.is_blacklisted)
    .map((s) => s.selectedPlayer?.game_id || s.rawName),
)

const SETTLE_PRESETS = [
  { stake: 2000, tea: 200 },
  { stake: 3000, tea: 300 },
]
const stakeInput = ref('30')
const teaInput = ref('3')
const parsedStakeCents = computed(() => parseYuan(stakeInput.value))
const parsedTeaCents = computed(() => parseYuan(teaInput.value))
const feeValid = computed(() => {
  if (parsedStakeCents.value === null || parsedStakeCents.value <= 0) return false
  if (props.skipTea) return true
  return parsedTeaCents.value !== null && parsedTeaCents.value >= 0
})

function isPresetActive(preset: { stake: number; tea: number }) {
  if (parsedStakeCents.value !== preset.stake) return false
  return props.skipTea ? true : parsedTeaCents.value === preset.tea
}

function applySettlePreset(preset: { stake: number; tea: number }) {
  stakeInput.value = formatYuanShort(preset.stake)
  if (!props.skipTea) {
    teaInput.value = formatYuanShort(preset.tea)
  }
}

async function loadDefaultFees() {
  try {
    const s = await settingsApi.get()
    if (Number.isFinite(s.settle_stake_cents) && (s.settle_stake_cents || 0) > 0) {
      stakeInput.value = formatYuanShort(s.settle_stake_cents)
    }
    if (Number.isFinite(s.last_tea_cents) && s.last_tea_cents >= 0) {
      teaInput.value = formatYuanShort(s.last_tea_cents)
    }
  } catch {
    /* 读取失败保持默认值 */
  }
}

const canProceedSettle = computed(
  () =>
    feeValid.value &&
    (props.skipTea || totalResolvedCount.value === 10) &&
    resolvedWinnerIds.value.length >= 1 &&
    resolvedWinnerIds.value.length <= 5 &&
    resolvedWinnerIds.value.length === resolvedLoserIds.value.length &&
    duplicateIds.value.size === 0 &&
    blacklistedNames.value.length === 0,
)

const settleButtonText = computed(() => {
  if (!canProceedSettle.value) {
    return props.skipTea ? '预览并纯清包（不扣茶）' : '预览并清包'
  }
  const n = resolvedWinnerIds.value.length
  const t = resolvedTeaOnlyIds.value.length
  if (props.skipTea) {
    return `预览并纯清包·不扣茶（${n}V${n}）`
  }
  return t > 0 ? `预览并清包（${n}V${n} + ${t}发包）` : `预览并清包（${n}V${n}）`
})

function slotTooltip(slot: MatchSlot): string {
  const parts: string[] = [slot.rawName || '手动添加']
  if (slot.isMvp) parts.push('MVP')
  else if (slot.isSvp) parts.push('SVP')
  if (slot.scoreNum !== null && slot.scoreNum !== undefined) parts.push(`评分 ${slot.scoreNum}`)
  if (slot.scoreInfo) parts.push(`KDA ${slot.scoreInfo}`)
  return parts.join(' · ')
}

function buildSlot(item: AiPlayerItem): MatchSlot {
  const picked =
    item.status === 'matched' && item.matched_player ? item.matched_player : null
  const cands = [...item.candidates]
  if (picked && !cands.some((c) => c.player.id === picked.id)) {
    cands.unshift({ player: picked, score: item.confidence ?? 1 })
  }
  return {
    key: `slot-${++seq}`,
    rawName: item.raw_name,
    playerId: picked?.id ?? null,
    selectedPlayer: picked,
    candidates: cands,
    useManualSearch: cands.length === 0,
    isMvp: Boolean(item.is_mvp),
    isSvp: Boolean(item.is_svp),
    scoreInfo: item.score_info || '',
    scoreNum: item.score_num ?? null,
  }
}

function candidateLabel(c: AiCandidate): string {
  const p = c.player
  const tag = p.is_blacklisted ? ' · 黑名单' : ''
  return `${p.game_id}（${Math.round(c.score * 100)}%）· ¥${formatBalance(p.balance_cents, p.bonus_cents, p.deposit_cents)}${tag}`
}

function onPickCandidate(slot: MatchSlot, id: number | null) {
  if (!id) {
    slot.playerId = null
    slot.selectedPlayer = null
    return
  }
  const cand = slot.candidates.find((c) => c.player.id === id)
  slot.playerId = id
  slot.selectedPlayer = cand?.player ?? null
}

function onPickManual(slot: MatchSlot, opt: PlayerOption | null) {
  slot.playerId = opt?.id ?? null
  slot.selectedPlayer = opt
}

function appendManualSlot(side: 'win' | 'loss' | 'tea', opt: PlayerOption | null) {
  if (!opt) return
  if (totalSlotCount.value >= 10) {
    ElMessage.warning('单局参与总人数最多 10 人')
    return
  }
  const target = side === 'win' ? winners.value : side === 'loss' ? losers.value : teaOnly.value
  target.push({
    key: `slot-${++seq}`,
    rawName: opt.game_id,
    playerId: opt.id,
    selectedPlayer: opt,
    candidates: [],
    useManualSearch: true,
  })
}

function allUsedIdsExcept(currentId: number | null): number[] {
  return allResolvedIds.value.filter((id) => id !== currentId)
}

function slotGroup(side: 'win' | 'loss' | 'tea') {
  if (side === 'win') return winners.value
  if (side === 'loss') return losers.value
  return teaOnly.value
}

function moveSlot(from: 'win' | 'loss' | 'tea', to: 'win' | 'loss' | 'tea', index: number) {
  if (from === to) return
  const src = slotGroup(from)
  const dst = slotGroup(to)
  if ((to === 'win' || to === 'loss') && dst.length >= 5) {
    ElMessage.warning(`${to === 'win' ? '胜方' : '败方'}最多 5 人`)
    return
  }
  const [removed] = src.splice(index, 1)
  if (removed) dst.push(removed)
}

function moveToTeaOnly(from: 'win' | 'loss', index: number) {
  moveSlot(from, 'tea', index)
}

function removeSlot(side: 'win' | 'loss' | 'tea', index: number) {
  slotGroup(side).splice(index, 1)
}

function swapSides() {
  const prevWin = winners.value
  winners.value = losers.value
  losers.value = prevWin
}

async function quickCreate(slot: MatchSlot) {
  const name = slot.rawName.trim()
  if (!name || creatingKey.value) return
  creatingKey.value = slot.key
  try {
    const created = await playerApi.create({ game_id: name })
    const refPlayer: AiPlayerRef = {
      id: created.id,
      game_id: created.game_id,
      account: created.account,
      deposit_cents: created.deposit_cents,
      bonus_cents: created.bonus_cents,
      balance_cents: created.balance_cents,
      is_blacklisted: created.is_blacklisted,
    }
    slot.candidates.unshift({ player: refPlayer, score: 1 })
    slot.playerId = created.id
    slot.selectedPlayer = refPlayer
    slot.useManualSearch = false
    app.notifyPlayerCreated()
    ElMessage.success(`已建档玩家「${created.game_id}」`)
  } finally {
    creatingKey.value = null
  }
}

function releasePreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

function clearLookupResult() {
  result.value = null
  winners.value = []
  losers.value = []
  teaOnly.value = []
  errorText.value = ''
  externalGameId.value = null
  defaultSettleNote.value = ''
  loadedLookupLabel.value = ''
}

function reset() {
  controller?.abort()
  recognizing.value = false
  releasePreview()
  sourceFile.value = null
  fileName.value = ''
  errorText.value = ''
  result.value = null
  winners.value = []
  losers.value = []
  teaOnly.value = []
  externalGameId.value = null
  defaultSettleNote.value = ''
  loadedLookupLabel.value = ''
  lookupLoading.value = false
  detailLoading.value = false
  detailLoadingGameId.value = ''
}

async function ensureLookupStatus() {
  if (lookupStatus.value) return
  try {
    const st = await matchLookupApi.status()
    lookupStatus.value = st
    lookupAreaId.value = st.default_area_id || 1
  } catch {
    lookupStatus.value = {
      enabled: false,
      default_area_id: 1,
      areas: [{ id: 1, name: '艾欧尼亚' }],
    }
  }
}

function pickRoomPlayer(gameId: string) {
  lookupNickname.value = gameId
  if (lookupStatus.value?.enabled) {
    void runLookupMatches(false)
  }
}

async function runLookupMatches(forceRefresh = false) {
  const nick = lookupNickname.value.trim()
  if (!nick || lookupLoading.value) return
  lookupLoading.value = true
  errorText.value = ''
  clearLookupResult()
  try {
    const res = await matchLookupApi.matches({
      nickname: nick,
      area_id: lookupAreaId.value,
      all_count: lookupCount.value,
      force_refresh: forceRefresh,
    })
    lookupPayload.value = res
    if (res.area_id) {
      lookupAreaId.value = res.area_id
    }
  } catch (err: any) {
    errorText.value = err?.response?.data?.detail || err?.message || '战绩查询失败，请稍后重试'
  } finally {
    lookupLoading.value = false
  }
}

async function pickMatch(match: MatchLookupItem) {
  const openId = lookupPayload.value?.open_id || ''
  if (!openId || !match.game_id || detailLoading.value) return
  detailLoading.value = true
  detailLoadingGameId.value = match.game_id
  errorText.value = ''
  try {
    const res = await matchLookupApi.detail({
      open_id: openId,
      game_id: match.game_id,
      area_id: lookupPayload.value?.area_id || lookupAreaId.value,
    })
    releasePreview()
    sourceFile.value = null
    fileName.value = ''
    result.value = {
      model: 'match-lookup',
      winners: res.winners,
      losers: res.losers,
      warnings: res.warnings,
      elapsed_ms: res.elapsed_ms,
    }
    winners.value = res.winners.map(buildSlot)
    losers.value = res.losers.map(buildSlot)
    teaOnly.value = []
    externalGameId.value = res.game_id
    const timePart = match.time_text || ''
    const durPart = match.duration_text ? ` · ${match.duration_text}` : ''
    const modePart = match.mode_label ? `${match.mode_label} · ` : ''
    loadedLookupLabel.value = `${modePart}${timePart}${durPart}`
    defaultSettleNote.value = `战绩查询 ${timePart}${durPart}`.trim().slice(0, 200)
  } catch (err: any) {
    errorText.value = err?.response?.data?.detail || err?.message || '拉取对局 10 人名单失败'
  } finally {
    detailLoading.value = false
    detailLoadingGameId.value = ''
  }
}

function pick() {
  if (recognizing.value) return
  fileInput.value?.click()
}

function onInput(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) void recognize(file)
}

function onDrop(event: DragEvent) {
  dragging.value = false
  if (recognizing.value) return
  const file = event.dataTransfer?.files?.[0]
  if (file) void recognize(file)
}

function onPaste(event: ClipboardEvent) {
  if (!props.modelValue || activeTab.value !== 'upload' || settleConfirmOpen.value || recognizing.value) return
  const file = Array.from(event.clipboardData?.files || []).find((item) =>
    item.type.startsWith('image/'),
  )
  if (!file) return
  event.preventDefault()
  void recognize(file)
}

function validate(file: File): boolean {
  if (!IMAGE_TYPES.includes(file.type) && !/\.(jpe?g|png|webp|gif)$/i.test(file.name)) {
    ElMessage.warning('请上传 jpg、png、webp 或 gif 图片')
    return false
  }
  if (file.size > MAX_BYTES) {
    ElMessage.warning('图片不能超过 5MB')
    return false
  }
  return true
}

async function recognize(file: File) {
  if (!validate(file)) return
  controller?.abort()
  controller = new AbortController()
  releasePreview()
  sourceFile.value = file
  previewUrl.value = URL.createObjectURL(file)
  fileName.value = file.name
  errorText.value = ''
  result.value = null
  externalGameId.value = null
  defaultSettleNote.value = ''
  loadedLookupLabel.value = ''
  recognizing.value = true
  try {
    const res = await aiApi.recognizeMatch(file, controller.signal)
    result.value = res
    winners.value = res.winners.map(buildSlot)
    losers.value = res.losers.map(buildSlot)
    teaOnly.value = []
  } catch (err: any) {
    if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return
    errorText.value = err?.response?.data?.detail || err?.message || '战绩图识别失败'
  } finally {
    recognizing.value = false
  }
}

function onSettleDone(session: SessionRow, syncToTable: boolean) {
  const syncIds = syncToTable ? [...allResolvedIds.value] : undefined
  emit('settled', session, syncIds)
  emit('update:modelValue', false)
}

watch(activeTab, (tab) => {
  errorText.value = ''
  if (tab === 'lookup') {
    void ensureLookupStatus()
  }
})

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      window.addEventListener('paste', onPaste)
      void loadDefaultFees()
      if (activeTab.value === 'lookup') {
        void ensureLookupStatus()
      }
    } else {
      window.removeEventListener('paste', onPaste)
      settleConfirmOpen.value = false
      reset()
    }
  },
)

onUnmounted(() => {
  window.removeEventListener('paste', onPaste)
  reset()
})
</script>

<style scoped>
.msd-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msd-mode-tabs {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.msd-rate-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.msd-rate-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-main);
}

.msd-rate-chips {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.msd-rate-chip {
  height: 24px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  color: var(--app-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition: all 0.14s ease;
}

.msd-rate-chip:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
}

.msd-rate-chip.is-active {
  background: var(--app-primary-soft);
  border-color: var(--app-primary);
  color: var(--app-primary);
  font-weight: 600;
}

.msd-rate-field {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.msd-rate-input {
  width: 86px;
}

.danger {
  color: var(--el-color-danger);
}

.msd-loaded-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--app-radius-md);
  border: 1px solid rgba(64, 158, 255, 0.45);
  background: rgba(64, 158, 255, 0.08);
  font-size: 13px;
}

.msd-lookup-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-radius: var(--app-radius-md);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.msd-lookup-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.msd-room-chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.msd-room-chip {
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-surface, #fff);
  color: var(--app-text);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.msd-room-chip:hover,
.msd-room-chip.is-active {
  border-color: var(--el-color-primary);
  color: var(--el-color-primary);
  background: rgba(64, 158, 255, 0.08);
}

.msd-lookup-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.msd-lookup-profile {
  display: flex;
  align-items: center;
  gap: 8px;
}

.msd-profile-icon {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  object-fit: cover;
}

.msd-lookup-empty {
  text-align: center;
  padding: 20px 10px;
  color: var(--app-text-muted);
  font-size: 13px;
}

.msd-match-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 360px;
  overflow-y: auto;
  padding-right: 2px;
}

.msd-match-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-surface, #fff);
}

.msd-match-row.is-win {
  border-left: 3px solid var(--el-color-success);
}

.msd-match-row.is-loss {
  border-left: 3px solid var(--el-color-danger);
}

.msd-match-row.is-settled {
  border-color: rgba(230, 162, 60, 0.65);
  background: rgba(230, 162, 60, 0.06);
}

.msd-champ-icon {
  width: 34px;
  height: 34px;
  border-radius: 6px;
  object-fit: cover;
  flex: none;
}

.msd-match-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.msd-match-top {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.msd-match-time {
  font-weight: 600;
  font-size: 12.5px;
}

.msd-match-sub {
  display: flex;
  align-items: center;
  gap: 10px;
}

.msd-mode-hint {
  color: var(--app-text-muted);
  font-style: italic;
}

.msd-dropzone {
  border: 1.5px dashed var(--app-border-strong);
  border-radius: var(--app-radius-md);
  background: var(--app-bg-subtle);
  padding: 16px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.msd-dropzone:hover,
.msd-dropzone.is-dragging {
  border-color: var(--app-primary);
  background: var(--app-bg-hover);
}

.msd-drop-inner {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--app-text-main);
  font-size: 13.5px;
  text-align: left;
}

.msd-preview-bar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.msd-thumb {
  width: 72px;
  height: 48px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid var(--app-border);
}

.msd-preview-meta {
  flex: 1;
  min-width: 0;
  font-size: 13px;
}

.msd-warnings {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.msd-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.msd-counts {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  font-weight: 600;
}

.cnt.win {
  color: var(--el-color-success);
}

.cnt.loss {
  color: var(--el-color-danger);
}

.cnt.tea {
  color: var(--el-color-warning-dark-2, #b88230);
}

.cnt.err {
  color: var(--el-color-danger);
}

.msd-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.msd-col {
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md);
  background: var(--app-bg-panel);
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msd-col-win {
  border-top: 3px solid var(--el-color-success);
}

.msd-col-loss {
  border-top: 3px solid var(--el-color-danger);
}

.msd-col-tea {
  border-top: 3px solid var(--el-color-warning);
}

.msd-tea-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.msd-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}

.msd-items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msd-slot {
  padding: 8px 10px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.msd-slot.is-unmatched {
  border-color: rgba(230, 162, 60, 0.7);
}

.msd-slot.is-dup,
.msd-slot.is-black {
  border-color: rgba(245, 108, 108, 0.8);
  background: rgba(245, 108, 108, 0.08);
}

.msd-slot-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.msd-raw-wrap {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  flex: 1;
}

.msd-raw {
  font-weight: 600;
  font-size: 12.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.msd-badge {
  flex: none;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  padding: 2px 5px;
  border-radius: 4px;
  letter-spacing: 0.3px;
}

.msd-badge.is-mvp {
  color: #fff;
  background: linear-gradient(135deg, #f59e0b, #d97706);
}

.msd-badge.is-svp {
  color: #fff;
  background: linear-gradient(135deg, #8b5cf6, #6d28d9);
}

.msd-score {
  flex: none;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-muted);
}

.msd-slot-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: none;
}

.msd-switch-search {
  display: flex;
  justify-content: flex-end;
}

.msd-add-row {
  padding-top: 2px;
}

@media (max-width: 768px) {
  .msd-columns,
  .msd-tea-grid {
    grid-template-columns: 1fr;
  }
}
</style>
