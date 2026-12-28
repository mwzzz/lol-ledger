<template>
  <div class="page">
    <div class="page-head">
      <span class="page-title">店铺设置</span>
      <span class="page-sub">茶水默认值、押金提醒线、充值活动与账号</span>
      <div class="spacer"></div>
      <div v-if="auth.isAdmin" class="pos-seg" role="tablist">
        <button
          type="button"
          class="pos-seg-btn"
          :class="{ active: tab === 'basic' }"
          @click="tab = 'basic'"
        >
          基础设置
        </button>
        <el-tooltip content="仅管理员可见" placement="top">
          <button
            type="button"
            class="pos-seg-btn"
            :class="{ active: tab === 'recharge' }"
            @click="tab = 'recharge'"
          >
            <el-icon class="tab-lock"><Lock /></el-icon>充值活动
          </button>
        </el-tooltip>
        <el-tooltip content="仅管理员可见" placement="top">
          <button
            type="button"
            class="pos-seg-btn"
            :class="{ active: tab === 'accounts' }"
            @click="tab = 'accounts'"
          >
            <el-icon class="tab-lock"><Lock /></el-icon>账号管理
          </button>
        </el-tooltip>
        <el-tooltip content="仅管理员可见" placement="top">
          <button
            type="button"
            class="pos-seg-btn"
            :class="{ active: tab === 'check' }"
            @click="tab = 'check'"
          >
            <el-icon class="tab-lock"><Lock /></el-icon>数据自检
          </button>
        </el-tooltip>
      </div>
    </div>

    <div v-if="tab === 'basic'" class="panel form-panel">
          <el-form label-width="120px" style="max-width: 560px">
            <el-form-item label="店名">
              <el-input v-model="form.shop_name" maxlength="64" :disabled="!auth.isAdmin" />
            </el-form-item>
            <el-form-item label="默认茶水">
              <el-input v-model="form.last_tea" :disabled="!auth.isAdmin" autocomplete="off">
                <template #prefix>¥</template>
                <template #suffix>每人每局</template>
              </el-input>
            </el-form-item>
            <el-form-item label="押金不足线">
              <el-input v-model="form.low" :disabled="!auth.isAdmin" autocomplete="off">
                <template #prefix>¥</template>
                <template #suffix>低于这个数算押金不足</template>
              </el-input>
            </el-form-item>
            <el-form-item label="押金充足线">
              <el-input v-model="form.high" :disabled="!auth.isAdmin" autocomplete="off">
                <template #prefix>¥</template>
                <template #suffix>高于这个数显示绿色</template>
              </el-input>
            </el-form-item>
            <template v-if="auth.isAdmin">
              <div class="sub-head">
                <span class="sub-title">全店默认分红</span>
                <el-tooltip content="仅管理员可见" placement="top">
                  <el-icon class="admin-lock-icon"><Lock /></el-icon>
                </el-tooltip>
                <div class="spacer"></div>
                <el-button link type="primary" size="small" @click="tab = 'accounts'">
                  按账号单独设置分红比例 →
                </el-button>
              </div>
              <el-form-item label="分红方式">
                <el-radio-group v-model="form.dividend_mode">
                  <el-radio-button value="percent">按茶水比例</el-radio-button>
                  <el-radio-button value="fixed">每局固定</el-radio-button>
                </el-radio-group>
              </el-form-item>
              <el-form-item v-if="form.dividend_mode === 'percent'" label="默认分红比例">
                <el-input
                  v-model="form.dividend_rate"
                  autocomplete="off"
                >
                  <template #suffix>% · 未单设比例的账号默认用这个数</template>
                </el-input>
              </el-form-item>
              <el-form-item v-else label="每局分红">
                <el-input
                  v-model="form.dividend_fixed"
                  autocomplete="off"
                >
                  <template #prefix>¥</template>
                  <template #suffix>每局 · 按操作人局数计算</template>
                </el-input>
              </el-form-item>

              <div class="sub-head">
                <span class="sub-title">玩家端开放</span>
                <el-tooltip content="仅管理员可见" placement="top">
                  <el-icon class="admin-lock-icon"><Lock /></el-icon>
                </el-tooltip>
              </div>
              <el-form-item label="允许玩家自助查询">
                <div class="portal-toggle-row">
                  <el-switch v-model="form.player_portal_enabled" />
                  <span class="muted small">
                    开启后，玩家可用店员发放的专属链接或 6 位查询码查本人余额/流水并访问玩家墙
                  </span>
                </div>
              </el-form-item>
              <el-form-item v-if="form.player_portal_enabled" label="玩家登录入口">
                <div class="portal-toggle-row">
                  <el-input :model-value="playerPortalLoginUrl" readonly style="max-width: 300px" />
                  <el-button size="small" @click="copyPortalLoginUrl">复制地址</el-button>
                </div>
              </el-form-item>
              <el-form-item label="门店官网地址">
                <div class="portal-toggle-row">
                  <el-input
                    v-model="form.website_url"
                    placeholder="https://example.com/（留空则顶部栏不显示）"
                    maxlength="200"
                    clearable
                    style="max-width: 340px"
                  />
                  <span class="muted">
                    仅支持 http:// 或 https://；填好后顶部栏店名旁显示「官网 ↗」按钮，一键直达
                  </span>
                </div>
              </el-form-item>
              <el-divider content-position="left">记账清包模式</el-divider>
              <el-form-item label="开启记账清包">
                <div class="portal-toggle-row">
                  <el-switch v-model="form.settle_mode_enabled" />
                  <span class="muted">
                    开启后在玩家库上方显示多房工作台，支持 5V5 战绩图或手动勾选一键清包（与普通开局并存）
                  </span>
                </div>
              </el-form-item>
              <el-form-item label="每局固定输赢金额">
                <div class="portal-toggle-row">
                  <el-input
                    v-model="form.settle_stake"
                    :disabled="!form.settle_mode_enabled"
                    style="max-width: 180px"
                  >
                    <template #prefix>¥</template>
                  </el-input>
                  <span class="muted">
                    仅管理员可改；赢方 +本金−茶水，输方 −本金−茶水（免茶水免扣，专属茶水按专属价）
                  </span>
                </div>
              </el-form-item>
            </template>
            <el-form-item>
              <el-button v-if="auth.isAdmin" type="primary" :loading="saving" @click="saveSettings">
                保存设置
              </el-button>
              <span v-else class="muted small">只有管理员可以修改设置</span>
            </el-form-item>
          </el-form>
          <div class="note">
            押金颜色规则：低于不足线红色，介于两者之间黄色，高于充足线绿色。开局扣茶水时如果余额不够会扣成负数。
            <template v-if="auth.isAdmin">
              <br />
              分红规则：按茶水比例时，可在「账号管理」里为每个店员和管理员单独设置分红比例（留空则跟随全店默认 {{ form.dividend_rate }}%）；每局固定时统一按本人局数 × 每局金额计算。改动会实时影响看板汇总与未发工资，已发放/已结算记录保持不变。
            </template>
          </div>
        </div>

    <div v-else-if="auth.isAdmin && tab === 'recharge'" class="panel campaign-panel">
          <div class="check-head">
            <div>
              <div class="check-title">充值活动</div>
              <div class="muted small">
                加押金时自动按满足条件的最高档送一次赠金；批量导入玩家不赠送。赠金只能扣茶水，不能退款或划押。
              </div>
            </div>
            <div class="spacer"></div>
            <el-button type="primary" :icon="Plus" @click="openCampaign()">新增档位</el-button>
            <el-button :icon="Refresh" :loading="campaignLoading" @click="loadCampaigns">
              刷新
            </el-button>
          </div>

          <div v-if="campaignError" class="campaign-state">
            <span>充值活动加载失败，请检查网络或服务后重试。</span>
            <el-button type="primary" size="small" @click="loadCampaigns">重试</el-button>
          </div>
          <el-table v-else v-loading="campaignLoading" :data="campaigns" class="campaign-table">
            <el-table-column label="充值满" min-width="180">
              <template #default="{ row }">¥{{ formatCents(row.threshold_cents) }}</template>
            </el-table-column>
            <el-table-column label="赠送赠金" min-width="180">
              <template #default="{ row }">
                <span class="gift-text">¥{{ formatCents(row.bonus_cents) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="150" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openCampaign(row)">编辑</el-button>
                <el-button link type="danger" @click="removeCampaign(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div v-if="!campaignLoading && !campaignError && !campaigns.length" class="empty-hint">
            还没有充值活动
          </div>
        </div>

    <template v-else-if="auth.isAdmin && tab === 'accounts'">
        <div class="toolbar">
          <el-button type="primary" :icon="Plus" @click="openCreateAccount">新增账号</el-button>
          <el-button :icon="Refresh" @click="loadAccounts">刷新</el-button>
          <el-button v-if="auth.merchantLoginCode" @click="copyMerchantLoginUrl">
            复制本店登录链接（{{ auth.merchantLoginCode }}）
          </el-button>
          <div class="spacer"></div>
          <span class="muted small">
            {{ auth.merchantName }} · 只能管理本店账号；分红比例留空则跟随全店默认 {{ form.dividend_rate }}%
          </span>
        </div>

        <div class="panel desktop-only">
          <el-table v-loading="accountLoading" :data="accounts" :row-class-name="accountRowClass">
            <el-table-column label="用户名" min-width="150">
              <template #default="{ row }">
                <span class="cell-main">{{ row.username }}</span>
                <div v-if="row.id === auth.user?.id" class="cell-sub">这是你</div>
              </template>
            </el-table-column>
            <el-table-column label="显示名" width="140">
              <template #default="{ row }">
                <el-input
                  v-if="row.id === editingId"
                  v-model="editingName"
                  size="small"
                  @keyup.enter="saveName(row)"
                />
                <span v-else>{{ row.display_name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="角色" width="96">
              <template #default="{ row }">
                <el-tag size="small" :type="row.role === 'admin' ? 'warning' : 'info'" effect="plain">
                  {{ row.role === 'admin' ? '管理员' : '店员' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="分红比例" width="160">
              <template #default="{ row }">
                <template v-if="row.dividend_rate_percent !== null && row.dividend_rate_percent !== undefined">
                  <span class="rate-custom-val">{{ row.dividend_rate_percent }}%</span>
                  <el-tag size="small" type="primary" effect="plain" style="margin-left: 6px">自定义</el-tag>
                </template>
                <span v-else class="muted">跟随默认 ({{ form.dividend_rate }}%)</span>
                <div v-if="form.dividend_mode === 'fixed'" class="cell-sub">当前每局固定</div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-switch
                  :model-value="row.is_active"
                  :disabled="row.id === auth.user?.id"
                  @change="(value: boolean) => toggleActive(row, value)"
                />
              </template>
            </el-table-column>
            <el-table-column label="最后登录" width="140">
              <template #default="{ row }">
                <span class="muted">{{ row.last_login_at ? formatShort(row.last_login_at) : '从未登录' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="290" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openRateDialog(row)">改分红</el-button>
                <el-button link type="primary" @click="startEditName(row)">改显示名</el-button>
                <el-button link type="primary" @click="openReset(row)">重置密码</el-button>
                <el-button
                  v-if="!row.is_active && row.id !== auth.user?.id"
                  link
                  type="danger"
                  @click="removeAccount(row)"
                >
                  删除
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div class="mobile-only">
          <div v-loading="accountLoading" class="account-cards">
            <div
              v-for="row in accounts"
              :key="row.id"
              class="account-card"
              :class="{ 'is-inactive-card': !row.is_active }"
            >
              <div class="account-card-head">
                <div>
                  <div class="cell-main">{{ row.username }}</div>
                  <div v-if="row.id === auth.user?.id" class="cell-sub">这是你</div>
                </div>
                <el-tag size="small" :type="row.role === 'admin' ? 'warning' : 'info'" effect="plain">
                  {{ row.role === 'admin' ? '管理员' : '店员' }}
                </el-tag>
              </div>
              <div class="account-card-row">
                <span class="muted">显示名</span>
                <div class="account-card-value">
                  <el-input
                    v-if="row.id === editingId"
                    v-model="editingName"
                    size="small"
                    @keyup.enter="saveName(row)"
                  />
                  <span v-else>{{ row.display_name }}</span>
                  <el-button v-if="row.id === editingId" size="small" type="primary" @click="saveName(row)">
                    保存
                  </el-button>
                </div>
              </div>
              <div class="account-card-row">
                <span class="muted">分红比例</span>
                <span>
                  <template v-if="row.dividend_rate_percent !== null && row.dividend_rate_percent !== undefined">
                    <b class="rate-custom-val">{{ row.dividend_rate_percent }}%</b>（自定义）
                  </template>
                  <span v-else class="muted">跟随默认 ({{ form.dividend_rate }}%)</span>
                </span>
              </div>
              <div class="account-card-row">
                <span class="muted">状态</span>
                <el-switch
                  :model-value="row.is_active"
                  :disabled="row.id === auth.user?.id"
                  @change="(value: boolean) => toggleActive(row, value)"
                />
              </div>
              <div class="account-card-row">
                <span class="muted">最后登录</span>
                <span>{{ row.last_login_at ? formatShort(row.last_login_at) : '从未登录' }}</span>
              </div>
              <div class="account-card-ops">
                <el-button size="small" @click="openRateDialog(row)">改分红</el-button>
                <el-button size="small" @click="startEditName(row)">改显示名</el-button>
                <el-button size="small" @click="openReset(row)">重置密码</el-button>
                <el-button
                  v-if="!row.is_active && row.id !== auth.user?.id"
                  size="small"
                  type="danger"
                  plain
                  @click="removeAccount(row)"
                >
                  删除
                </el-button>
              </div>
            </div>
            <div v-if="!accountLoading && !accounts.length" class="empty-hint">还没有账号</div>
          </div>
        </div>
    </template>

    <div v-else-if="auth.isAdmin && tab === 'check'" class="panel check-panel">
          <div class="check-head">
            <div>
              <div class="check-title">数据自检</div>
              <div class="muted small">
                校验「玩家押金余额 = 流水合计 = 最后一条余额」。正常营业不用跑，只有手工改过数据库、恢复备份或怀疑数据异常时才需要。
              </div>
            </div>
            <div class="spacer"></div>
            <el-button type="primary" :loading="checking" @click="runCheck">
              立即自检
            </el-button>
          </div>

          <div v-if="report" class="check-report" :class="report.ok ? 'ok' : 'bad'">
            <div class="check-line">
              <el-icon><CircleCheck v-if="report.ok" /><Warning v-else /></el-icon>
              <span v-if="report.ok">
                数据一致，共检查 {{ report.checked }} 个玩家，押金合计
                ¥{{ formatCents(report.total_deposit_cents) }}，赠金合计
                ¥{{ formatCents(report.total_bonus_cents) }}
              </span>
              <span v-else>
                发现 {{ report.problems.length }} 个异常，请立即检查
              </span>
            </div>
            <el-table v-if="!report.ok" :data="report.problems" size="small">
              <el-table-column prop="game_id" label="玩家" min-width="130" />
              <el-table-column label="现金记录" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.stored_cents) }}</template>
              </el-table-column>
              <el-table-column label="现金流水" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.ledger_sum_cents) }}</template>
              </el-table-column>
              <el-table-column label="现金末条" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.last_balance_cents) }}</template>
              </el-table-column>
              <el-table-column label="赠金记录" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.stored_bonus_cents) }}</template>
              </el-table-column>
              <el-table-column label="赠金流水" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.ledger_bonus_sum_cents) }}</template>
              </el-table-column>
              <el-table-column label="赠金末条" width="110" align="right">
                <template #default="{ row }">¥{{ formatCents(row.last_bonus_cents) }}</template>
              </el-table-column>
            </el-table>
          </div>
        </div>

    <el-dialog v-model="accountVisible" title="新增账号" width="420px" :close-on-click-modal="false">
      <div class="reset-who">新账号会归属到 <b>{{ auth.merchantName }}</b></div>
      <el-form label-width="80px">
        <el-form-item label="用户名" required>
          <el-input v-model="accountForm.username" placeholder="3~32 位字母数字" />
        </el-form-item>
        <el-form-item label="显示名">
          <el-input v-model="accountForm.display_name" placeholder="比如 小美" maxlength="64" />
        </el-form-item>
        <el-form-item label="角色">
          <el-radio-group v-model="accountForm.role">
            <el-radio value="staff">店员</el-radio>
            <el-radio value="admin">管理员</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="初始密码" required>
          <el-input v-model="accountForm.password" type="password" show-password autocomplete="off" />
        </el-form-item>
        <el-form-item label="分红比例">
          <el-input
            v-model="accountForm.dividend_rate"
            placeholder="留空则跟随全店默认"
            autocomplete="off"
          >
            <template #suffix>% · 当前全店默认 {{ form.dividend_rate }}%</template>
          </el-input>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="accountVisible = false">取消</el-button>
        <el-button type="primary" :loading="accountSaving" @click="createAccount">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="rateVisible" title="设置分红比例" width="420px" :close-on-click-modal="false">
      <div class="reset-who">
        为 <b>{{ rateTarget?.display_name || rateTarget?.username }}</b>
        （{{ rateTarget?.role === 'admin' ? '管理员' : '店员' }}）设置专属分红比例
      </div>
      <el-form label-width="92px">
        <el-form-item label="分红比例">
          <el-input
            v-model="rateValue"
            placeholder="0~100 整数，留空跟随全店默认"
            autocomplete="off"
            @keyup.enter="saveRate()"
          >
            <template #suffix>%</template>
          </el-input>
        </el-form-item>
      </el-form>
      <div class="campaign-tip">
        留空或点击「恢复跟随默认」将使用全店默认比例（{{ form.dividend_rate }}%）。
        仅管理员可见并可修改，店员在看板仅看到自己的比例与分红金额。
      </div>
      <template #footer>
        <el-button
          v-if="rateTarget?.dividend_rate_percent !== null && rateTarget?.dividend_rate_percent !== undefined"
          :loading="rateSaving"
          @click="saveRate(true)"
        >
          恢复跟随默认
        </el-button>
        <el-button @click="rateVisible = false">取消</el-button>
        <el-button type="primary" :loading="rateSaving" @click="saveRate(false)">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="campaignVisible"
      :title="campaignEditingId ? '编辑充值档位' : '新增充值档位'"
      width="420px"
      :close-on-click-modal="false"
    >
      <el-form label-width="96px">
        <el-form-item label="充值满" required>
          <el-input v-model="campaignForm.threshold" placeholder="100.00" autocomplete="off">
            <template #prefix>¥</template>
          </el-input>
        </el-form-item>
        <el-form-item label="赠送赠金" required>
          <el-input v-model="campaignForm.bonus" placeholder="20.00" autocomplete="off">
            <template #prefix>¥</template>
          </el-input>
        </el-form-item>
      </el-form>
      <div class="campaign-tip">
        同一笔充值只赠送一次，取满足金额的最高档。赠金不能退款、不能划押，只能扣茶水。
      </div>
      <template #footer>
        <el-button @click="campaignVisible = false">取消</el-button>
        <el-button type="primary" :loading="campaignSaving" @click="saveCampaign">
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetVisible" title="重置密码" width="400px" :close-on-click-modal="false">
      <div class="reset-who">给 <b>{{ resetTarget?.username }}</b> 设置新密码</div>
      <el-input v-model="resetPassword" type="password" show-password placeholder="至少 8 位，含字母和数字" />
      <template #footer>
        <el-button @click="resetVisible = false">取消</el-button>
        <el-button type="primary" :loading="resetSaving" @click="submitReset">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { CircleCheck, Lock, Plus, Refresh, Warning } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { onMounted, reactive, ref, watch } from 'vue'

