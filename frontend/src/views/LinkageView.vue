<template>
  <section class="linkage-page" data-testid="linkage-page">
    <header class="page-head">
      <div>
        <h2>撤回复核联动</h2>
        <p class="page-desc">
          工程师撤回误结研判后，已签发结论与模型原始判断仍可核对；在途维修签收按分流进入
          <strong>撤回复核回执复查</strong>，或先<strong>撤销工具领用</strong>、待补一轮复核；
          同一故障始终只有一份生效维修确认。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="linkage-refresh" type="button" :disabled="loading" @click="reloadAll">
          {{ loading ? '加载中…' : '刷新链路' }}
        </button>
      </div>
    </header>

    <div class="story-banner" data-testid="story-banner">
      <strong>验收剧情 · 轴承 vs 电气</strong>
      <span>
        模型给出「轴承故障」，人工研判误签为「电气故障」。维修已受理拆机申请，现场凭申请领取电气专用工具，
        最终签收尚未提交时研判员撤回。选择 <code>PRED-20261207-BRG01</code> 可走完整分流 B；
        <code>BRG02</code> 演示无专用领用的分流 A；<code>BRG03</code> 为「先签收后撤回」凭证留存；
        <code>BRG04</code> 为回执已闭环样例。
      </span>
    </div>

    <p v-if="notice" class="notice" :class="notice.kind" data-testid="linkage-notice" role="status">{{ notice.text }}</p>
    <p v-if="loadError" class="error-text" data-testid="linkage-error" role="alert">{{ loadError }}</p>

    <div class="chain-tabs" data-testid="chain-tabs">
      <button
        v-for="c in chains"
        :key="c.chain_key"
        type="button"
        class="chain-tab"
        :class="{ active: c.chain_key === selectedKey }"
        :data-testid="`chain-tab-${c.chain_key}`"
        @click="selectChain(c.chain_key)"
      >
        <span class="chain-code">{{ c.prediction_code }}</span>
        <span class="chain-fault">{{ c.model_fault }}</span>
        <span class="chain-badges">
          <span class="status-badge" :class="badgeClass(c.withdrawn ? '已撤回' : '已确认')">{{ c.withdrawn ? '研判已撤回' : '研判有效' }}</span>
          <span v-if="c.active_issue_count" class="status-badge b-warn">领用中 {{ c.active_issue_count }}</span>
          <span v-if="c.receipt_count" class="status-badge b-ok">回执 {{ c.receipt_count }}</span>
          <span v-if="c.gate_state" class="status-badge b-info">{{ c.gate_state }}</span>
        </span>
      </button>
    </div>

    <div v-if="chain" class="chain-detail" data-testid="chain-detail">
      <!-- 双结论核对 -->
      <div class="duo-grid">
        <article class="panel" data-testid="model-panel">
          <h3>① 模型原始判断 <span class="panel-tag">撤回后仍可核对</span></h3>
          <dl class="kv">
            <dt>预测编号</dt><dd>{{ chain.prediction.预测编号 }}</dd>
            <dt>设备</dt><dd>{{ chain.prediction.设备编号 }}<template v-if="chain.prediction.设备名称"> · {{ chain.prediction.设备名称 }}</template></dd>
            <dt>模型版本</dt><dd>{{ chain.prediction.模型版本 || '本地分类模型' }}</dd>
            <dt>预测故障</dt><dd class="strong fault-bearing">{{ chain.prediction.预测故障 }}</dd>
            <dt>置信度</dt><dd>{{ chain.prediction.置信度值 }}</dd>
          </dl>
          <h4>判断证据（原始特征）</h4>
          <div class="table-scroll mini-scroll">
            <table class="data-table mini-table" data-testid="prediction-evidence">
              <thead><tr><th>特征</th><th>数值</th><th>判据</th><th>判断</th></tr></thead>
              <tbody>
                <tr v-for="(e, i) in evidenceList(chain.prediction)" :key="i">
                  <td>{{ e.特征 }}</td><td>{{ e.数值 }}</td><td>{{ e.判据 }}</td><td>{{ e.判断 }}</td>
                </tr>
                <tr v-if="!evidenceList(chain.prediction).length"><td colspan="4" class="muted">无结构化证据</td></tr>
              </tbody>
            </table>
          </div>
        </article>

        <article class="panel" data-testid="review-panel">
          <h3>② 人工研判轮次 <span class="panel-tag">签发结论留档</span></h3>
          <div
            v-for="r in chain.reviews"
            :key="r.id"
            class="entity-card"
            :data-testid="`review-card-${r.id}`"
            :data-status="r.status"
          >
            <div class="card-head">
              <span class="entity-code">
                {{ r.研判编号 }}
                <em v-if="Number(r.round) > 1" class="round-tag">第 {{ r.round }} 轮补复核</em>
              </span>
              <span class="status-badge" :class="badgeClass(String(r.status))">{{ r.status }}</span>
            </div>
            <dl class="kv">
              <dt>最终结论</dt>
              <dd class="strong" :class="{ 'conclusion-withdrawn': r.status === '已撤回' }">{{ r.最终结论 }}</dd>
              <dt>研判意见</dt><dd>{{ r.研判意见 }}</dd>
              <dt>负责人</dt><dd>{{ r.负责人 }}<template v-if="r.签发时间"> · 签发 {{ r.签发时间 }}</template></dd>
            </dl>

            <div v-if="r.withdrawal" class="withdraw-box" data-testid="withdrawal-stamp">
              <p><strong>撤回留档：</strong>{{ r.withdrawal.撤回人 }} 于 {{ r.withdrawal.撤回时间 }} 撤回</p>
              <p class="muted">撤回原因：{{ r.withdrawal.撤回原因 }}</p>
              <details class="snapshot-details">
                <summary>核对撤回时固化的签发结论与模型快照</summary>
                <pre class="snapshot-json">{{ JSON.stringify(r.withdrawal, null, 2) }}</pre>
              </details>
            </div>

            <button
              v-if="r.status === '已确认'"
              type="button"
              class="btn danger"
              :data-testid="`withdraw-review-${r.id}`"
              :disabled="busy === `withdraw-${r.id}`"
              @click="withdrawReview(r)"
            >{{ busy === `withdraw-${r.id}` ? '撤回中…' : '撤回误结研判（联动维修签收）' }}</button>
          </div>
        </article>
      </div>

      <!-- 分流闸门 -->
      <section v-if="chain.gate" class="panel gate-panel" :class="`gate-${chain.gate.code}`" data-testid="gate-panel" :data-code="chain.gate.code">
        <h3>③ 维修签收分流研判
          <span class="status-badge" :class="badgeClass(String(chain.gate.state))">{{ chain.gate.state }}</span>
        </h3>
        <p class="gate-message" data-testid="gate-message">{{ chain.gate.message }}</p>
        <div class="gate-actions">
          <button
            v-if="chain.gate.code === 'ALLOW_ORIGINAL_SIGNOFF' && openRepair"
            type="button"
            class="btn primary"
            :data-testid="`gate-signoff-${openRepair.id}`"
            :disabled="busy.startsWith('signoff')"
            @click="signoff(openRepair)"
          >提交原签收 → 生成撤回复核回执并进入复查</button>

          <template v-if="chain.gate.code === 'NEED_REVOKE_COLLECTION'">
            <button
              v-for="issueSnap in chain.gate.blocking_tool_issues"
              :key="issueSnap.领用编号"
              type="button"
              class="btn danger"
              :data-testid="`gate-revoke-${issueSnap.领用编号}`"
              @click="revokeIssue(issueByCode(String(issueSnap.领用编号)))"
            >先撤销领用：{{ issueSnap.领用编号 }}（{{ issueSnap.工具名称 }}）</button>
          </template>

          <span v-if="chain.gate.code === 'NEED_NEW_REVIEW_ROUND'" class="gate-hint" data-testid="gate-b2-hint">
            领用撤销已留痕：请使用下方「分流 B 闭环向导」补一轮研判，再以新维修确认领取新研判；原维修可在维修卡片上撤回关闭。
          </span>
          <span v-if="chain.gate.code === 'REREVIEW_PENDING'" class="gate-hint">
            回执已生成且待复核，请在下方「撤回复核回执」卡片填写复核结论并完成复核。
          </span>
          <span v-if="chain.gate.code === 'WITHDRAWN_REVIEW_NOT_CLAIMABLE'" class="gate-hint">
            该维修是撤回后新发起的记录，不能领取原研判；请走补一轮复核向导。
          </span>
          <span v-if="chain.gate.code === 'SIGNED_EFFECTIVE'" class="gate-hint">
            维修已签收生效，当时使用的研判与模型结论已在签收快照中固化。
          </span>
          <span v-if="chain.gate.code === 'REPAIR_CLOSED'" class="gate-hint">原维修已撤回关闭，请以新一轮研判发起新的维修确认。</span>
        </div>
      </section>

      <!-- 维修记录 -->
      <section class="panel" data-testid="repairs-panel">
        <h3>④ 维修记录 <span class="panel-tag">使用撤回复核回执</span></h3>
        <div
          v-for="rep in chain.repairs"
          :key="rep.id"
          class="entity-card repair-card"
          :data-testid="`repair-card-${rep.id}`"
          :data-status="rep.status"
        >
          <div class="card-head">
            <span class="entity-code">{{ rep.记录编号 }}</span>
            <span class="status-badge" :class="badgeClass(String(rep.status))">{{ rep.status }}</span>
          </div>
          <dl class="kv">
            <dt>故障类型</dt><dd>{{ rep.故障类型 }}</dd>
            <dt>处置状态（当时签收处置）</dt><dd>{{ rep.处置状态 }}</dd>
            <dt>负责人 / 报修</dt><dd>{{ rep.负责人 }} · {{ rep.报修时间 }}</dd>
            <template v-if="rep.拆机申请编号">
              <dt>拆机申请 / 受理</dt><dd>{{ rep.拆机申请编号 }} · {{ rep.受理状态 || '已受理' }}<template v-if="rep.受理时间">（{{ rep.受理时间 }}）</template></dd>
            </template>
            <template v-if="rep.link_state"><dt>联动状态</dt><dd>{{ rep.link_state }}</dd></template>
            <template v-if="rep.回执编号"><dt>复核回执</dt><dd class="code-link">{{ rep.回执编号 }}</dd></template>
            <template v-if="rep.复核结论"><dt>复核结论</dt><dd class="strong fault-bearing">{{ rep.复核结论 }}</dd></template>
          </dl>

          <details v-if="rep.签收快照" class="snapshot-details" data-testid="repair-signoff-snapshot">
            <summary>回查该维修签收时使用的研判与模型结论（快照）</summary>
            <div class="snapshot-grid">
              <div>
                <h5>签收时研判</h5>
                <p>结论：{{ rep.签收快照.研判快照?.最终结论 || '—' }}</p>
                <p>编号：{{ rep.签收快照.研判快照?.研判编号 || '—' }}（当时状态 {{ rep.签收快照.研判当时状态 || '—' }}）</p>
              </div>
              <div>
                <h5>签收时模型判断</h5>
                <p>结论：{{ rep.签收快照.模型预测快照?.预测故障 || '—' }}</p>
                <p>置信度：{{ rep.签收快照.模型预测快照?.置信度值 || '—' }} · {{ rep.签收快照.模型预测快照?.模型版本 || '' }}</p>
              </div>
            </div>
            <pre class="snapshot-json">{{ JSON.stringify(rep.签收快照, null, 2) }}</pre>
          </details>

          <div class="card-actions">
            <button
              v-if="['草稿', '待确认', '复查中'].includes(String(rep.status))"
              type="button"
              class="btn primary"
              :data-testid="`signoff-${rep.id}`"
              :disabled="busy === `signoff-${rep.id}`"
              @click="signoff(rep)"
            >{{ rep.status === '复查中' ? '继续提交签收' : '提交维修签收' }}</button>
            <button
              v-if="['草稿', '待确认', '复查中'].includes(String(rep.status))"
              type="button"
              class="btn ghost"
              :data-testid="`close-repair-${rep.id}`"
              :disabled="busy === `close-${rep.id}`"
              @click="closeRepair(rep)"
            >撤回该维修记录</button>
          </div>
        </div>
      </section>

      <!-- 工具领用 -->
      <section class="panel" data-testid="tool-issues-panel">
        <h3>⑤ 工具领用与领取依据回查</h3>
        <div class="table-scroll">
          <table class="data-table" data-testid="tool-issues-table">
            <thead>
              <tr>
                <th>领用编号</th><th>工具 / 类别</th><th>领用人 / 时间</th><th>领用依据</th><th>状态</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="issue in chain.tool_issues" :key="issue.id" :data-testid="`tool-issue-${issue.id}`" :data-status="issue.status">
                <td>{{ issue.领用编号 }}</td>
                <td>{{ issue.工具名称 }}<br /><span class="muted">{{ issue.工具类别 }} · {{ issue.领用数量 }}</span></td>
                <td>{{ issue.领用人 }}<br /><span class="muted">{{ issue.领用时间 }}</span></td>
                <td class="basis-cell">
                  {{ issue.领用依据 }}
                  <details class="snapshot-details">
                    <summary>查看依据快照（研判结论 + 模型证据）</summary>
                    <pre class="snapshot-json">{{ JSON.stringify(issue.依据快照 || {}, null, 2) }}</pre>
                  </details>
                  <div v-if="issue.撤销信息" class="revoke-box">
                    已撤销：{{ issue.撤销信息.撤销人 }} · {{ issue.撤销信息.撤销时间 }}<br />
                    <span class="muted">{{ issue.撤销信息.撤销原因 }}</span>
                  </div>
                </td>
                <td><span class="status-badge" :class="badgeClass(String(issue.status))">{{ issue.status }}</span></td>
                <td class="row-actions">
                  <button
                    v-if="issue.status === '已领用'"
                    type="button"
                    class="btn danger small"
                    :data-testid="`revoke-issue-${issue.id}`"
                    :disabled="busy === `revoke-${issue.id}`"
                    @click="revokeIssue(issue)"
                  >撤销领用</button>
                  <span v-else class="muted">依据保留可查</span>
                </td>
              </tr>
              <tr v-if="!chain.tool_issues.length"><td colspan="6" class="empty-state">该诊断链没有工具领用记录（这是分流 A 可直接签收进入复查的条件）。</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 回执 -->
      <section class="panel" data-testid="receipts-panel">
        <h3>⑥ 维修签收的撤回复核回执</h3>
        <div v-for="rcpt in chain.receipts" :key="rcpt.id" class="receipt-card" :data-testid="`receipt-card-${rcpt.id}`" :data-status="rcpt.status">
          <div class="card-head">
            <span class="entity-code receipt-code">回执 {{ rcpt.回执编号 }}</span>
            <span class="status-badge" :class="badgeClass(String(rcpt.status))">{{ rcpt.status }}</span>
          </div>
          <div class="receipt-grid">
            <dl class="kv">
              <dt>关联研判</dt><dd>{{ rcpt.研判编号 }}（原结论：<strong>{{ rcpt.原研判结论 }}</strong>）</dd>
              <dt>关联预测</dt><dd>{{ rcpt.预测编号 }}（模型判断：<strong class="fault-bearing">{{ rcpt.原模型判断 }}</strong>）</dd>
              <dt>关联维修</dt><dd>{{ rcpt.维修记录编号 }}<template v-if="rcpt.原始签收维修编号">（原受理 {{ rcpt.原始签收维修编号 }}）</template></dd>
              <dt>当时签收处置</dt><dd>{{ rcpt.签收处置 }}</dd>
              <dt>签收人 / 时间</dt><dd>{{ rcpt.签收人 }} · {{ rcpt.签收时间 }}</dd>
            </dl>
            <div class="receipt-evidence">
              <h5>关联原预测证据（{{ evidenceList(rcpt).length }} 项）</h5>
              <ul class="evidence-list">
                <li v-for="(e, i) in evidenceList(rcpt)" :key="i">{{ e.特征 }}：{{ e.数值 }} —— {{ e.判断 }}</li>
              </ul>
              <details class="snapshot-details">
                <summary>查看回执完整快照</summary>
                <pre class="snapshot-json">{{ JSON.stringify(rcpt, null, 2) }}</pre>
              </details>
            </div>
          </div>

          <div v-if="rcpt.status === '待复核'" class="receipt-form" data-testid="receipt-form">
            <label>复核结论
              <input v-model="receiptConclusions[rcpt.id]" :data-testid="`receipt-conclusion-${rcpt.id}`" :placeholder="rcpt.原模型判断 || '填写复核结论'" />
            </label>
            <label>复核意见
              <input v-model="receiptOpinions[rcpt.id]" :data-testid="`receipt-opinion-${rcpt.id}`" placeholder="核对证据后的复核意见（可留空使用默认意见）" />
            </label>
            <button
              type="button"
              class="btn primary"
              :data-testid="`complete-receipt-${rcpt.id}`"
              :disabled="busy === `complete-${rcpt.id}`"
              @click="completeReceipt(rcpt)"
            >{{ busy === `complete-${rcpt.id}` ? '复核闭环中…' : '完成撤回复核（维修确认生效）' }}</button>
          </div>
          <div v-else class="receipt-done" data-testid="receipt-done">
            ✅ 复核完成：<strong class="fault-bearing">{{ rcpt.复核结论 }}</strong>
            <span class="muted">（{{ rcpt.复核人 }} · {{ rcpt.复核时间 }}）{{ rcpt.复核意见 }}</span>
          </div>
        </div>
        <p v-if="!chain.receipts.length" class="muted">撤回后提交维修签收才会生成回执；可按上方分流研判的动作触发。</p>
      </section>

      <!-- 分流 B 向导 -->
      <section class="panel wizard-panel" data-testid="round-wizard">
        <h3>⑦ 分流 B 闭环向导：撤销领用 → 补一轮复核 → 新维修确认</h3>
        <ol class="wizard-steps">
          <li :class="{ done: chain.tool_issues.some(t => t.status === '已撤销') }">1. 撤销凭撤回研判的专用工具领用</li>
          <li :class="{ done: Boolean(latestRound) }">2. 发起并确认补一轮研判（领取新结论）</li>
          <li :class="{ done: chain.repairs.some(r => r.status === '已确认' && String(r.记录编号).includes('R2')) }">3. 登记新维修并提交签收（生成闭环回执）</li>
        </ol>
        <div class="wizard-form">
          <label>新一轮研判编号
            <input v-model="roundCode" data-testid="round-code" placeholder="REVI-...-R2" />
          </label>
          <label>复核结论
            <input v-model="roundConclusion" data-testid="round-conclusion" />
          </label>
          <label class="wide">研判意见
            <input v-model="roundOpinion" data-testid="round-opinion" />
          </label>
        </div>
        <div class="card-actions">
          <button type="button" class="btn primary" data-testid="create-round" :disabled="busy === 'create-round'" @click="createRound">
            {{ busy === 'create-round' ? '提交中…' : '登记并确认补一轮研判' }}
          </button>
          <button type="button" class="btn primary" data-testid="create-new-repair" :disabled="!latestRound || busy === 'create-new-repair'" @click="createNewRepair">
            {{ busy === 'create-new-repair' ? '签收中…' : '登记新维修并提交签收（领取新研判）' }}
          </button>
        </div>
        <p class="muted wizard-note">
          向导只操作当前诊断链：新维修关联最新一轮「已确认」研判；原维修应撤回关闭，
          同一故障完成撤回复核后不会出现两份互相冲突的维修确认。
        </p>
      </section>

      <!-- 事件留痕 -->
      <section class="panel" data-testid="events-panel">
        <h3>⑧ 联动事件留痕（诊断审计）</h3>
        <ol class="event-list">
          <li v-for="ev in chain.events" :key="ev.id" :data-testid="`event-${ev.id}`">
            <time>{{ ev.诊断时间 }}</time>
            <span class="event-tag" :class="`event-${ev.event}`">{{ ev.event }}</span>
            <span class="event-summary">{{ ev.诊断摘要 }}</span>
          </li>
          <li v-if="!chain.events.length" class="muted">暂无联动事件。</li>
        </ol>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { createEntry, runAction } from '@/api/backend-service'
