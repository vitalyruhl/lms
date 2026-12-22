# Copyright (c) 2026, Frappe and Contributors
# See license.txt

from io import BytesIO
from zipfile import ZipFile

import frappe
import frappe.client

from lms.lms.api import add_students_to_batch, save_role
from lms.lms.dashboard.batch import (
	export_batch_analytics,
	get_batch_analytics_preview,
	get_batch_analytics_report,
	get_batch_student_detail,
	get_batch_students,
)
from lms.lms.dashboard.course import (
	export_course_analytics,
	get_course_analytics_preview,
	get_course_analytics_report,
	get_course_student_detail,
	get_course_students,
)
from lms.lms.permissions import PRICE_VIEWER
from lms.lms.test_helpers import BaseTestUtils


class TestRosterPrices(BaseTestUtils):
	def _user(self, label, *roles):
		return self._create_user(
			f"learner-{frappe.generate_hash()}@example.com", label, "Example", list(roles) or ["LMS Student"]
		).name

	def test_viewing_prices_is_separate_from_access_to_students(self):
		from lms.install import ensure_price_viewer

		ensure_price_viewer()
		author = self._user("Author", "Course Creator")
		student = self._user("Learner")
		other = self._user("Other", "Course Creator", PRICE_VIEWER)
		moderator = self._user("Moderator", "Moderator")
		course = self._create_course(frappe.generate_hash(), author).name
		batch = self._create_batch(course, author, frappe.generate_hash(), evaluator=None).name
		batch_row = self._create_batch_enrollment(student, batch).name
		course_row = frappe.db.get_value("LMS Enrollment", {"course": course, "member": student})
		for kind, name, enrollment, row in (
			("LMS Course", course, "LMS Enrollment", course_row),
			("LMS Batch", batch, "LMS Batch Enrollment", batch_row),
		):
			payment = frappe.get_doc(
				{
					"doctype": "LMS Payment",
					"member": student,
					"billing_name": "Learner",
					"payment_for_document_type": kind,
					"payment_for_document": name,
					"amount": 37.25,
					"currency": "EUR",
				}
			).insert(ignore_mandatory=True)
			frappe.db.set_value(enrollment, row, "payment", payment.name)

		def check(user, visible):
			frappe.set_user(user)
			for data in (
				get_course_students(course)["rows"][0],
				get_batch_students(batch)["rows"][0],
				get_course_student_detail(course, course_row),
				get_batch_student_detail(batch, batch_row),
			):
				if visible:
					self.assertEqual(
						(data["amount"], data["currency"], data["payment_status"]), (37.25, "EUR", "Pending")
					)
				else:
					self.assertTrue({"payment_status", "amount", "currency", "payment"}.isdisjoint(data))
			for preview in (get_course_analytics_preview(course), get_batch_analytics_preview(batch)):
				header, first = preview["sheets"][1]["rows"][:2]
				self.assertEqual(len(header), len(first))
				for label in ("Payment status", "Amount", "Currency"):
					self.assertEqual(label in header, visible)
				self.assertEqual("EUR" in first, visible)
			for export, target in ((export_course_analytics, course), (export_batch_analytics, batch)):
				export(target)
				with ZipFile(BytesIO(frappe.response.filecontent)) as book:
					sheet = book.read("xl/worksheets/sheet2.xml")
					self.assertEqual(b"Payment status" in sheet, visible)
					self.assertEqual(b"37.25" in sheet, visible)

		check(author, False)
		before = frappe.db.count("LMS Payment")
		with self.assertRaises(frappe.PermissionError):
			add_students_to_batch(batch, [other], payment_details={"amount": 100, "currency": "EUR"})
		self.assertEqual(frappe.db.count("LMS Payment"), before)
		self.assertFalse(frappe.db.exists("LMS Batch Enrollment", {"batch": batch, "member": other}))
		for report in (get_course_analytics_report(course), get_batch_analytics_report(batch)):
			self.assertNotIn("37.25", str(report))
		with self.assertRaises(frappe.PermissionError):
			save_role(author, PRICE_VIEWER, 1)
		self.assertNotIn(PRICE_VIEWER, frappe.get_roles(author))
		frappe.set_user(other)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.get("LMS Payment", payment.name)
		for roster, target in ((get_course_students, course), (get_batch_students, batch)):
			with self.assertRaises(frappe.PermissionError):
				roster(target)
		frappe.set_user("Administrator")
		evaluator = self._user("Evaluator", "Batch Evaluator", PRICE_VIEWER)
		frappe.set_user(evaluator)
		with self.assertRaises(frappe.PermissionError):
			get_batch_students(batch)
		self.assertFalse(frappe.client.get("LMS Batch Enrollment", batch_row).get("payment"))
		check(moderator, True)
		for role in ("Moderator", "System Manager"):
			frappe.set_user("Administrator")
			mixed = self._user("Teacher", role, "Course Creator")
			check(mixed, False)
			# Depending on the framework role, User.save may discard unauthorized
			# role changes before the app hook runs. Check persisted state either way.
			try:
				frappe.get_doc("User", mixed).add_roles(PRICE_VIEWER)
			except frappe.PermissionError:
				pass
			self.assertFalse(frappe.db.exists("Has Role", {"parent": mixed, "role": PRICE_VIEWER}))
			self.assertNotIn(PRICE_VIEWER, frappe.get_roles(mixed))
			with self.assertRaises(frappe.PermissionError):
				frappe.client.get("LMS Payment", payment.name)
			self.assertFalse(frappe.get_list("LMS Payment", filters={"name": payment.name}))
			for doctype, name in (("LMS Enrollment", course_row), ("LMS Batch Enrollment", batch_row)):
				self.assertFalse(frappe.client.get(doctype, name).get("payment"))
			frappe.set_user("Administrator")
			frappe.get_doc("User", mixed).add_roles(PRICE_VIEWER)
			check(mixed, True)
			self.assertEqual(frappe.client.get("LMS Payment", payment.name)["amount"], 37.25)
		frappe.set_user("Administrator")
		frappe.get_doc("User", author).add_roles(PRICE_VIEWER)
		check(author, True)
		frappe.set_user("Administrator")
		frappe.get_doc("User", author).remove_roles(PRICE_VIEWER)
		check(author, False)

	def test_prices_require_a_separate_grant_even_on_unassigned_public_cards(self):
		from lms.install import ensure_price_viewer
		from lms.lms.bulk_enrollment import get_target_summary
		from lms.lms.utils import build_course_details, get_batch_details, get_order_summary

		ensure_price_viewer()
		self.instructor = self._user("Author", "Course Creator")
		self.moderator = self._user("Moderator", "Moderator")
		self.course = self._create_course(frappe.generate_hash(), self.instructor).name
		self.batch = self._create_batch(self.course, self.instructor, frappe.generate_hash(), evaluator=None).name
		other = self._user("Other teacher", "Course Creator")
		student = self._user("Buyer")
		frappe.db.set_value(
			"LMS Course", self.course, {"published": 1, "paid_course": 1, "course_price": 100, "currency": "INR"}
		)
		frappe.db.set_value(
			"LMS Batch", self.batch, {"published": 1, "paid_batch": 1, "amount": 100, "currency": "INR"}
		)
		if "payments" in frappe.get_installed_apps():
			course = frappe.get_doc("LMS Course", self.course)
			course.append("prices", {"country": "India", "price_type": "Fixed", "amount": 50, "currency": "INR"})
			course.save()

		def check(user, visible, staff):
			frappe.set_user(user)
			for kind, name, field, card in (
				("LMS Course", self.course, "course_price", build_course_details(self.course)),
				("LMS Batch", self.batch, "amount", get_batch_details(self.batch)),
			):
				self.assertTrue(card)
				self.assertEqual(card.get(field), 100 if visible else None)
				self.assertEqual(card.get("currency"), "INR" if visible else None)
				if not visible:
					self.assertNotIn("price", card)
				if staff:
					doc = frappe.client.get(kind, name)
					self.assertEqual(doc.get(field) or None, 100 if visible else None)
					self.assertEqual(doc.get("currency") or None, "INR" if visible else None)
					self.assertEqual("amount" in get_target_summary(kind, name), visible)
					if not visible:
						self.assertFalse(doc.get("prices"))
			if not visible:
				with self.assertRaises(frappe.PermissionError):
					get_order_summary("LMS Course", self.course)

		check(student, True, False)
		frappe.set_user("Guest")
		from lms.lms.utils import get_course_card_details

		card = frappe.db.get_value(
			"LMS Course", self.course, ["name", "published", "paid_course", "course_price", "currency"], as_dict=True
		)
		self.assertTrue(get_course_card_details([card])[0].price)
		check(other, False, False)
		check(self.moderator, True, True)
		check(self.instructor, False, True)
		if "payments" in frappe.get_installed_apps():
			saved = frappe.client.set_value("LMS Course", self.course, "short_introduction", "Updated")
			self.assertFalse(saved.get("course_price"))
			self.assertFalse(saved.get("currency"))
			self.assertEqual(
				frappe.db.get_value("LMS Course", self.course, ["course_price", "currency"]), (100, "INR")
			)
			self.assertEqual(frappe.db.get_value("LMS Price", {"parent": self.course}, "amount"), 50)
			saved = frappe.client.set_value("LMS Batch", self.batch, "description", "Updated description")
			self.assertFalse(saved.get("amount"))
			self.assertFalse(saved.get("currency"))
			self.assertEqual(frappe.db.get_value("LMS Batch", self.batch, ["amount", "currency"]), (100, "INR"))
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("LMS Course", self.course, "course_price", 101)
		self.assertEqual(frappe.db.get_value("LMS Course", self.course, "course_price"), 100)
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.instructor).add_roles(PRICE_VIEWER)
		check(self.instructor, True, True)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("LMS Batch", self.batch, "amount", 101)
		self.assertEqual(frappe.db.get_value("LMS Batch", self.batch, "amount"), 100)
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.instructor).remove_roles(PRICE_VIEWER)
		check(self.instructor, False, True)
