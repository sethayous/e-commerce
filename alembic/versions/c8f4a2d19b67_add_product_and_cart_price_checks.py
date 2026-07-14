"""add product and cart price checks

Revision ID: c8f4a2d19b67
Revises: 694645151a8c
Create Date: 2026-07-14

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8f4a2d19b67"
down_revision: Union[str, Sequence[str], None] = "694645151a8c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add checks introduced by the updated Product and CartItem models."""
    op.create_check_constraint(
        op.f("ck_cart_items_unit_price_nonnegative"),
        "cart_items",
        "unit_price >= 0",
    )

    op.create_check_constraint(
        op.f("ck_products_base_price_positive"),
        "products",
        "base_price > 0",
    )
    op.create_check_constraint(
        op.f("ck_products_sale_price_positive"),
        "products",
        "sale_price IS NULL OR sale_price > 0",
    )
    op.create_check_constraint(
        op.f("ck_products_sale_price_below_base"),
        "products",
        "sale_price IS NULL OR sale_price < base_price",
    )
    op.create_check_constraint(
        op.f("ck_products_weight_positive"),
        "products",
        "weight_kg IS NULL OR weight_kg > 0",
    )


def downgrade() -> None:
    """Remove checks introduced by this revision."""
    op.drop_constraint(
        op.f("ck_products_weight_positive"),
        "products",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_products_sale_price_below_base"),
        "products",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_products_sale_price_positive"),
        "products",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_products_base_price_positive"),
        "products",
        type_="check",
    )

    op.drop_constraint(
        op.f("ck_cart_items_unit_price_nonnegative"),
        "cart_items",
        type_="check",
    )
