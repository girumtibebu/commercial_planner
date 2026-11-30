<template>
  <Dialog v-model="open" :options="{ title: 'Record an expense', size: 'md' }">
    <template #body-content>
      <div class="grid gap-3">
        <p class="text-sm text-ink-gray-6">
          For a cost paid outside a Purchase Order (petty cash, per diem, a receipt) on
          <span class="font-medium text-ink-gray-8">{{ row?.description }}</span>.
          This drafts a Journal Entry on the project; finance checks the paying account and submits it. The cost then counts on this line.
        </p>
        <label class="grid gap-1 text-sm">
          <span class="text-ink-gray-6">Amount</span>
          <input v-model="amount" class="cp-input" inputmode="decimal" placeholder="0" />
        </label>
        <label class="grid gap-1 text-sm">
          <span class="text-ink-gray-6">What was it for</span>
          <input v-model="description" class="cp-input" placeholder="Taxi to the venue" />
        </label>
        <label class="grid gap-1 text-sm">
          <span class="text-ink-gray-6">Date</span>
          <input v-model="date" type="date" class="cp-input" />
        </label>
      </div>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button @click="open = false">Cancel</Button>
        <Button variant="solid" :loading="busy" :disabled="!(parseNumber(amount) > 0)" @click="save">Draft Journal Entry</Button>
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { Button, Dialog, toast } from 'frappe-ui'
import { api } from '../api'
import { parseNumber } from '../format'
import { readError } from '../useWorkspace'

const open = defineModel({ type: Boolean })
const props = defineProps({ row: Object, version: String })
const emit = defineEmits(['saved'])

const amount = ref('')
const description = ref('')
const date = ref('')
const busy = ref(false)

watch(open, (value) => {
  if (!value) return
  amount.value = ''
  description.value = ''
  date.value = new Date().toISOString().slice(0, 10)
})

async function save() {
  busy.value = true
  try {
    const entry = await api.recordExpense(props.version, props.row.row_key, parseNumber(amount.value), description.value, date.value)
    toast.success(`${entry} drafted. It counts on the line once finance submits it.`)
    open.value = false
    emit('saved', entry)
  } catch (err) {
    toast.error(readError(err))
  } finally {
    busy.value = false
  }
}
</script>