import { accountApi, campaignApi, overviewApi, settingsApi } from '@/api'
import type { AccountRow, DividendMode, RechargeCampaign, ReconcilePayload } from '@/api/types'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import { formatShort } from '@/utils/datetime'
import { formatCents, parseYuan } from '@/utils/money'
import { playerPortalLoginUrl as getPlayerPortalLoginUrl } from '@/utils/playerDomain'

const app = useAppStore()
const auth = useAuthStore()

const tab = ref('basic')
const form = reactive({
  shop_name: '',
  last_tea: '',
  low: '',
  high: '',
  dividend_mode: 'percent' as DividendMode,
  dividend_rate: '50',
  dividend_fixed: '0.00',
  player_portal_enabled: false,
  settle_mode_enabled: false,
  settle_stake: '30.00',
  website_url: '',
})
const playerPortalLoginUrl = getPlayerPortalLoginUrl()

async function copyPortalLoginUrl() {
  try {
    await navigator.clipboard.writeText(playerPortalLoginUrl)
    ElMessage.success('已复制玩家端登录入口地址')
  } catch {
    ElMessage.warning('请手动复制输入框内的地址')
  }
}

async function copyMerchantLoginUrl() {
  const code = auth.merchantLoginCode
  if (!code) {
    ElMessage.warning('当前门店尚未设置编码')
    return
  }
  const url = `${window.location.origin}/login?m=${encodeURIComponent(code)}`
  try {
    await navigator.clipboard.writeText(url)
    ElMessage.success('已复制本店专属登录链接')
  } catch {
    ElMessage.info(url)
  }
}
const saving = ref(false)

