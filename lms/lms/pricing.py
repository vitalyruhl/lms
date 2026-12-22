# Copyright (c) 2026, Frappe and Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, rounded

FIXED = "Fixed"
PRICE_FIELDS = ["country", "price_type", "amount", "currency", "percent_off"]


class FinancialDocument(Document):
	"""Level 3 is private to the document. No role grants it in generic list queries.

	Frappe combines DocPerm rows additively. A static grant to a Moderator would
	also grant access to instructors holding both roles. Decide on the authorized
	document instead, retaining each field's original write checks.
	"""

	def get_permlevel_access(self, permission_type="write"):
		from lms.lms.permissions import can_author_batch, can_author_course, can_view_prices

		levels = super().get_permlevel_access(permission_type)
		if 0 not in levels:
			return levels
		if self.doctype == "LMS Batch Enrollment":
			allowed = can_view_prices() and can_author_batch(self.batch)
		elif self.doctype == "LMS Enrollment":
			allowed = can_view_prices() and can_author_course(self.course)
		else:
			allowed = permission_type == "write" or can_view_prices()
		if not allowed:
			return [level for level in levels if level != 3]
		# Course and batch validation still rejects unauthorized price changes.
		return [*levels, 3]


def hide_teaching_prices(cards: list) -> None:
	"""The instructor's account stays in teaching mode even on the public catalog."""
	from lms.lms.permissions import hide_sale_prices

	if hide_sale_prices():
		for card in cards:
			for field in ("price", "course_price", "amount", "currency", "enable_country_prices", "prices"):
				card.pop(field, None)


def get_primary_currency() -> str:
	"""The currency new courses and batches are priced in."""
	return frappe.db.get_single_value("LMS Settings", "default_currency") or "USD"


def get_price(
	doctype: str, name: str, amount: float, currency: str, enabled: bool, country: str | None = None
) -> tuple:
	"""What a buyer billed in `country` pays: their country's subsidized price when
	the switch is on and their IP is in that country too, else the regular price.
	`country` defaults to the session user's billing country."""
	from lms.lms.utils import get_billing_country, get_country_code

	if not enabled:
		return amount, currency
	country = get_billing_country(country)
	row = frappe.db.get_value(
		"LMS Price",
		{"parenttype": doctype, "parent": name, "country": country or ""},
		PRICE_FIELDS,
		as_dict=True,
	)
	# The billing country is declared by the buyer, so a lower price also needs their IP there.
	if not row or country != get_country_code():
		return amount, currency
	if row.price_type == FIXED:
		return flt(row.amount), row.currency or currency
	return get_percent_price(amount, row.percent_off), currency


def get_percent_price(amount: float, percent_off: float) -> float:
	"""Whole units, rounded half up as the Settings preview does, so the charge matches what was shown."""
	return rounded(flt(amount) * (100 - flt(percent_off)) / 100, 0, "Commercial Rounding")


def validate_prices(doc, amount: float, currency: str | None) -> None:
	"""One row per country, each with a usable value below the regular price."""
	seen = set()
	for row in doc.get("prices") or []:
		if row.country in seen:
			frappe.throw(_("Row {0}: {1} has more than one price.").format(row.idx, row.country))
		seen.add(row.country)
		if row.price_type == FIXED:
			row.percent_off = 0
			row.currency = row.currency or currency
			if flt(row.amount) <= 0:
				frappe.throw(
					_("Row {0}: the price for {1} must be more than zero.").format(row.idx, row.country)
				)
			if row.currency == currency and flt(amount) and flt(row.amount) >= flt(amount):
				frappe.throw(
					_("Row {0}: the price for {1} must be below the regular price.").format(
						row.idx, row.country
					)
				)
		else:
			row.amount = 0
			row.currency = None
			if not 0 <= flt(row.percent_off) < 100:
				frappe.throw(_("Row {0}: the percent off must be from 0 to less than 100.").format(row.idx))
			# A charge of zero would skip the payment gateway and grant access for free.
			if flt(amount) > 0 and get_percent_price(amount, row.percent_off) <= 0:
				frappe.throw(
					_("Row {0}: the price for {1} rounds to zero. Lower the percent off.").format(
						row.idx, row.country
					)
				)


SALE_FIELDS = {
	"LMS Course": (
		"paid_course",
		"paid_certificate",
		"course_price",
		"currency",
		"enable_country_prices",
	),
	"LMS Batch": ("paid_batch", "amount", "currency", "enable_country_prices"),
}


def check_price_fields(doc: Document) -> None:
	"""Viewing prices does not confer authority to set them."""
	from lms.lms.permissions import can_view_prices, is_learning_admin

	if is_learning_admin() and can_view_prices():
		return
	stored = None if doc.is_new() else doc.get_doc_before_save()
	# The certificate is what a paid certificate sells, so switching it changes the sale.
	if stored and stored.get("paid_certificate") and is_changed(doc, stored, "enable_certification"):
		frappe.throw(_("Only a Moderator can turn a paid certificate on or off."), frappe.PermissionError)
	fields = SALE_FIELDS[doc.doctype]
	changed = [field for field in fields if is_changed(doc, stored, field)]
	if price_rows(doc) != price_rows(stored):
		changed.append("prices")
	if changed:
		frappe.throw(
			_("Only a Moderator can set the price of a {0}: {1}.").format(
				_(doc.doctype), ", ".join(_(doc.meta.get_label(field)) for field in changed)
			),
			frappe.PermissionError,
		)


def is_changed(doc: Document, stored: Document | None, field: str) -> bool:
	if stored is None:
		return field != "currency" and bool(doc.get(field))
	if doc.meta.get_field(field).fieldtype in ("Check", "Currency", "Float", "Int"):
		return flt(doc.get(field)) != flt(stored.get(field))
	return (doc.get(field) or None) != (stored.get(field) or None)


def price_rows(doc: Document | None) -> list[tuple]:
	if not doc:
		return []
	return [tuple(row.get(field) for field in PRICE_FIELDS) for row in doc.get("prices") or []]
