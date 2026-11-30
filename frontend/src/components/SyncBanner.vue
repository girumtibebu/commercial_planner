<template>
  <div v-if="notices.length && !dismissed" class="border-b border-outline-amber-3 bg-surface-amber-2 px-4 py-2 text-sm text-ink-amber-8">
    <div v-for="notice in notices" :key="notice.key" class="flex flex-wrap items-center gap-2 py-0.5">
      <span>{{ notice.text }}</span>
      <Button
        v-if="notice.action && editable"
        size="sm"
        variant="solid"
        :label="notice.action"
        @click="$emit(notice.event)"
      />
    </div>
    <div v-if="status && !status.in_sync" class="flex flex-wrap items-center gap-2 py-0.5">
      <Button size="sm" variant="ghost" :label="expanded ? 'Hide differences' : 'Show differences'" @click="expanded = !expanded" />
      <Button size="sm" variant="ghost" label="Dismiss" title="Hide this notice until the differences change" @click="dismissedKey = changeKey" />
    </div>
    <ul v-if="expanded && status && !status.in_sync" class="ml-4 list-disc py-1 text-xs text-ink-amber-8">
      <li v-for="item in status.new_items" :key="`new-${item.name}`">New on {{ source }}: {{ item.label }} × {{ item.qty }}</li>
      <li v-for="item in status.removed_items" :key="`removed-${item.name}`">Removed from {{ source }}: {{ item.label }}</li>
      <li v-for="change in status.changes" :key="`changed-${change.row_key}`">Changed on {{ source }}: {{ describe(change) }}</li>
    </ul>
    <div v-if="!editable && needsNewVersion" class="flex flex-wrap items-center gap-2 py-0.5">
      <span class="text-xs text-ink-amber-6">This version is read-only, so it was left as it is.</span>
      <Button size="sm" variant="solid" label="Create a new version with these changes" @click="$emit('newversion')" />
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { Button } from 'frappe-ui'

const props = defineProps({ status: Object, editable: Boolean, source: String, fmt: Object, synced: Boolean })
defineEmits(['add', 'refresh', 'newversion', 'sync'])
const expanded = ref(false)
// Dismissed until the differences change: the key is the status itself, so a new change shows the notice again.
const dismissedKey = ref('')
const changeKey = computed(() => JSON.stringify(props.status ?? null))
const dismissed = computed(() => dismissedKey.value === changeKey.value)

const LABELS = { qty: 'qty', uom: 'unit', selling: 'selling' }

function describe(change) {
  const parts = Object.keys(LABELS)
    .filter((key) => change[key])
    .map((key) => {
      const [from, to] = change[key]
      const show = key === 'selling' ? props.fmt.number : (value) => value || '—'
      return `${LABELS[key]} ${show(from)} → ${show(to)}`
    })
  return `${change.label}: ${parts.join(', ')}`
}

const needsNewVersion = computed(() => Boolean(props.status?.new_items.length || props.status?.changes.length))

const notices = computed(() => {
  const status = props.status
  if (!status || status.in_sync) return []
  if (props.synced) {
    // a draft Quotation's changes wait here until the planner takes them
    const parts = []
    if (status.new_items.length) parts.push(`${status.new_items.length} new: ${status.new_items.map((item) => item.label).join(', ')}`)
    if (status.removed_items.length) parts.push(`${status.removed_items.length} removed: ${status.removed_items.map((item) => item.label).join(', ')}`)
    if (status.changes.length) parts.push(status.changes.map(describe).join(' · '))
    return [{ key: 'sync', text: `${props.source} changed: ${parts.join('; ')}.`, action: 'Sync now', event: 'sync' }]
  }
  const list = []
  const added = status.new_items
  if (added.length) {
    list.push({
      key: 'new',
      text: `${added.length} new item${added.length > 1 ? 's' : ''} on ${props.source} not in the plan: ${added
        .map((item) => item.label)
        .join(', ')}.`,
      action: `Add ${added.length > 1 ? 'them' : 'it'} to the plan`,
      event: 'add',
    })
  }
  if (status.changes.length) {
    list.push({
      key: 'changes',
      text: `${props.source} changed — ${status.changes.map(describe).join(' · ')}.`,
      action: `Refresh from ${props.source || 'document'}`,
      event: 'refresh',
    })
  }
  if (status.removed_items.length) {
    list.push({
      key: 'removed',
      text: `No longer on ${props.source}: ${status.removed_items.map((item) => item.label).join(', ')}. Sync removes them from the plan.`,
    })
  }
  return list
})
</script>