import { linkageGet, linkagePost, type LinkageOutcome } from '@/api/linkage-service'

type Row = Record<string, any>

type ChainSummary = {
  chain_key: string
  prediction_code: string
  model_fault: string
  confidence: string
  device: string
  review_count: number
  withdrawn: boolean
  repair_count: number
  issue_count: number
  active_issue_count: number
  receipt_count: number
  gate_code?: string
  gate_state?: string
}

type Chain = {
  chain_key: string
  prediction: Row
  prediction_snapshot: Row | null
  reviews: Row[]
  repairs: Row[]
  tool_issues: Row[]
  receipts: Row[]
  events: Row[]
  gate: Row | null
}

const chains = ref<ChainSummary[]>([])
const selectedKey = ref('')
const chain = ref<Chain | null>(null)
const loading = ref(false)
const loadError = ref('')
const notice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
const busy = ref('')
const receiptConclusions = ref<Record<number, string>>({})
const receiptOpinions = ref<Record<number, string>>({})
const roundCode = ref('')
const roundConclusion = ref('')
const roundOpinion = ref('')

const OPEN_STATUSES = ['草稿', '待确认', '复查中']

const openRepair = computed<Row | null>(() => {
  if (!chain.value) return null
  return chain.value.repairs.find((r) => OPEN_STATUSES.includes(String(r.status))) ?? null
})

