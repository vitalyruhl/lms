<template>
	<section
		class="space-y-2 rounded-lg border border-outline-gray-2 p-4 text-sm"
		:aria-label="__('Enrollment')"
	>
		<div class="flex flex-wrap items-center justify-between gap-2">
			<span class="text-ink-gray-6">
				{{ overview.doctype === 'LMS Batch' ? __('Batch') : __('Course') }}
			</span>
			<span class="text-ink-gray-7">
				{{ __('Enrolled since {0}').format(dayjs(overview.enrolled_on).format('D MMM YYYY')) }}
			</span>
		</div>
		<div class="font-medium text-ink-gray-9">{{ overview.title }}</div>
		<div v-if="overview.username" class="break-words text-ink-gray-6">
			{{ __('Username') }} · {{ overview.username }}
		</div>
		<div v-for="course in overview.courses" :key="course.course" class="flex justify-between gap-3">
			<span>{{ course.title }}</span>
			<span class="tabular-nums">{{ course.progress }}%</span>
		</div>
	</section>
</template>

<script setup lang="ts">
import dayjs from 'dayjs'
import type { LearnerOverview } from '@/types/dashboard/learner'

defineProps<{ overview: LearnerOverview }>()
</script>
