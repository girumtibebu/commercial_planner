<template>
  <!-- after winning: change requests are budget revisions; contingency first, then the approval rule -->
  <div v-if="summary.won" class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-outline-gray-2 bg-surface-base px-4 py-2 text-sm">
    <template v-if="isRevision">
      <span class="font-medium text-ink-gray-9">Change request V{{ version.version_no }}</span>
      <span class="cp-chip" :class="statusTone">{{ statusLabel }}</span>
      <span v-if="version.contingency_used" class="text-ink-gray-6">{{ fmt.money(version.contingency_used) }} drawn from contingency</span>
      <span v-if="increase" class="text-ink-gray-6">Cost {{ fmt.signed(increase) }} vs the current estimate</span>
      <ul v-if="reasons.length && version.revision_status === 'Needs approval'" class="w-full list-disc pl-5 text-ink-amber-8">
        <li v-for="reason in reasons" :key="reason">{{ reason }}</li>
      </ul>
      <span v-if="version.reject_reason && status === 'Draft'" class="w-full text-ink-red-7">Rejected: {{ version.reject_reason }}</span>
      <div class="ml-auto flex flex-wrap gap-2">
        <Button v-if="status === 'Draft' && version.can_edit" size="sm" @click="grid?.addCategory()">
          <template #prefix><span class="lucide-plus size-3.5" /></template>
          Client line
        </Button>
        <Button v-if="status === 'Draft' && version.can_edit" size="sm" variant="solid" :loading="busy" @click="run('submitRevision', 'Change request submitted')">
          Submit change
        </Button>
        <template v-if="version.can_approve">
          <Button size="sm" variant="solid" :loading="busy" @click="run('approveRevision', 'Change request approved')">Approve</Button>
          <Button size="sm" theme="red" :loading="busy" @click="reject">Reject</Button>
        </template>
        <Button v-if="status === 'Approved' && toAdd.length && ws.plan.can_write" size="sm" variant="solid" :loading="busy" @click="addToOrder">
          Add {{ toAdd.length }} line{{ toAdd.length > 1 ? 's' : '' }} to {{ ws.plan.sales_order }}
        </Button>
      </div>
    </template>
    <template v-else>
      <span class="text-ink-gray-7">Urgent request or scope change?</span>
      <span v-if="summary.contingency" class="text-ink-gray-6">
        Contingency left {{ fmt.money(summary.contingency_left) }} of {{ fmt.money(summary.contingency) }}
      </span>
      <Button class="ml-auto" size="sm" :disabled="!ws.plan.can_write" @click="openCreate(summary.estimate_version)">
        <template #prefix><span class="lucide-git-pull-request size-3.5" /></template>
        New change request
      </Button>
    </template>
  </div>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import { Button, toast } from 'frappe-ui'

const props = defineProps({ summary: Object, version: Object, grid: Object })
const { ws, fmt, openCreate, revisionAction } = inject('cp')
const busy = ref(false)

const isRevision = computed(() => Boolean(props.version?.is_revision))
const status = computed(() => props.version?.revision_status || 'Draft')
const statusLabel = computed(() => ({ Draft: 'Draft', 'Needs approval': 'Waiting for approval', Approved: 'Approved' })[status.value] || status.value)
const statusTone = computed(() => ({
  Draft: 'bg-surface-gray-2 text-ink-gray-7',
  'Needs approval': 'bg-surface-amber-2 text-ink-amber-8',
  Approved: 'bg-surface-green-2 text-ink-green-8',
})[status.value])
const reasons = computed(() => {
  try {
    return JSON.parse(props.version?.approval_reasons || '[]')
  } catch {
    return []
  }
})
const increase = computed(() => {
  const estimate = ws.value.versions.find((v) => v.name === props.summary.estimate_version)
  return estimate && estimate.name !== props.version.name ? (props.version.total_cost || 0) - (estimate.total_cost || 0) : 0
})

/** Client lines added in this change request, priced, not yet on any order: what "Add to order" sends. */
const toAdd = computed(() => {
  return ws.value.rows.filter((row) => {
    const values = row.values?.[props.version.name]
    return row.row_type === 'Category' && !row.parent_key && values && values.after_agreement && !values.added_to_order && !values.variation_order && values.rate > 0
  })
})

async function run(action, message, ...args) {
  busy.value = true
  const result = await revisionAction(action, props.version.name, ...args)
  busy.value = false
  if (result) toast.success(result.status ? `${message}: ${result.status}` : message)
}

function reject() {
  const reason = window.prompt('Why is this change request rejected?')
  if (reason) run('rejectRevision', 'Change request sent back', reason)
}

async function addToOrder() {
  const names = toAdd.value.map((row) => row.description).join(', ')
  if (!window.confirm(`Add ${names} to ${ws.value.plan.sales_order}? The order keeps its name; ERPNext records the change in its history.`)) return
  busy.value = true
  const result = await revisionAction('addToSalesOrder', props.version.name, toAdd.value.map((row) => row.row_key))
  busy.value = false
  if (result) toast.success(`Added to ${result.sales_order}`)
}
</script>
