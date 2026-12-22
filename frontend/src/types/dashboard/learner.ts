export type LearnerOverview = {
	doctype: 'LMS Course' | 'LMS Batch'
	name: string
	title: string
	enrollment: string
	username: string | null
	member_name: string
	enrolled_on: string
	progress: number
	courses: { course: string; title: string; progress: number }[]
}
