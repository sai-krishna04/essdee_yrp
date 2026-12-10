<template>
	<label v-if="field" class="simple-field">
		<span :class="{ required: !field.fixed }">{{ label }}</span>
		<input v-if="field.fixed" class="p-inputtext" :value="field.fixed" readonly :aria-label="label">
		<select v-else class="erp-native-select" :value="modelValue" :aria-label="label" @change="emit('update:modelValue', $event.target.value)">
			<option value="" />
			<option v-for="option in field.options || []" :key="option" :value="option">{{ option }}</option>
		</select>
		<small class="simple-hint">{{ field.fixed ? fixedHint : pickHint }}</small>
	</label>
</template>

<script setup>
/** Major or set colour of a New Entry: read-only when the server fixes it, else a required select. */
defineProps({
	modelValue: { type: String, default: "" },
	label: { type: String, required: true },
	/** `{ fixed }`, `{ options }` or null from `get_entry_fields`. */
	field: { type: Object, default: null },
	fixedHint: { type: String, default: "" },
	pickHint: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue"])
</script>
