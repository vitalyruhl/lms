<template>
	<main class="mx-auto w-full max-w-xl px-5 py-10">
		<h1 class="mb-6 text-2xl font-semibold text-ink-gray-9">
			{{ __('Confirm enrollment') }}
		</h1>
		<p v-if="done" role="status">{{ __('Enrollment confirmed.') }}</p>
		<p v-else-if="failed" role="alert">
			{{ __('This enrollment assignment is no longer available. Contact your administrator.') }}
		</p>
		<section v-else-if="preview" class="space-y-5">
			<div class="space-y-4 rounded-lg border border-outline-gray-2 p-5">
				<div>
					<h2 class="mb-1 text-sm text-ink-gray-6">{{ __('Learner') }}</h2>
					<p class="font-medium">{{ preview.learner }}</p>
					<p v-if="preview.username" class="text-sm text-ink-gray-6">{{ preview.username }}</p>
				</div>
				<div>
					<h2 class="mb-1 text-sm text-ink-gray-6">{{ __('Batch') }}</h2>
					<p class="font-medium">{{ preview.batch }}</p>
				</div>
				<div>
					<h2 class="mb-1 text-sm text-ink-gray-6">{{ __('Included courses') }}</h2>
					<ul class="list-disc space-y-1 ps-5">
						<li v-for="(course, index) in preview.courses" :key="index">{{ course }}</li>
					</ul>
				</div>
			</div>
			<p class="text-sm text-ink-gray-7">
				{{ __('This adds the learner to the batch and its courses. Existing course progress is kept.') }}
			</p>
			<Button variant="solid" :loading="loading" :disabled="loading" @click="confirm">
				{{ __('Enroll learner') }}
			</Button>
		</section>
		<p v-else role="status">{{ __('Loading enrollment…') }}</p>
	</main>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { Button, call } from 'frappe-ui'

type Preview = {
	learner: string
	username: string | null
	batch: string
	courses: string[]
}

const service = 'lms.lms.doctype.lms_enrollment_assignment.lms_enrollment_assignment'
const props = defineProps<{ assignment: string }>()
const preview = ref<Preview | null>(null)
const done = ref(false)
const failed = ref(false)
const loading = ref(false)
let generation = 0

watch(
	() => props.assignment,
	async (assignment, _, onCleanup) => {
		const current = ++generation
		const controller = new AbortController()
		onCleanup(() => controller.abort())
		preview.value = null
		failed.value = done.value = loading.value = false
		try {
			const params = new URLSearchParams({ assignment })
			const response = await fetch('/api/method/' + service + '.preview_placement?' + params, {
				cache: 'no-store',
				credentials: 'same-origin',
				signal: controller.signal,
			})
			if (!response.ok) throw new Error()
			const { message } = await response.json()
			if (!message) throw new Error()
			if (generation === current) preview.value = message
		} catch {
			if (generation === current) failed.value = true
		}
	},
	{ immediate: true }
)

async function confirm() {
	if (loading.value || !preview.value || failed.value || done.value) return
	const current = generation
	loading.value = true
	try {
		await call(service + '.place_learner', { assignment: props.assignment })
		if (current === generation) done.value = true
	} catch {
		if (current === generation) failed.value = true
	} finally {
		if (current === generation) loading.value = false
	}
}
</script>