const accounts = ref<AccountRow[]>([])
const accountLoading = ref(false)
const accountVisible = ref(false)
const accountSaving = ref(false)
const accountForm = reactive({
  username: '',
  display_name: '',
  role: 'staff',
  password: '',
  dividend_rate: '',
})

const rateVisible = ref(false)
const rateTarget = ref<AccountRow | null>(null)
const rateValue = ref('')
const rateSaving = ref(false)

const editingId = ref<number | null>(null)
const editingName = ref('')

const campaigns = ref<RechargeCampaign[]>([])
const campaignLoading = ref(false)
const campaignError = ref(false)
const campaignVisible = ref(false)
const campaignSaving = ref(false)
const campaignEditingId = ref<number | null>(null)
const campaignForm = reactive({ threshold: '', bonus: '' })

const resetVisible = ref(false)
const resetTarget = ref<AccountRow | null>(null)
const resetPassword = ref('')
const resetSaving = ref(false)

const checking = ref(false)
const report = ref<ReconcilePayload | null>(null)

async function loadSettings() {
  const data = await settingsApi.get()
  form.shop_name = data.shop_name
  form.last_tea = formatCents(data.last_tea_cents)
  form.low = formatCents(data.deposit_low_cents)
  form.high = formatCents(data.deposit_high_cents)
  if (data.dividend_mode !== undefined) {
    form.dividend_mode = data.dividend_mode
  }
  if (data.dividend_rate_percent !== undefined) {
    form.dividend_rate = String(data.dividend_rate_percent)
  }
  if (data.dividend_fixed_cents !== undefined) {
    form.dividend_fixed = formatCents(data.dividend_fixed_cents)
  }
  form.player_portal_enabled = Boolean(data.player_portal_enabled)
  form.settle_mode_enabled = Boolean(data.settle_mode_enabled)
  if (data.settle_stake_cents !== undefined) {
    form.settle_stake = formatCents(data.settle_stake_cents)
  }
  form.website_url = (data.website_url || '').trim()
  app.setWebsiteUrl(form.website_url)
  app.setSettleModeEnabled(Boolean(data.settle_mode_enabled))
}