const latestRound = computed<Row | null>(() => {
  const confirmed = (chain.value?.reviews ?? []).filter((r) => String(r.status) === '已确认')
  return confirmed.length ? confirmed[confirmed.length - 1] : null
})

function badgeClass(status: string): string {
  const map: Record<string, string> = {
    已确认: 'b-ok',
    复核完成: 'b-ok',
    待确认: 'b-info',
    复查中: 'b-info',
    待复核: 'b-warn',
    已领用: 'b-warn',
    待领用: 'b-muted',
    草稿: 'b-muted',
    已撤回: 'b-danger',
    已撤销: 'b-muted',
    已作废: 'b-danger',
  }
  return `status-badge ${map[status] ?? 'b-muted'}`
}

function evidenceList(row: Row | null | undefined): Row[] {
  const evidence = row?.证据
  return Array.isArray(evidence) ? evidence : []
}

function issueByCode(code: string): Row {
  return (chain.value?.tool_issues ?? []).find((t) => String(t.领用编号) === code) ?? {}
}

function nowText(): string {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

function suggestRoundCode(data: Chain): string {
  const withdrawn = data.reviews.find((r) => String(r.status) === '已撤回')
  const withdrawnCode = String(withdrawn?.研判编号 || '')
  const base = (withdrawnCode || `REVI-${data.chain_key.replace(/^PRED-/, '')}`).replace(/-R\d+$/, '')
  let next = data.reviews.length + 1
  for (const r of data.reviews) {
    const match = String(r.研判编号).match(/-R(\d+)$/)
    if (match) next = Math.max(next, Number(match[1]) + 1)
  }
  const withdrawnMatch = withdrawnCode.match(/-R(\d+)$/)
  if (withdrawnMatch) next = Number(withdrawnMatch[1]) + 1
  return `${base}-R${next}`
}

function roundNumberFor(data: Chain): number {
  return Number(suggestRoundCode(data).match(/-R(\d+)$/)?.[1] ?? data.reviews.length + 1)
}

async function loadChains(): Promise<void> {
  const data = await linkageGet<{ items: ChainSummary[]; total: number }>('/chains')
  chains.value = data.items
  if (!selectedKey.value && data.items.length) {
    selectedKey.value = data.items[0].chain_key
  }
}

async function loadChain(): Promise<void> {
  if (!selectedKey.value) {
    chain.value = null
    return
  }
  const data = await linkageGet<Chain>(`/chains/${encodeURIComponent(selectedKey.value)}`)
  chain.value = data
  for (const rcpt of data.receipts.filter((r) => String(r.status) === '待复核')) {
    if (receiptConclusions.value[rcpt.id] === undefined) {
      receiptConclusions.value[rcpt.id] = String(rcpt.原模型判断 ?? '')
    }
    if (receiptOpinions.value[rcpt.id] === undefined) receiptOpinions.value[rcpt.id] = ''
  }
  if (!roundCode.value) roundCode.value = suggestRoundCode(data)
  if (!roundConclusion.value) roundConclusion.value = String(data.prediction.预测故障 ?? '')
  if (!roundOpinion.value) {
    roundOpinion.value = '撤回误结后复核模型原始证据，确认按模型判断完成补一轮研判。'
  }
}

async function reloadAll(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    await loadChains()
    await loadChain()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '联动链路读取失败'
  } finally {
    loading.value = false
  }
}

