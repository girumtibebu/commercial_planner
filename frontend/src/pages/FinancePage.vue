<template>
  <PageFrame subtitle="The job's money in one place: bill the client, pay suppliers, record expenses. The planner drafts; finance submits in ERPNext.">
    <template #actions>
      <Button :loading="loading" @click="refresh">
        <template #prefix><span class="lucide-refresh-cw size-3.5" /></template>
        Refresh
      </Button>
    </template>

    <div v-if="loadError" class="rounded-lg border border-outline-red-3 bg-surface-red-2 p-3 text-sm text-ink-red-8">{{ loadError }}</div>

    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <div class="cp-stat">
        <span class="cp-stat-label">Billed</span>
        <span class="cp-stat-value">{{ fmt.money(summary.billed) }}</span>
        <span class="cp-stat-sub">{{ billedShare }}</span>
      </div>
      <div class="cp-stat">
        <span class="cp-stat-label">Collected</span>
        <span class="cp-stat-value">{{ fmt.money(summary.collected) }}</span>
        <span class="cp-stat-sub">Paid by the client</span>
      </div>
      <div class="cp-stat">
        <span class="cp-stat-label">Spent</span>
        <span class="cp-stat-value">{{ fmt.money(summary.spent) }}</span>
        <span class="cp-stat-sub">Invoices, expenses, timesheets</span>
      </div>
      <div class="cp-stat">
        <span class="cp-stat-label">Actual margin</span>
        <span class="cp-stat-value" :class="tone(summary.actual_margin)">{{ fmt.money(summary.actual_margin) }}</span>
        <span class="cp-stat-sub">{{ summary.actual_margin_pct == null ? 'Billed − spent' : `${fmt.percent(summary.actual_margin_pct)} · planned ${fmt.percent(summary.margin)}` }}</span>
      </div>
    </div>

    <!-- client billing -->
    <span class="cp-section-title -mb-1">Client billing</span>
    <div class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base">
      <table class="w-full min-w-[640px] border-collapse text-sm tabular-nums">
        <thead>
          <tr class="border-b border-outline-gray-2 bg-surface-gray-1 text-ink-gray-6">
            <th class="px-3 py-2 text-left font-normal">Sales Order</th>
            <th class="px-3 py-2 text-left font-normal">Status</th>
            <th class="px-3 py-2 text-right font-normal">Amount</th>
            <th class="px-3 py-2 text-right font-normal">Billed</th>
            <th class="px-3 py-2 text-right font-normal"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!data?.billing.orders.length"><td colspan="5" class="px-3 py-3 text-ink-gray-5">No Sales Order yet.</td></tr>
          <tr v-for="order in data?.billing.orders || []" :key="order.name" class="border-b border-outline-gray-1 last:border-0">
            <td class="px-3 py-2"><a class="underline" :href="deskPath('Sales Order', order.name)" target="_blank">{{ order.name }}</a></td>
            <td class="px-3 py-2">{{ order.docstatus === 1 ? order.status : 'Draft' }}</td>
            <td class="px-3 py-2 text-right">{{ fmt.money(order.base_net_total) }}</td>
            <td class="px-3 py-2 text-right">{{ fmt.percent(order.per_billed || 0) }}</td>
            <td class="px-3 py-2 text-right">
              <Button size="sm" :disabled="!open(order) || order.per_billed >= 100 || busy" @click="draft(() => api.draftSalesInvoice(planName, order.name), 'Sales Invoice')">
                Draft invoice
              </Button>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="data?.billing.invoices.length" class="flex flex-wrap gap-2 border-t border-outline-gray-1 px-3 py-2 text-xs">
        <a v-for="inv in data.billing.invoices" :key="inv.name" class="cp-chip" :class="docTone(inv)" :href="deskPath('Sales Invoice', inv.name)" target="_blank">
          {{ inv.name }} · {{ inv.docstatus === 0 ? 'Draft' : inv.status }} · {{ fmt.money(inv.amount) }}
        </a>
      </div>
    </div>

    <!-- suppliers -->
    <span class="cp-section-title -mb-1">Suppliers</span>
    <div class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base">
      <table class="w-full min-w-[820px] border-collapse text-sm tabular-nums">
        <thead>
          <tr class="border-b border-outline-gray-2 bg-surface-gray-1 text-ink-gray-6">
            <th class="px-3 py-2 text-left font-normal">Purchase Order</th>
            <th class="px-3 py-2 text-left font-normal">Supplier</th>
            <th class="px-3 py-2 text-right font-normal">Amount</th>
            <th class="px-3 py-2 text-right font-normal">Invoiced</th>
            <th class="px-3 py-2 text-right font-normal">Paid</th>
            <th class="px-3 py-2 text-right font-normal">Advance</th>
            <th class="px-3 py-2 text-right font-normal"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!data?.purchasing.length"><td colspan="7" class="px-3 py-3 text-ink-gray-5">No Purchase Orders yet. Order from the Sourcing tab.</td></tr>
          <template v-for="po in data?.purchasing || []" :key="po.name">
            <tr class="border-b border-outline-gray-1">
              <td class="px-3 py-2">
                <a class="underline" :href="deskPath('Purchase Order', po.name)" target="_blank">{{ po.name }}</a>
                <span class="ml-2 text-xs text-ink-gray-5">{{ po.docstatus === 1 ? po.status : 'Draft' }}</span>
              </td>
              <td class="px-3 py-2">{{ po.supplier }}</td>
              <td class="px-3 py-2 text-right">{{ fmt.money(po.grand_total) }}</td>
              <td class="px-3 py-2 text-right">{{ fmt.money(po.invoiced) }}</td>
              <td class="px-3 py-2 text-right">{{ fmt.money(po.paid) }}</td>
              <td class="px-3 py-2 text-right">{{ fmt.money(po.advance_paid) }}</td>
              <td class="whitespace-nowrap px-3 py-2 text-right">
                <Button size="sm" class="mr-1" :disabled="!open(po) || po.per_billed >= 100 || busy" @click="draft(() => api.draftPurchaseInvoice(planName, po.name), 'Purchase Invoice')">
                  Draft invoice
                </Button>
                <Button size="sm" :disabled="!open(po) || busy" @click="draft(() => api.draftAdvance(planName, po.name), 'Payment Entry')">Advance</Button>
              </td>
            </tr>
            <tr v-if="po.invoices.length || po.payments.length" class="border-b border-outline-gray-1">
              <td colspan="7" class="px-3 pb-2">
                <div class="flex flex-wrap gap-2 text-xs">
                  <a v-for="inv in po.invoices" :key="inv.name" class="cp-chip" :class="docTone(inv)" :href="deskPath('Purchase Invoice', inv.name)" target="_blank">
                    {{ inv.name }} · {{ inv.docstatus === 0 ? 'Draft' : inv.status }} · {{ fmt.money(inv.grand_total) }}
                  </a>
                  <a v-for="pay in po.payments" :key="pay.name" class="cp-chip" :class="docTone(pay)" :href="deskPath('Payment Entry', pay.name)" target="_blank">
                    {{ pay.name }} · {{ pay.docstatus === 0 ? 'Draft' : 'Paid' }} · {{ fmt.money(pay.paid_amount) }}
                  </a>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <!-- line expenses -->
    <span class="cp-section-title -mb-1">Expenses on lines</span>
    <div class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base">
      <table class="w-full min-w-[560px] border-collapse text-sm tabular-nums">
        <thead>
          <tr class="border-b border-outline-gray-2 bg-surface-gray-1 text-ink-gray-6">
            <th class="px-3 py-2 text-left font-normal">Line</th>
            <th class="px-3 py-2 text-left font-normal">For</th>
            <th class="px-3 py-2 text-right font-normal">Amount</th>
            <th class="px-3 py-2 text-left font-normal">Journal Entry</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!data?.expenses.length">
            <td colspan="4" class="px-3 py-3 text-ink-gray-5">None yet. On the Cost plan, open a cost line's ⋯ menu and choose Record expense.</td>
          </tr>
          <tr v-for="exp in data?.expenses || []" :key="exp.name" class="border-b border-outline-gray-1 last:border-0">
            <td class="px-3 py-2">{{ lineName(exp.row_key) }}</td>
            <td class="px-3 py-2">{{ exp.description }}</td>
            <td class="px-3 py-2 text-right">{{ fmt.money(exp.amount) }}</td>
            <td class="px-3 py-2">
              <a class="cp-chip" :class="docTone(exp)" :href="deskPath('Journal Entry', exp.journal_entry)" target="_blank">
                {{ exp.journal_entry }} · {{ exp.docstatus === 0 ? 'Draft' : 'Submitted' }}
              </a>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </PageFrame>