async function saveSettings() {
  const tea = parseYuan(form.last_tea)
  const low = parseYuan(form.low)
  const high = parseYuan(form.high)
  if (tea === null || low === null || high === null) {
    ElMessage.warning('金额格式不正确，最多两位小数')
    return
  }
  if (high <= low) {
    ElMessage.warning('押金充足线必须大于不足线')
    return
  }
  const rate = Number(form.dividend_rate)
  if (!Number.isInteger(rate) || rate < 0 || rate > 100) {
    ElMessage.warning('分红比例要填 0~100 的整数')
    return
  }
  const fixed = parseYuan(form.dividend_fixed)
  if (fixed === null) {
    ElMessage.warning('每局分红金额格式不正确，最多两位小数')
    return
  }
  if (form.dividend_mode === 'fixed' && fixed <= 0) {
    ElMessage.warning('按局分红时，每局金额要大于 0')
    return
  }
  const settleStake = parseYuan(form.settle_stake)
  if (settleStake === null || settleStake < 100 || settleStake > 1000000) {
    ElMessage.warning('每局固定输赢金额需在 ¥1.00 ~ ¥10000.00 之间')
    return
  }
  const websiteUrl = form.website_url.trim()
  if (websiteUrl && !/^https?:\/\/\S+$/i.test(websiteUrl)) {
    ElMessage.warning('门店官网地址需以 http:// 或 https:// 开头，且不能含空格')
    return
  }
  saving.value = true
  try {
    const saved = await settingsApi.update({
      shop_name: form.shop_name.trim(),
      last_tea_cents: tea,
      deposit_low_cents: low,
      deposit_high_cents: high,
      dividend_rate_percent: rate,
      dividend_mode: form.dividend_mode,
      dividend_fixed_cents: fixed,
      player_portal_enabled: form.player_portal_enabled,
      settle_mode_enabled: form.settle_mode_enabled,
      settle_stake_cents: settleStake,
      website_url: websiteUrl,
    })
    app.setWebsiteUrl(saved.website_url || '')
    app.setSettleModeEnabled(Boolean(saved.settle_mode_enabled))
    ElMessage.success('设置已保存')
    await loadSettings()
  } finally {
    saving.value = false
  }
}