function selectChain(key: string): void {
  selectedKey.value = key
  notice.value = null
  roundCode.value = ''
  roundConclusion.value = ''
  roundOpinion.value = ''
  void loadChain().catch((error: unknown) => {
    loadError.value = error instanceof Error ? error.message : '链路读取失败'
  })
}

async function withBusy(key: string, task: () => Promise<string>): Promise<void> {
  busy.value = key
  loadError.value = ''
  try {
    const message = await task()
    notice.value = { kind: 'ok', text: message }
    await reloadAll()
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '联动操作失败' }
  } finally {
    busy.value = ''
  }
}

function withdrawReview(review: Row): void {
  void withBusy(`withdraw-${review.id}`, async () => {
    const res = await linkagePost<LinkageOutcome>(`/reviews/${review.id}/withdraw`, {
      operator: '研判主管 沈括',
      reason: `工作台撤回误结研判 ${review.研判编号}：签发结论「${review.最终结论}」与模型原始判断不一致，触发维修签收联动`,
    })
    return res.message
  })
}

function signoff(repair: Row): void {
  void withBusy(`signoff-${repair.id}`, async () => {
    const res = await linkagePost<LinkageOutcome>(`/repairs/${repair.id}/signoff`, {
      operator: repair.负责人 || '值班维修员',
      remark: '值班员返回维修详情继续提交原签收',
    })
    if (!res.ok) throw new Error(res.message)
    return res.message
  })
}

