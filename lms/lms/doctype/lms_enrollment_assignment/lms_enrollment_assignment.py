"""A single, administrator-approved placement. No roster or user directory access."""

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from lms.lms.doctype.lms_batch.lms_batch import is_enrollment_open
from lms.lms.locking import locked_get_all
from lms.lms.permissions import LEARNING_ADMIN_ROLES, TEACHING_ROLES

ASSIGNMENT = "LMS Enrollment Assignment"


def _deny():
	frappe.throw(_("This enrollment assignment is not available."), frappe.PermissionError)


def _check_scope(operator: str, learner: str, batch: str, *, lock: bool = True) -> list[str]:
	"""Lock all implied grants during approval and placement. Previews never authorize writes."""
	if operator == learner or {operator, learner} & set(frappe.STANDARD_USERS):
		_deny()
	for user in sorted((operator, learner)):
		if not frappe.db.get_value("User", user, "enabled", for_update=lock):
			_deny()
	roles = set(frappe.get_roles(learner))
	if "LMS Student" not in roles or roles.intersection(LEARNING_ADMIN_ROLES + TEACHING_ROLES):
		_deny()
	row = frappe.db.get_value(
		"LMS Batch",
		batch,
		["published", "paid_batch", "start_date", "allow_late_enrollment", "last_enrollment_date"],
		as_dict=True,
		for_update=lock,
	)
	if not row or not row.published or row.paid_batch or not is_enrollment_open(row):
		_deny()
	filters = {"parent": batch, "parenttype": "LMS Batch"}
	children = (
		locked_get_all("Batch Course", filters, ["course"])
		if lock
		else frappe.get_all("Batch Course", filters=filters, fields=["course"])
	)
	courses = sorted(child.course for child in children)
	if not courses or len(courses) != len(set(courses)):
		_deny()
	for course in courses:
		item = frappe.db.get_value(
			"LMS Course",
			course,
			["published", "paid_course", "paid_certificate", "upcoming"],
			as_dict=True,
			for_update=lock,
		)
		if not item or not item.published or item.paid_course or item.paid_certificate or item.upcoming:
			_deny()
	return courses


class LMSEnrollmentAssignment(Document):
	def validate(self):
		frappe.only_for("System Manager")
		previous = self.get_doc_before_save()
		if self.is_new():
			self.enabled = 0
			self.approved_by = self.used_by = self.used_on = None
			self.approved_courses = json.dumps(_check_scope(self.operator, self.learner, self.batch))
			return
		if not previous or previous.used_on:
			_deny()
		for key in ("operator", "learner", "batch", "approved_courses", "approved_by", "used_on", "used_by"):
			if self.get(key) != previous.get(key):
				_deny()
		# Revocation remains possible if the batch or an account has since changed.
		if self.enabled:
			if self.operator == frappe.session.user:
				_deny()
			if _check_scope(self.operator, self.learner, self.batch) != json.loads(self.approved_courses):
				_deny()
			self.approved_by = frappe.session.user


def _active_assignment(assignment: str, *, lock: bool) -> tuple[frappe._dict, list[str]]:
	if not isinstance(assignment, str) or not assignment or len(assignment) > 140:
		_deny()
	row = frappe.db.get_value(
		ASSIGNMENT,
		assignment,
		["operator", "learner", "batch", "approved_courses", "enabled", "approved_by", "used_on"],
		as_dict=True,
		for_update=lock,
	)
	if not row or row.operator != frappe.session.user or not row.enabled or not row.approved_by or row.used_on:
		_deny()
	courses = _check_scope(row.operator, row.learner, row.batch, lock=lock)
	if courses != json.loads(row.approved_courses):
		_deny()
	return row, courses


@frappe.whitelist(methods=["GET"])
def preview_placement(assignment: str) -> dict:
	"""Only the name and username of the assigned learner and titles of approved items."""
	row, courses = _active_assignment(assignment, lock=False)
	learner = frappe.db.get_value("User", row.learner, ["full_name", "username"], as_dict=True)
	return {
		"learner": learner.full_name,
		"username": learner.username,
		"batch": frappe.db.get_value("LMS Batch", row.batch, "title"),
		"courses": frappe.get_all(
			"LMS Course", filters={"name": ["in", courses]}, pluck="title", order_by="name"
		),
	}


@frappe.whitelist(methods=["POST"])
def place_learner(assignment: str) -> None:
	"""The server fixes every target. Consume the assignment in the same transaction."""
	row, courses = _active_assignment(assignment, lock=True)
	frappe.db.savepoint("place_learner")
	try:
		enrollment = frappe.new_doc("LMS Batch Enrollment", batch=row.batch, member=row.learner)
		from lms.lms.doctype.lms_batch_enrollment.lms_batch_enrollment import _PLACEMENT

		enrollment.flags.placement = _PLACEMENT
		enrollment.flags.approved_courses = courses
		# nosemgrep: lms-unjustified-ignore-permissions - one locked assignment, no caller-supplied targets
		enrollment.insert(ignore_permissions=True)
		frappe.db.set_value(
			ASSIGNMENT, assignment, {"enabled": 0, "used_on": now_datetime(), "used_by": row.operator}
		)
	except Exception:
		frappe.db.rollback(save_point="place_learner")
		raise
	else:
		frappe.db.release_savepoint("place_learner")
