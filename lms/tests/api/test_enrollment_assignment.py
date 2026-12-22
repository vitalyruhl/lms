from unittest.mock import patch

import frappe
import frappe.client

from lms.lms.api import search_users_to_enroll
from lms.lms.dashboard.batch import get_batch_students
from lms.lms.doctype.lms_enrollment_assignment.lms_enrollment_assignment import (
	ASSIGNMENT,
	place_learner,
	preview_placement,
)
from lms.lms.test_helpers import BaseTestUtils


class TestEnrollmentAssignment(BaseTestUtils):
	def _user(self, label, *roles):
		return self._create_user(
			f"learner-{frappe.generate_hash()}@example.com", label, "Example", list(roles) or ["LMS Student"]
		).name

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.operator = self._user("Operator")
		self.learner = self._user("Learner")
		self.control = self._user("Control")
		self.author = self._user("Author", "Course Creator")
		self.course = self._create_course(frappe.generate_hash(), self.author).name
		self.batch = self._create_batch(self.course, self.author, frappe.generate_hash(), None).name
		self.assignment = frappe.get_doc(
			{
				"doctype": ASSIGNMENT,
				"operator": self.operator,
				"learner": self.learner,
				"batch": self.batch,
				"enabled": 1,
			}
		).insert()
		self.assertFalse(self.assignment.enabled)

	def approve(self, enabled=True):
		frappe.set_user("Administrator")
		self.assignment.reload()
		self.assignment.enabled = int(enabled)
		self.assignment.save()

	def snapshot(self):
		return (
			frappe.db.get_value(ASSIGNMENT, self.assignment.name, ["enabled", "used_on", "used_by"]),
			frappe.get_all("LMS Enrollment", filters={"course": self.course}, fields=["member", "progress"]),
			frappe.get_all("LMS Batch Enrollment", filters={"batch": self.batch}, pluck="member"),
			frappe.db.count("LMS Payment"),
		)

	def denied(self, user, assignment=None):
		before = self.snapshot()
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			preview_placement(assignment or self.assignment.name)
		with self.assertRaises(frappe.PermissionError):
			place_learner(assignment or self.assignment.name)
		self.assertEqual(self.snapshot(), before)

	def test_one_use_preserves_existing_progress_without_granting_staff_powers(self):
		self.denied(self.operator)
		self.approve()
		row = frappe.new_doc("LMS Enrollment", course=self.course, member=self.learner).insert()
		frappe.db.set_value("LMS Enrollment", row.name, "progress", 25)
		for user in (self.control, self.learner, self.author, "Guest"):
			self.denied(user)
		self.denied(self.operator, frappe.generate_hash())
		roles = set(frappe.get_roles())
		with self.assertRaises(frappe.PermissionError):
			get_batch_students(self.batch)
		with self.assertRaises(frappe.PermissionError):
			search_users_to_enroll("LMS Batch", self.batch, txt="Learner")
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("LMS Course", self.course, "short_introduction", "Not allowed")
		self.assertFalse(frappe.has_permission("LMS Payment", "create"))
		self.assertFalse(frappe.has_permission("Role", "write"))
		self.assertFalse(frappe.has_permission("LMS Enrollment", "delete"))
		self.assertFalse(frappe.has_permission("LMS Batch Enrollment", "delete"))
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value(ASSIGNMENT, self.assignment.name, "learner", self.control)
		before = self.snapshot()
		preview = preview_placement(self.assignment.name)
		self.assertEqual(set(preview), {"learner", "username", "batch", "courses"})
		self.assertEqual(preview["courses"], [frappe.db.get_value("LMS Course", self.course, "title")])
		self.assertEqual(self.snapshot(), before)
		place_learner(self.assignment.name)
		state, courses, learners, payments = self.snapshot()
		self.assertEqual(courses, before[1])
		self.assertEqual(payments, before[3])
		self.assertEqual(learners, [self.learner])
		self.assertEqual((state[0], state[2]), (0, self.operator))
		self.assertTrue(state[1])
		self.assertEqual(set(frappe.get_roles()), roles)
		self.denied(self.operator)

	def test_existing_batch_membership_is_never_replaced(self):
		self.approve()
		existing = self._create_batch_enrollment(self.learner, self.batch)
		before = self.snapshot()
		frappe.set_user(self.operator)
		with self.assertRaises(frappe.ValidationError):
			place_learner(self.assignment.name)
		self.assertTrue(frappe.db.exists("LMS Batch Enrollment", existing.name))
		self.assertEqual(self.snapshot(), before)

	def test_revoked_or_changed_scope_is_denied(self):
		self.approve()
		self.approve(False)
		self.denied(self.operator)
		self.approve()
		for doctype, name, field in (
			("LMS Course", self.course, "paid_course"),
			("LMS Batch", self.batch, "paid_batch"),
		):
			frappe.db.set_value(doctype, name, field, 1)
			self.denied(self.operator)
			frappe.db.set_value(doctype, name, field, 0)
		frappe.set_user("Administrator")
		additional = self._create_course(frappe.generate_hash(), self.author).name
		batch = frappe.get_doc("LMS Batch", self.batch)
		batch.append("courses", {"course": additional})
		batch.save()
		self.denied(self.operator)
		self.assertFalse(frappe.db.exists("LMS Enrollment", {"course": additional, "member": self.learner}))

	def test_learner_and_enrollment_window_are_rechecked(self):
		from frappe.utils import add_days, today

		self.approve()
		frappe.set_user(self.operator)
		preview_placement(self.assignment.name)
		frappe.set_user("Administrator")
		frappe.db.set_value("User", self.learner, "enabled", 0)
		self.denied(self.operator)
		frappe.set_user("Administrator")
		frappe.db.set_value("User", self.learner, "enabled", 1)
		frappe.db.set_value(
			"LMS Batch", self.batch, {"start_date": add_days(today(), -1), "allow_late_enrollment": 0}
		)
		self.denied(self.operator)

	def test_only_an_administrator_can_approve(self):
		for user in (self.operator, self.author, self._user("Moderator", "Moderator")):
			before = self.snapshot()
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError):
				frappe.client.set_value(ASSIGNMENT, self.assignment.name, "enabled", 1)
			self.assertEqual(self.snapshot(), before)

	def test_failure_after_implied_course_insert_rolls_back_both_rows(self):
		self.approve()
		frappe.set_user(self.operator)
		before = self.snapshot()
		with patch(
			"lms.lms.doctype.lms_batch_enrollment.lms_batch_enrollment.LMSBatchEnrollment.after_insert",
			side_effect=frappe.ValidationError,
		), self.assertRaises(frappe.ValidationError):
			place_learner(self.assignment.name)
		self.assertEqual(self.snapshot(), before)
		place_learner(self.assignment.name)
		self.assertEqual(self.snapshot()[2], [self.learner])
		self.assertTrue(frappe.db.exists("LMS Enrollment", {"course": self.course, "member": self.learner}))