async function runCheck() {
  checking.value = true
  try {
    report.value = await overviewApi.reconcile()
  } finally {
    checking.value = false
  }
}

async function loadAccounts() {
  if (!auth.isAdmin) return
  accountLoading.value = true
  try {
    accounts.value = await accountApi.list()
  } finally {
    accountLoading.value = false
  }
}

async function loadCampaigns() {
  if (!auth.isAdmin) return
  campaignLoading.value = true
  campaignError.value = false
  try {
    campaigns.value = await campaignApi.list()
  } catch {
    campaigns.value = []
    campaignError.value = true
  } finally {
    campaignLoading.value = false
  }
}

function openCampaign(row?: RechargeCampaign) {
  campaignEditingId.value = row?.id || null
  campaignForm.threshold = row ? formatCents(row.threshold_cents) : ''
  campaignForm.bonus = row ? formatCents(row.bonus_cents) : ''
  campaignVisible.value = true
}

async function saveCampaign() {
  const threshold = parseYuan(campaignForm.threshold)
  const bonus = parseYuan(campaignForm.bonus)
  if (threshold === null || bonus === null || threshold <= 0 || bonus <= 0) {
    ElMessage.warning('充值金额和赠送赠金都要大于 0')
    return
  }
  campaignSaving.value = true
  try {
    if (campaignEditingId.value) {
      await campaignApi.update(campaignEditingId.value, {
        threshold_cents: threshold,
        bonus_cents: bonus,
      })
      ElMessage.success('充值活动已更新')
    } else {
      await campaignApi.create({ threshold_cents: threshold, bonus_cents: bonus })
      ElMessage.success('充值活动已新增')
    }
    campaignVisible.value = false
    await loadCampaigns()
  } finally {
    campaignSaving.value = false
  }
}

