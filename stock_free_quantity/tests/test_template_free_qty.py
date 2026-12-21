# Copyright 2021 Akretion France (https://www.akretion.com)

from lxml import etree

from odoo.fields import Command
from odoo.tests import new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestTemplateFreeQty(BaseCommon):
    _test_user_groups = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.location_stock = (
            cls.env["stock.warehouse"]
            .search([("company_id", "=", cls.env.company.id)], limit=1)
            .lot_stock_id
        )
        attribute = cls.env["product.attribute"].create(
            {
                "name": "Test Attribute",
                "value_ids": [
                    Command.create({"name": "Value 1"}),
                    Command.create({"name": "Value 2"}),
                ],
            }
        )
        Template = cls.env["product.template"]
        product_vals = {"type": "consu", "is_storable": True}
        cls.template_with_variant = Template.create(
            {
                **product_vals,
                "name": "Product With Variants",
                "attribute_line_ids": [
                    Command.create(
                        {
                            "attribute_id": attribute.id,
                            "value_ids": [Command.set(attribute.value_ids.ids)],
                        }
                    )
                ],
            }
        )
        cls.template_with_no_variant = Template.create(
            {**product_vals, "name": "Product Without Variants"}
        )
        cls.template_with_no_free_qty = Template.create(
            {**product_vals, "name": "Product Without Stock"}
        )
        variant_1, variant_2 = cls.template_with_variant.product_variant_ids
        Quant = cls.env["stock.quant"]
        Quant._update_available_quantity(variant_1, cls.location_stock, 26.0)
        Quant._update_available_quantity(variant_2, cls.location_stock, 30.0)
        Quant._update_available_quantity(
            cls.template_with_no_variant.product_variant_id, cls.location_stock, 15.0
        )

    def test_template_free_qty(self):
        templates = self.template_with_variant | self.template_with_no_variant
        self.assertEqual(templates.mapped("free_qty"), [56.0, 15.0])

    def test_search_template_free_qty(self):
        all_templates = (
            self.template_with_variant
            | self.template_with_no_variant
            | self.template_with_no_free_qty
        )
        for operator, value, expected in (
            (">", 0, self.template_with_variant | self.template_with_no_variant),
            ("=", 0, self.template_with_no_free_qty),
            ("!=", 0, self.template_with_variant | self.template_with_no_variant),
            ("!=", 15, self.template_with_variant | self.template_with_no_free_qty),
        ):
            with self.subTest(operator=operator, value=value):
                found = self.env["product.template"].search(
                    [("id", "in", all_templates.ids), ("free_qty", operator, value)]
                )
                self.assertEqual(found, expected)

    def test_reserved_quantity(self):
        """Reserved stock is on hand but it is not free."""
        Quant = self.env["stock.quant"]
        variant = self.template_with_variant.product_variant_ids[0]
        product = self.template_with_no_variant.product_variant_id
        Quant._update_reserved_quantity(variant, self.location_stock, 6.0)
        Quant._update_reserved_quantity(product, self.location_stock, 15.0)
        templates = self.template_with_variant | self.template_with_no_variant
        self.assertEqual(templates.mapped("qty_available"), [56.0, 15.0])
        self.assertEqual(templates.mapped("free_qty"), [50.0, 0.0])
        for operator, expected in (
            (">", self.template_with_variant),
            ("=", self.template_with_no_variant),
            ("!=", self.template_with_variant),
        ):
            with self.subTest(operator=operator):
                found = self.env["product.template"].search(
                    [("id", "in", templates.ids), ("free_qty", operator, 0)]
                )
                self.assertEqual(found, expected)

    def test_template_list_free_qty_groups(self):
        """The list column is only visible to stock users, as the on hand one."""
        view = self.env.ref("product.product_template_tree_view")
        for groups, expected in (
            ("base.group_user", 0),
            ("base.group_user,stock.group_stock_user", 1),
        ):
            with self.subTest(groups=groups):
                user = new_test_user(
                    self.env, login=f"free_qty_{expected}", groups=groups
                )
                Template = self.env["product.template"].with_user(user)
                arch = etree.fromstring(Template.get_view(view.id, "list")["arch"])
                for field in ("qty_available", "free_qty"):
                    self.assertEqual(
                        len(arch.xpath(f"//field[@name='{field}'][@optional='show']")),
                        expected,
                        field,
                    )
