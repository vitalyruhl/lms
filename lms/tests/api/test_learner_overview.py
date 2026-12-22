# Copyright (c) 2026, Frappe and Contributors
# See license.txt

import frappe

from lms.lms.dashboard.batch import get_batch_student_detail
from lms.lms.dashboard.course import get_course_student_detail
from lms.lms.test_helpers import BaseTestUtils


class TestLearnerOverview(BaseTestUtils):
	def _user(self, label, *roles):
		return self._create_user(
			f"learner-{frappe.generate_hash()}@example.com", label, "Example", list(roles) or ["LMS Student"]
		).name

	def test_only_the_requested_enrollment_is_visible(self):
		from lms.lms.dashboard.learners import get_learner_overview

		author = self._user("Author", "Course Creator")
		other = self._user("Other", "Course Creator")
		student = self._user("Learner")
		course = self._create_course(frappe.generate_hash(), author).name
		batch = self._create_batch(course, author, frappe.generate_hash(), evaluator=None).name
		batch_row = self._create_batch_enrollment(student, batch).name
		course_row = frappe.db.get_value("LMS Enrollment", {"course": course, "member": student})
		frappe.db.set_value("LMS Enrollment", course_row, "progress", 50)
		for kind, name, enrollment, detail in (
			("LMS Course", course, course_row, get_course_student_detail),
			("LMS Batch", batch, batch_row, get_batch_student_detail),
		):
			for user in (other, student, "Guest"):
				frappe.set_user(user)
				with self.assertRaises(frappe.PermissionError):
					get_learner_overview(kind, name, enrollment)
			frappe.set_user(author)
			overview = get_learner_overview(kind, name, enrollment)
			self.assertEqual(overview, detail(name, enrollment)["overview"])
			self.assertEqual(overview["enrollment"], enrollment)
			self.assertEqual(overview["name"], name)
			self.assertTrue(overview["member_name"])
			self.assertTrue({"email", "payment_status", "currency", "amount", "member"}.isdisjoint(overview))
			with self.assertRaises(frappe.DoesNotExistError):
				get_learner_overview(kind, name, frappe.generate_hash())
		self.assertEqual(overview["courses"][0]["course"], course)
		self.assertEqual(overview["courses"][0]["progress"], 50)
		with self.assertRaises(frappe.ValidationError):
			get_learner_overview("User", student, course_row)