async function removeCampaign(row: RechargeCampaign) {
  try {
    await ElMessageBox.confirm(
      `删除「满 ¥${formatCents(row.threshold_cents)} 送 ¥${formatCents(row.bonus_cents)}」？已产生的赠金不受影响。`,
      '删除充值档位',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  await campaignApi.remove(row.id)
  ElMessage.success('已删除')
  await loadCampaigns()
}

function parseOptionalRate(raw: string): number | null | 'invalid' {
  const text = raw.trim()
  if (!text) return null
  const rate = Number(text)
  if (!Number.isInteger(rate) || rate < 0 || rate > 100) return 'invalid'
  return rate
}

function openCreateAccount() {
  accountForm.username = ''
  accountForm.display_name = ''
  accountForm.role = 'staff'
  accountForm.password = ''
  accountForm.dividend_rate = ''
  accountVisible.value = true
}

async function createAccount() {
  if (!accountForm.username.trim() || !accountForm.password) {
    ElMessage.warning('用户名和密码都要填')
    return
  }
  const rate = parseOptionalRate(accountForm.dividend_rate)
  if (rate === 'invalid') {
    ElMessage.warning('分红比例要填 0~100 的整数，或留空跟随全店默认')
    return
  }
  accountSaving.value = true
  try {
    await accountApi.create({
      username: accountForm.username.trim(),
      display_name: accountForm.display_name.trim(),
      role: accountForm.role,
      password: accountForm.password,
      ...(rate !== null ? { dividend_rate_percent: rate } : {}),
    })
    ElMessage.success('账号已创建')
    accountVisible.value = false
    await loadAccounts()
  } finally {
    accountSaving.value = false
  }
}

function openRateDialog(row: AccountRow) {
  rateTarget.value = row
  rateValue.value =
    row.dividend_rate_percent !== null && row.dividend_rate_percent !== undefined
      ? String(row.dividend_rate_percent)
      : ''
  rateVisible.value = true
}

async function saveRate(resetDefault = false) {
  if (!rateTarget.value) return
  const parsed = resetDefault ? null : parseOptionalRate(rateValue.value)
  if (parsed === 'invalid') {
    ElMessage.warning('分红比例要填 0~100 的整数，或留空恢复跟随全店默认')
    return
  }
  rateSaving.value = true
  try {
    await accountApi.update(rateTarget.value.id, { dividend_rate_percent: parsed })
    ElMessage.success(
      parsed === null ? '已恢复跟随全店默认比例' : `分红比例已设为 ${parsed}%`,
    )
    rateVisible.value = false
    await loadAccounts()
  } finally {
    rateSaving.value = false
  }
}

function startEditName(row: AccountRow) {
  editingId.value = row.id
  editingName.value = row.display_name
}

async function saveName(row: AccountRow) {
  await accountApi.update(row.id, { display_name: editingName.value.trim() })
  editingId.value = null
  ElMessage.success('已保存')
  await loadAccounts()
}

function accountRowClass({ row }: { row: AccountRow }) {
  return row.is_active ? '' : 'is-inactive-row'
}

async function toggleActive(row: AccountRow, value: boolean) {
  try {
    await accountApi.update(row.id, { is_active: value })
    ElMessage.success(value ? '已启用' : '已停用')
  } finally {
    await loadAccounts()
  }
}

async function removeAccount(row: AccountRow) {
  try {
    await ElMessageBox.confirm(
      `确认删除已停用账号「${row.display_name || row.username}（${row.username}）」？无历史记录将彻底删除；有历史流水或场次的账号将归档隐藏（历史记录与操作人名称完整保留），且无法再登录。`,
      '删除账号',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  const res = await accountApi.remove(row.id)
  ElMessage.success(
    res.mode === 'deleted'
      ? `账号 ${row.username} 已彻底删除`
      : `账号 ${row.username} 已归档隐藏（历史记录完整保留）`,
  )
  await loadAccounts()
}

function openReset(row: AccountRow) {
  resetTarget.value = row
  resetPassword.value = ''
  resetVisible.value = true
}

async function submitReset() {
  if (!resetTarget.value) return
  if (resetPassword.value.length < 8) {
    ElMessage.warning('密码至少 8 位')
    return
  }
  resetSaving.value = true
  try {
    await accountApi.resetPassword(resetTarget.value.id, resetPassword.value)
    ElMessage.success('密码已重置，对方需要重新登录')
    resetVisible.value = false
  } finally {
    resetSaving.value = false
  }
}

watch(tab, (value) => {
  if (value === 'accounts') loadAccounts()
  if (value === 'recharge') loadCampaigns()
})

onMounted(async () => {
  await loadSettings()
  if (auth.isAdmin) await loadAccounts()
})
</script>

<style scoped>
.form-panel {
  padding: 20px 20px 8px;
  max-width: 760px;
}

.note {
  margin-top: 6px;
  padding: 10px 12px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  border-radius: 8px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
  max-width: 640px;
}

.small {
  font-size: 12px;
}

.tab-lock {
  margin-right: 4px;
  vertical-align: -1px;
}

.admin-lock-icon {
  font-size: 14px;
  color: var(--el-color-warning);
  cursor: help;
}

.sub-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 18px 0 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--app-border);
}

.sub-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-main);
}

