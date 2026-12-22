import { mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { describe, expect, it } from 'vitest'
import { usePriceEditing } from '@/composables/usePriceEditing'
import { missingCourseFields } from '@/utils/courseForm'
import { missingBatchFields } from '@/utils/batchForm'
import type { LMSCourse } from '@/types/lms/LMSCourse'
import type { LMSBatch } from '@/types/lms/LMSBatch'

describe('price editing', () => {
	it.each([
		[false, false, false],
		[false, true, false],
		[true, false, false],
		[true, true, true],
	])('moderator %s with price access %s can edit: %s', (moderator, prices, expected) => {
		const editor = defineComponent({
			setup() {
				const canPrice = usePriceEditing()
				return () => (canPrice.value ? 'editable' : 'locked')
			},
		})
		const data = { is_moderator: moderator, can_view_prices: prices }
		const wrapper = mount(editor, { global: { provide: { $user: { data } } } })
		expect(wrapper.text()).toBe(expected ? 'editable' : 'locked')
		wrapper.unmount()
	})

	it.each([true, false])('only validates visible prices (%s) and keeps other checks', (validatePrice) => {
		const course = missingCourseFields({
			doc: { paid_course: 1 } as LMSCourse,
			instructors: [],
			validatePrice,
		})
		const batch = missingBatchFields({
			doc: { paid_batch: 1 } as LMSBatch,
			instructors: [],
			validatePrice,
		})
		expect(course.some(({ key }) => key === 'price')).toBe(validatePrice)
		expect(batch.some(({ key }) => key === 'currency')).toBe(validatePrice)
		expect(batch.some(({ key }) => key === 'amount')).toBe(validatePrice)
		for (const result of [course, batch]) {
			expect(result.some(({ key }) => key === 'title')).toBe(true)
		}
	})
})