</template>

<script setup>
import { computed, inject, onMounted, ref } from 'vue'
import { Button, toast } from 'frappe-ui'
import PageFrame from '../components/PageFrame.vue'
import { api } from '../api'
import { readError } from '../useWorkspace'

const { ws, planName, fmt, deskPath, load } = inject('cp')
const data = ref(null)
const loading = ref(false)
const busy = ref(false)
const loadError = ref(null)

const summary = computed(() => ws.value?.summary || {})
const billedShare = computed(() => {
  const price = summary.value.selling
  return price && summary.value.billed != null ? `${fmt.value.percent((summary.value.billed / price) * 100)} of the client price` : 'From Sales Invoices'
})
const tone = (value) => (value == null ? 'text-ink-gray-5' : value < 0 ? '!text-ink-red-6' : value > 0 ? '!text-ink-green-8' : '')
const docTone = (doc) => (doc.docstatus === 0 ? 'bg-surface-amber-2 text-ink-amber-8' : 'bg-surface-gray-2 text-ink-gray-7')
/** Submitted and still running: closed, completed or cancelled orders take no new invoices or advances. */
const open = (order) => order.docstatus === 1 && !['Closed', 'Completed', 'Cancelled'].includes(order.status)
const lineName = (key) => ws.value?.rows.find((row) => row.row_key === key)?.description || key

async function refresh() {
  loading.value = true
  try {
    data.value = await api.getFinance(planName)
    loadError.value = null
  } catch (err) {
    loadError.value = readError(err)
  } finally {
    loading.value = false
  }
}

/** Draft an ERPNext document, open it in Desk for finance to check and submit, and show it here. */
async function draft(action, doctype) {
  busy.value = true
  try {
    const name = await action()
    toast.success(`${doctype} ${name} drafted`)
    window.open(deskPath(doctype, name), '_blank')
    await Promise.all([refresh(), load()])
  } catch (err) {
    toast.error(readError(err))
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>