.rate-custom-val {
  color: var(--app-primary);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.reset-who {
  margin-bottom: 12px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.check-panel {
  padding: 16px 18px;
}

.campaign-panel {
  padding: 16px 18px;
}

.campaign-table {
  margin-top: 14px;
}

.campaign-state {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  background: var(--app-bg-subtle);
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}

.gift-text {
  color: var(--el-color-success);
  font-weight: 600;
}

.campaign-tip {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

.check-head {
  display: flex;
  align-items: flex-start;
  gap: 14px;
}

.check-title {
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 4px;
}

.check-report {
  margin-top: 14px;
  border-radius: 8px;
  padding: 12px 14px;
  font-size: 12.5px;
}

.check-report.ok {
  background: rgba(62, 207, 142, 0.08);
  border: 1px solid rgba(62, 207, 142, 0.25);
  color: var(--el-color-success);
}

.check-report.bad {
  background: rgba(255, 92, 92, 0.08);
  border: 1px solid rgba(255, 92, 92, 0.3);
  color: var(--el-color-danger);
}

.check-line {
  display: flex;
  align-items: center;
  gap: 8px;
}

.check-report.bad .el-table {
  margin-top: 10px;
}

.account-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.account-card {
  padding: 12px 14px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md);
}

.is-inactive-card,
:deep(.is-inactive-row) {
  opacity: 0.55;
}

.account-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--app-border);
}

.account-card-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 8px;
  font-size: 12.5px;
}

.account-card-value {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex: 1;
  min-width: 0;
}

.account-card-ops {
  display: flex;
  gap: 6px;
  margin-top: 10px;
}

.account-card-ops :deep(.el-button) {
  flex: 1;
  margin-left: 0;
}

.portal-toggle-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

@media (max-width: 768px) {
  .form-panel {
    padding: 16px 14px 4px;
  }

  .form-panel :deep(.el-form-item) {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }

  .form-panel :deep(.el-form-item__label) {
    width: auto !important;
    justify-content: flex-start;
    padding: 0 0 4px;
    line-height: 1.4;
  }

  .form-panel :deep(.el-form-item__content) {
    margin-left: 0 !important;
  }

  .check-head {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }
}
</style>