function revokeIssue(issue: Row): void {
  if (!issue || !issue.id) return
  void withBusy(`revoke-${issue.id}`, async () => {
    const res = await linkagePost<LinkageOutcome>(`/tool-issues/${issue.id}/revoke`, {
      operator: issue.领用人 || '值班员',
      reason: '关联研判已撤回，专用工具领用依据失效，撤销领用并退回库房；领取记录与依据保留回查',
    })
    if (!res.ok) throw new Error(res.message)
    return res.message
  })
}

function completeReceipt(receipt: Row): void {
  void withBusy(`complete-${receipt.id}`, async () => {
    const res = await linkagePost<LinkageOutcome>(`/receipts/${receipt.id}/complete`, {
      reviewer: '研判主管 沈括',
      conclusion: receiptConclusions.value[receipt.id]?.trim() || receipt.原模型判断,
      opinion: receiptOpinions.value[receipt.id]?.trim() || '',
    })
    if (!res.ok) throw new Error(res.message)
    return res.message
  })
}

function closeRepair(repair: Row): void {
  void withBusy(`close-${repair.id}`, async () => {
    const res = await runAction('repair_log', Number(repair.id), '撤回记录')
    if (!res.ok) throw new Error(res.message)
    return res.message
  })
}

function createRound(): void {
  void withBusy('create-round', async () => {
    const data = chain.value
    if (!data) throw new Error('链路未加载')
    const code = roundCode.value.trim() || suggestRoundCode(data)
    const res = await linkagePost<Row>('/review-rounds', {
      values: {
        研判编号: code,
        原预测项: `${data.prediction.预测编号} ${data.prediction.预测故障}`,
        研判意见: roundOpinion.value.trim() || '补一轮复核研判',
        最终结论: roundConclusion.value.trim() || data.prediction.预测故障,
        负责人: '研判主管 沈括',
        预测编号: data.chain_key,
        prediction_id: data.prediction.id,
        status: '待确认',
        round: roundNumberFor({ ...data, reviews: [...data.reviews] }),
      },
    })
    if (!res.ok) throw new Error(String(res.message))
    const confirm = await runAction('review', Number(res.review.id), '研判确认')
    if (!confirm.ok) throw new Error(confirm.message)
    roundCode.value = ''
    return `补一轮研判 ${code} 已登记并确认（结论：${roundConclusion.value || data.prediction.预测故障}），现在可以登记新维修并签收`
  })
}

