"""A single enrollment, never a site-wide learner lookup."""

import frappe
from frappe import _

from lms.lms.dashboard.batch import (
	_batch_dashboard_context,
	_batch_student_row,
	_batch_students_query,
	_course_progress_by_member,
)
from lms.lms.dashboard.common import _learner_overview
from lms.lms.dashboard.course import (
	_check_dashboard_access,
	_course_lesson_names,
	_course_students_query,
	_student_row,
)


@frappe.whitelist(methods=["GET"])
def get_learner_overview(doctype: str, name: str, enrollment: str) -> dict:
	"""Enrollment evidence and progress in one dashboard. No contact or billing data."""
	if not isinstance(enrollment, str) or not enrollment:
		frappe.throw(_("Pass the enrollment name as text."), frappe.ValidationError)
	if doctype == "LMS Course":
		_check_dashboard_access(name)
		lessons = _course_lesson_names(name)
		query, fields, table = _course_students_query(name, lessons, None, None)
	elif doctype == "LMS Batch":
		context = _batch_dashboard_context(name)
		query, fields, table = _batch_students_query(context, None, None)
	else:
		frappe.throw(_("Unknown enrollment type."), frappe.ValidationError)
	rows = query.select(*fields).where(table.name == enrollment).run(as_dict=True)
	if not rows:
		frappe.throw(_("Enrollment not found."), frappe.DoesNotExistError)
	row = rows[0]
	if doctype == "LMS Course":
		student = _student_row(row, len(lessons))
	else:
		student = _batch_student_row(row, context, _course_progress_by_member(context, [row.member]))
	return _learner_overview(doctype, name, student)
