<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <section v-if="isDelegationModule" class="delegation-panel" data-testid="delegation-panel">
      <header class="delegation-head">
        <h3>代理办理核对</h3>
        <p class="page-desc">
          代理人只能用本人身份，在受托小班范围内承接待办。先核对谁是此刻可办理的人，再发起确认或补交。
        </p>
      </header>
      <div class="delegation-row">
        <label class="delegation-field">
          <span>记录编号</span>
          <input v-model="activeId" data-testid="delegation-active-id" placeholder="如 2" />
        </label>
        <label class="delegation-field">
          <span>小班</span>
          <select v-model="activeTract" data-testid="delegation-tract">
            <option value="">按记录自动判断</option>
            <option v-for="tract in tractOptions" :key="tract" :value="tract">{{ tract }}</option>
          </select>
        </label>
        <button class="btn" type="button" data-testid="delegation-refresh" :disabled="!activeId" @click="refreshApproval">
          核对可办理人
        </button>
      </div>

      <p v-if="approvalError" class="error-text">{{ approvalError }}</p>
      <div v-if="approvalView" data-testid="delegation-view">
        <p v-if="approvalView.提示" class="page-desc">{{ approvalView.提示 }}</p>
        <div class="delegation-grid">
          <article class="delegation-card">
            <h4>此刻可办理（{{ approvalView.环节 }}）</h4>
            <ul>
              <li v-for="item in approvalView.当前可办理" :key="item.委托编号" data-testid="delegation-operator">
                <strong>{{ item.代理人 }}</strong>（{{ item.代理人工号 }}）
                <span class="tag">代 {{ item.委托人 }} · {{ item.委托岗位 }}</span>
                <span class="tag">委托 {{ item.委托编号 }}</span>
                <span class="tag">小班 {{ item.小班范围.join('、') }}</span>
              </li>
              <li v-if="!approvalView.当前可办理.length" class="empty-state">当前没有生效委托可承接待办</li>
            </ul>
          </article>

          <article v-if="approvalView.旧委托?.length" class="delegation-card">
            <h4>旧委托（只能补证，不能批准）</h4>
            <ul>
              <li v-for="item in approvalView.旧委托" :key="item.委托编号" data-testid="delegation-expired">
                <strong>{{ item.代理人 }}</strong> · 委托 {{ item.委托编号 }} · {{ item.状态 }}
                <span class="tag">{{ item.小班范围.join('、') }}</span>
                <span class="tag">失效 {{ item.失效日期 }}</span>
              </li>
            </ul>
          </article>

          <article class="delegation-card" data-testid="delegation-deliveries">
            <h4>送件与补交</h4>
            <ul>
              <li v-for="item in approvalView.送件记录" :key="item.送件号">
                <strong>{{ item.送件号 }}</strong> · {{ item.送件人 }}
                <span class="tag">回执 {{ item.回执状态 }}</span>
                <span class="tag">凭据 {{ item.凭据状态 }}</span>
                <span class="tag">{{ item.是否可补交 ? `可补交：${item.可补交人}` : '无需补交' }}</span>
                <span class="tag">{{ item.送件是否能再用于批准 ? '可作为批准依据' : '不能再用于批准' }}</span>
              </li>
              <li v-if="!approvalView.送件记录.length" class="empty-state">暂无送件记录</li>
            </ul>
          </article>

          <article class="delegation-card" data-testid="delegation-effective">
            <h4>唯一生效的代理结论</h4>
            <ul>
              <li v-for="item in approvalView.已生效结论" :key="item.委托编号 + item.小班">
                <strong>{{ item.实际代理人 }}</strong> 代 {{ item.原落款人 }}（{{ item.原落款岗位 }}）
                <span class="tag">委托 {{ item.委托编号 }}</span>
                <span class="tag">{{ item.小班 }}</span>
                <span class="tag">{{ item.状态 }}</span>
                <span v-if="item.结论编号" class="tag">结论 {{ item.结论编号 }}</span>
              </li>
              <li v-if="!approvalView.已生效结论.length" class="empty-state">尚无已生效代理结论</li>
            </ul>
            <ul v-if="approvalView.恢复审批进展?.length" class="delegation-progress">
              <li v-for="item in approvalView.恢复审批进展" :key="item.委托编号">
                恢复审批已由 {{ item.实际代理人 }} 代 {{ item.原落款岗位 }} 办理，原落款 {{ item.原落款人 }}
              </li>
            </ul>
          </article>
        </div>
      </div>

      <form class="delegation-delegate" data-testid="delegation-form" @submit.prevent="submitDelegatedAction">
        <label class="delegation-field">
          <span>代理人（本人）</span>
          <input v-model="delegateForm.agentName" data-testid="delegate-agent" required />
        </label>
        <label class="delegation-field">
          <span>代理人工号</span>
          <input v-model="delegateForm.agentId" data-testid="delegate-agent-id" required />
        </label>
        <label class="delegation-field">
          <span>委托编号</span>
          <input v-model="delegateForm.delegationCode" data-testid="delegate-code" required />
        </label>
        <label class="delegation-field">
          <span>送件号（可选）</span>
          <input v-model="delegateForm.deliveryNo" data-testid="delegate-delivery" />
        </label>
        <div class="page-actions">
          <button
            v-for="action in delegationActions"
            :key="action"
            class="btn primary"
            type="submit"
            :data-testid="`delegate-action-${action}`"
            :disabled="!activeId"
            @click="pendingDelegatedAction = action"
          >
            以代理身份{{ action }}
          </button>
        </div>
        <p v-if="delegationMessage" data-testid="delegation-message" :class="delegationOk ? 'ok-text' : 'error-text'">
          {{ delegationMessage }}
        </p>
      </form>
    </section>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadApprovalView,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { ApprovalView, DelegateContext, EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

// ---- 代理办理核对 -------------------------------------------------
const isDelegationModule = Boolean(meta.delegation)
const delegationActions = meta.delegation?.actions ?? []
const activeId = ref('')
const activeTract = ref('')
const approvalView = ref<ApprovalView | null>(null)
const approvalError = ref('')
const delegationMessage = ref('')
const delegationOk = ref(false)
const pendingDelegatedAction = ref('')
const delegateForm = ref<DelegateContext>({
  agentName: '',
  agentId: '',
  delegationCode: '',
  tract: '',
  deliveryNo: '',
})
const tractOptions = computed(() => {
  const fromView = approvalView.value?.小班范围 ?? []
  if (fromView.length) return fromView
  const field = meta.delegation?.tractField
  if (!field) return []
  const row = rows.value.find((item) => String(item.id) === activeId.value)
  const value = row?.[field]
  if (typeof value !== 'string' || !value) return []
  return value.split(/[、，,]/).map((part) => part.trim()).filter(Boolean)
})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  if (isDelegationModule && delegationActions.includes(action)) {
    // 需要核对代理权限的动作统一走代理办理面板，不在表格里直接执行。
    activeId.value = String(row.id)
    const field = meta.delegation?.tractField
    const value = field ? row[field] : ''
    const tracts = typeof value === 'string'
      ? value.split(/[、，,]/).map((part) => part.trim()).filter(Boolean)
      : []
    activeTract.value = tracts.length === 1 ? tracts[0] : ''
    delegationMessage.value = ''
    await refreshApproval()
    return
  }
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function refreshApproval() {
  approvalError.value = ''
  approvalMessageClear()
  if (!activeId.value) {
    approvalView.value = null
    return
  }
  try {
    approvalView.value = await loadApprovalView(meta.key, Number(activeId.value), activeTract.value || undefined)
    if ((approvalView.value.小班范围 ?? []).length === 1) {
      activeTract.value = approvalView.value.小班范围[0]
    } else if (!activeTract.value && approvalView.value.小班) {
      activeTract.value = approvalView.value.小班
    }
  } catch (error) {
    approvalView.value = null
    approvalError.value = error instanceof Error ? error.message : '代理审批视图读取失败'
  }
}

function approvalMessageClear() {
  delegationMessage.value = ''
}

async function submitDelegatedAction() {
  const action = pendingDelegatedAction.value
  if (!action) {
    delegationMessage.value = '请选择要办理的动作'
    delegationOk.value = false
    return
  }
  delegationOk.value = false
  delegationMessage.value = ''
  try {
    const context: DelegateContext = {
      ...delegateForm.value,
      tract: activeTract.value || delegateForm.value.tract,
    }
    const result = await applyAction(meta.key, Number(activeId.value), action, context)
    delegationOk.value = result.ok
    delegationMessage.value = result.message
    if (result.ok) {
      await reload()
      await refreshApproval()
    }
  } catch (error) {
    delegationMessage.value = error instanceof Error ? error.message : '代理办理失败'
  } finally {
    pendingDelegatedAction.value = ''
  }
}

watch(activeTract, () => {
  if (activeId.value) void refreshApproval()
})

watch(rows, () => {
  if (!isDelegationModule || activeId.value) return
  const candidate = rows.value.find((row) => String(row.status) === statusForDelegation())
  if (candidate) {
    activeId.value = String(candidate.id)
    void refreshApproval()
  }
})

function statusForDelegation(): string {
  if (meta.key === 'burn_area') return '需复评'
  return '已制定'
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
