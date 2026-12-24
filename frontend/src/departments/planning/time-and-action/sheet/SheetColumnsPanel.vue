<template>
	<Button label="Columns" icon="pi pi-sliders-h" size="small" severity="secondary" outlined aria-haspopup="dialog" @click="popover.toggle($event)" />
	<Popover ref="popover" class="ta-columns-popover">
		<div class="ta-columns" role="dialog" aria-label="Sheet columns">
			<InputText v-model="query" size="small" placeholder="Find a column" aria-label="Find a column" />
			<ol class="ta-columns__list">
				<li
					v-for="column in shownColumns"
					:key="column.key"
					:data-column="column.key"
					:draggable="!column.locked"
					:class="{ 'is-drop-target': dropTarget === column.key && dragKey !== column.key }"
					@dragstart="dragKey = column.key"
					@dragover.prevent="dropTarget = column.key"
					@drop.prevent="drop(column.key)"
					@dragend="dragKey = dropTarget = ''"
				>
					<i class="pi pi-bars ta-columns__handle" aria-hidden="true" />
					<Checkbox :model-value="isColumnVisible(column, layout)" binary :disabled="column.locked" :input-id="`ta-column-${column.key}`" @update:model-value="emit('visible', column.key, $event)" />
					<label :for="`ta-column-${column.key}`">{{ columnTitle(column) }}</label>
					<Button
						:icon="isFrozen(column) ? 'pi pi-lock' : 'pi pi-lock-open'"
						text rounded size="small"
						:disabled="column.locked"
						:severity="isFrozen(column) ? 'primary' : 'secondary'"
						:aria-label="`${isFrozen(column) ? 'Unfreeze' : 'Freeze'} ${columnTitle(column)}`"
						:aria-pressed="isFrozen(column)"
						@click="emit('frozen', column.key, !isFrozen(column))"
					/>
				</li>
			</ol>
		</div>
	</Popover>
</template>

<script setup>
import Button from "primevue/button"
import Checkbox from "primevue/checkbox"
import InputText from "primevue/inputtext"
import Popover from "primevue/popover"
import { computed, ref } from "vue"

import { isColumnFrozen, isColumnVisible, orderedColumns } from "./sheetLayout.js"

/** Column chooser: show or hide, freeze, and drag to reorder every sheet column except the locked ones. */
const props = defineProps({
	columns: { type: Array, required: true },
	layout: { type: Object, required: true },
})
const emit = defineEmits(["visible", "frozen", "move"])
const popover = ref(null)
const query = ref("")
const dragKey = ref("")
const dropTarget = ref("")

const columnTitle = (column) => (column.group ? `${column.group} · ${column.label}` : column.label)
const isFrozen = (column) => isColumnFrozen(column, props.layout)
const shownColumns = computed(() => {
	const text = query.value.trim().toLowerCase()
	const all = orderedColumns(props.columns, props.layout)
	return text ? all.filter((column) => columnTitle(column).toLowerCase().includes(text)) : all
})

function drop(targetKey) {
	if (dragKey.value && dragKey.value !== targetKey) emit("move", dragKey.value, targetKey)
	dragKey.value = ""
	dropTarget.value = ""
}
</script>

<style>
.ta-columns { display: grid; gap: 8px; width: min(400px, 86vw); }
.ta-columns__list { display: grid; gap: 1px; max-height: 55vh; margin: 0; padding: 0; overflow: auto; list-style: none; }
.ta-columns__list li { display: grid; grid-template-columns: 16px 20px 1fr auto; align-items: center; gap: 8px; padding: 2px 4px; border-radius: var(--erp-radius-md); font-size: var(--erp-font-size-body); cursor: grab; }
.ta-columns__list li:hover { background: var(--erp-surface-hover); }
.ta-columns__list li.is-drop-target { box-shadow: inset 0 2px 0 var(--erp-accent); }
.ta-columns__list label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
.ta-columns__handle { color: var(--erp-text-subtle); font-size: var(--erp-font-size-table); }
</style>
