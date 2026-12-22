import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { call } from 'frappe-ui'
import EnrollmentAssignment from '@/pages/EnrollmentAssignment.vue'

vi.mock('frappe-ui', () => ({
	Button: { template: '<button><slot /></button>' },
	call: vi.fn(),
}))

const show = () => mount(EnrollmentAssignment, {
	props: { assignment: 'row1' },
	global: { mocks: { __: (text: string) => text } },
})
const ok = () => Response.json({
	message: { learner: 'Sample learner', batch: 'Group A', courses: ['One'] },
})

afterEach(() => {
	vi.unstubAllGlobals()
	vi.clearAllMocks()
})

describe('enrollment confirmation', () => {
	it('previews without a write and submits the assignment only once', async () => {
		vi.stubGlobal('fetch', vi.fn().mockResolvedValue(ok()))
		const page = show()
		await flushPromises()
		expect(page.text()).toContain('Sample learner')
		expect(call).not.toHaveBeenCalled()
		const button = page.get('button')
		await Promise.all([button.trigger('click'), button.trigger('click')])
		await flushPromises()
		expect(call).toHaveBeenCalledTimes(1)
		expect(call).toHaveBeenCalledWith(expect.stringMatching(/\.place_learner$/), {
			assignment: 'row1',
		})
		expect(page.find('button').exists()).toBe(false)
		page.unmount()
	})

	it('discards the previous learner when the next assignment is denied', async () => {
		vi.stubGlobal('fetch', vi.fn()
			.mockResolvedValueOnce(ok())
			.mockResolvedValueOnce(new Response(null, { status: 403 })))
		const page = show()
		await flushPromises()
		expect(page.text()).toContain('Sample learner')
		await page.setProps({ assignment: 'row2' })
		await flushPromises()
		expect(page.text()).not.toContain('Sample learner')
		expect(page.find('button').exists()).toBe(false)
		expect(page.find('[role="alert"]').exists()).toBe(true)
		expect(call).not.toHaveBeenCalled()
		page.unmount()
	})
})
