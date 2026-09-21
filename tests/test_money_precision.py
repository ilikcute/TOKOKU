from decimal import Decimal
import pytest
from app.utils.money import to_decimal, quantize_money, money_to_float, ZERO_MONEY
from app.models import Product, Customer, ShiftLog, ShiftStatusEnum, PaymentMethodEnum
from app.routers.pos_router import calculate_cart_pricing_and_stock
from app.schemas import CartItemSchema
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base


def test_to_decimal_conversions():
    """Memverifikasi konversi aman ke Decimal tanpa floating point representation artifact"""
    assert to_decimal(None) == Decimal("0.00")
    assert to_decimal("") == Decimal("0.00")
    assert to_decimal(100) == Decimal("100")
    assert to_decimal("25000.50") == Decimal("25000.50")
    assert to_decimal(Decimal("123.45")) == Decimal("123.45")
    # Float conversion via string preserves visual representation
    assert to_decimal(0.1) == Decimal("0.1")
    assert to_decimal("invalid", default="0.00") == Decimal("0.00")


def test_quantize_money_round_half_up():
    """Memverifikasi pembulatan akuntansi standar ROUND_HALF_UP pada 2 desimal"""
    assert quantize_money(Decimal("10.004")) == Decimal("10.00")
    assert quantize_money(Decimal("10.005")) == Decimal("10.01")
    assert quantize_money(Decimal("10.006")) == Decimal("10.01")
    assert quantize_money("99.999") == Decimal("100.00")


def test_floating_point_drift_elimination():
    """
    Memverifikasi perbandingan fatal float vs Decimal:
    Dalam float, 0.1 + 0.2 != 0.3 dan 19.99 * 3 != 59.97 karena representasi biner IEEE-754.
    Dalam Decimal, kalkulasi selalu 100% eksak.
    """
    float_val = 0.1 + 0.2
    assert float_val != 0.3  # IEEE-754 menghasilkan 0.30000000000000004

    dec_val = to_decimal("0.1") + to_decimal("0.2")
    assert dec_val == Decimal("0.3")

    float_val2 = 1.1 + 2.2
    assert float_val2 != 3.3  # IEEE-754 menghasilkan 3.3000000000000003

    dec_val2 = to_decimal("1.1") + to_decimal("2.2")
    assert dec_val2 == Decimal("3.3")


def test_cart_pricing_returns_decimal():
    """
    Memverifikasi kalkulasi keranjang belanja (subtotal, diskon, grand total)
    menghasilkan tipe data Decimal end-to-end.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    TestingSession = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSession() as db:
        # Buat produk sampel
        p1 = Product(
            name="Minyak Goreng 2L",
            sku="SKU-MINYAK-2L",
            barcode="8991234567890",
            buy_price=Decimal("30000.00"),
            sell_price=Decimal("35500.50"),
            unit="BTL",
            is_active=True
        )
        db.add(p1)
        db.commit()
        db.refresh(p1)

        cart_items = [
            CartItemSchema(
                product_id=p1.id,
                qty=3,
                sell_price=float(p1.sell_price),
                discount_amount=0.0
            )
        ]

        result = calculate_cart_pricing_and_stock(
            db=db,
            items=cart_items,
            store_id=1,
            customer_name="Umum"
        )

        # Verifikasi bahwa output kalkulasi adalah instance Decimal murni
        assert isinstance(result["canonical_subtotal"], Decimal)
        assert isinstance(result["total_discount"], Decimal)
        assert isinstance(result["grand_total"], Decimal)

        # 3 * 35500.50 = 106501.50
        assert result["canonical_subtotal"] == Decimal("106501.50")
        assert result["grand_total"] == Decimal("106501.50")

        # Uji change calculation dengan Decimal
        pay_amount = Decimal("150000.00")
        change_amount = quantize_money(pay_amount - result["grand_total"])
        assert isinstance(change_amount, Decimal)
        assert change_amount == Decimal("43498.50")