function createNewRepair(): void {
  void withBusy('create-new-repair', async () => {
    const data = chain.value
    const round = latestRound.value
    if (!data || !round) throw new Error('请先完成补一轮研判')
    const suffix = data.chain_key.replace(/^PRED-/, '').replace(/[^A-Za-z0-9-]/g, '')
    const code = `REPA-${suffix}-R2`
    const created = await createEntry('repair_log', {
      记录编号: code,
      故障类型: String(round.最终结论 ?? data.prediction.预测故障),
      报修时间: nowText(),
      处置状态: `按补复核结论「${round.最终结论}」执行检修处置（撤回复核联动向导登记）`,
      负责人: '值班维修员 赵闯',
      附注: `撤销原领用并完成第 ${round.round || 2} 轮研判 ${round.研判编号} 后的新维修确认`,
      预测编号: data.chain_key,
      prediction_id: String(data.prediction.id),
      研判编号: String(round.研判编号),
      review_id: String(round.id),
    })
    if (!created.ok || !created.entry) throw new Error(created.message)
    const signed = await runAction('repair_log', Number(created.entry.id), '维修确认')
    if (!signed.ok) throw new Error(signed.message)
    return signed.message
  })
}

onMounted(reloadAll)
</script>

<style scoped>
.linkage-page { display: flex; flex-direction: column; gap: 14px; }
.story-banner {
  display: flex; flex-direction: column; gap: 6px;
  background: #fff8ec; border: 1px solid #e6c98f; border-left: 5px solid #ab6e29;
  border-radius: 10px; padding: 12px 16px; font-size: 13px; line-height: 1.7; color: #5b4318;
}
.story-banner code { background: #f3e7cf; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.notice { border-radius: 8px; padding: 10px 14px; font-size: 13px; margin: 0; }
.notice.ok { background: #e8f5ec; border: 1px solid #9bd3ac; color: #166534; }
.notice.err { background: #fdecec; border: 1px solid #f1b0b0; color: #b42318; }
.chain-tabs { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
.chain-tab {
  text-align: left; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px;
  padding: 10px 12px; cursor: pointer; display: flex; flex-direction: column; gap: 6px; font: inherit;
}
.chain-tab.active { border-color: #175849; box-shadow: 0 0 0 2px rgb(23 88 73 / 18%); }
.chain-code { font-family: 'IBM Plex Mono', monospace; font-size: 12px; color: #50665e; }
.chain-fault { font-size: 14px; font-weight: 700; color: #192e27; }
.chain-badges { display: flex; flex-wrap: wrap; gap: 4px; }
.chain-detail { display: flex; flex-direction: column; gap: 14px; }
.panel { background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 12px; padding: 16px; }
.panel h3 { margin: 0 0 12px; font-size: 16px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.panel h4 { margin: 14px 0 8px; font-size: 13px; color: #344e40; }
.panel-tag { font-size: 11px; font-weight: 400; color: #50665e; background: #e6ede7; border-radius: 999px; padding: 2px 10px; }
.duo-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 14px; align-items: start; }
.kv { display: grid; grid-template-columns: 96px 1fr; gap: 6px 10px; margin: 0; font-size: 13px; }
.kv dt { color: #50665e; font-size: 12px; }
.kv dd { margin: 0; line-height: 1.6; word-break: break-word; }
.strong { font-weight: 700; }
.fault-bearing { color: #b45309; }
.conclusion-withdrawn { text-decoration: line-through; text-decoration-color: #b42318; text-decoration-thickness: 2px; color: #b42318; }
.mini-scroll { max-height: 260px; }
.mini-table th, .mini-table td { font-size: 12px; padding: 6px 8px; }
.entity-card { border: 1px solid #e2e8e4; border-radius: 10px; padding: 12px; margin-bottom: 10px; background: #fbfdfc; }
.entity-card:last-child { margin-bottom: 0; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
.entity-code { font-family: 'IBM Plex Mono', monospace; font-size: 13px; font-weight: 700; color: #163e32; display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.round-tag { font-style: normal; font-size: 11px; background: #dce9cc; color: #163e32; border-radius: 999px; padding: 1px 8px; }
.status-badge { display: inline-block; font-size: 11px; line-height: 1.6; padding: 1px 10px; border-radius: 999px; white-space: nowrap; border: 1px solid transparent; }
.b-ok { background: #e8f5ec; color: #166534; border-color: #9bd3ac; }
.b-warn { background: #fff4e0; color: #92580a; border-color: #e6c98f; }
.b-danger { background: #fdecec; color: #b42318; border-color: #f1b0b0; }
.b-info { background: #e8f0fe; color: #1f4fb0; border-color: #b6ccf5; }
.b-muted { background: #eef1ef; color: #50665e; border-color: #d3dbd6; }
.withdraw-box, .revoke-box { margin-top: 10px; background: #fdf6ec; border: 1px dashed #e0b96f; border-radius: 8px; padding: 8px 10px; font-size: 12.5px; line-height: 1.7; }
.revoke-box { background: #f4f6f5; border-color: #c3cfc8; margin-top: 6px; }
.snapshot-details { margin-top: 8px; font-size: 12px; }
.snapshot-details summary { cursor: pointer; color: #175849; }
.snapshot-json { background: #1e293b; color: #d7e3dc; border-radius: 8px; padding: 10px; font-size: 11.5px; line-height: 1.5; overflow-x: auto; max-height: 320px; overflow-y: auto; margin: 8px 0 0; }
.btn.danger { background: #b42318; border-color: #b42318; color: #fff; }
.btn.small { min-height: 32px; padding: 3px 10px; font-size: 12px; }
.gate-panel { border-left: 6px solid #94a3b8; }
.gate-ALLOW_ORIGINAL_SIGNOFF, .gate-A_SIGNOFF_INTO_REREVIEW { border-left-color: #175849; background: #f6faf7; }
.gate-NEED_REVOKE_COLLECTION, .gate-B_REVOKE_ISSUE_FIRST { border-left-color: #b45309; background: #fffaf1; }
.gate-NEED_NEW_REVIEW_ROUND, .gate-B_WAIT_NEW_ROUND { border-left-color: #1f4fb0; background: #f5f8ff; }
.gate-REREVIEW_PENDING { border-left-color: #92580a; background: #fffaf1; }
.gate-WITHDRAWN_REVIEW_NOT_CLAIMABLE, .gate-C_NEW_CLAIM_DENIED { border-left-color: #b42318; background: #fdf5f5; }
.gate-message { font-size: 13.5px; line-height: 1.8; margin: 0 0 12px; }
.gate-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.gate-hint { font-size: 13px; color: #50665e; line-height: 1.7; }
.card-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.code-link { font-family: 'IBM Plex Mono', monospace; color: #175849; font-weight: 700; }
.basis-cell { min-width: 220px; font-size: 12.5px; line-height: 1.6; }
.receipt-card { border: 1px solid #cdd9d2; border-radius: 12px; padding: 14px; margin-bottom: 12px; background: linear-gradient(180deg, #fbfdfc, #f4f8f5); }
.receipt-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
.receipt-evidence h5 { margin: 0 0 6px; font-size: 13px; color: #344e40; }
.evidence-list { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.8; color: #33443c; }
.receipt-form { display: grid; grid-template-columns: 1fr 1fr auto; gap: 10px; align-items: end; margin-top: 12px; }
.receipt-form label, .wizard-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; }
.receipt-form input, .wizard-form input { font: inherit; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; min-width: 0; }
.receipt-done { margin-top: 10px; font-size: 13px; line-height: 1.8; }
.wizard-steps { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 14px; padding: 0; list-style: none; }
.wizard-steps li { flex: 1; min-width: 220px; font-size: 12.5px; background: #eef1ef; border-radius: 8px; padding: 8px 10px; color: #50665e; }
.wizard-steps li.done { background: #e8f5ec; color: #166534; font-weight: 700; }
.wizard-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-bottom: 12px; }
.wizard-form label.wide { grid-column: 1 / -1; }
.wizard-note { font-size: 12px; margin: 10px 0 0; }
.event-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.event-list li { display: grid; grid-template-columns: 150px 170px 1fr; gap: 10px; font-size: 12.5px; line-height: 1.6; border-bottom: 1px solid #f0f2f5; padding-bottom: 8px; }
.event-list time { font-family: 'IBM Plex Mono', monospace; color: #50665e; }
.event-tag { justify-self: start; font-size: 11px; background: #e6ede7; color: #344e40; border-radius: 4px; padding: 1px 8px; height: fit-content; font-family: 'IBM Plex Mono', monospace; }
.event-REVIEW_WITHDRAW, .event-SIGNOFF_BLOCKED, .event-TOOL_REVOKED { background: #fdecec; color: #b42318; }
.event-RECEIPT_ISSUED, .event-REREVIEW_COMPLETED, .event-REREVIEW_RECEIPT_CLOSED { background: #e8f5ec; color: #166534; }
.event-summary { color: #33443c; }
.muted { color: #50665e; }
@media (max-width: 720px) {
  .receipt-form { grid-template-columns: 1fr; }
  .event-list li { grid-template-columns: 1fr; gap: 2px; }
  .duo-grid { grid-template-columns: 1fr; }
}
</style>
