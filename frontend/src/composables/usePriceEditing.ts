import { computed, inject } from 'vue'
import type { SessionUser } from '@/types'

/** Viewing prices alone never grants editing rights. */
export function usePriceEditing() {
	const user = inject<SessionUser>('$user')
	return computed(() =>
		Boolean(user?.data?.is_moderator && user.data.can_view_prices)
	)
}
