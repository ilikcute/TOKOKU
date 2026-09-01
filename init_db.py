"""
Script Inisialisasi Database & Seeding Data Awal untuk TOKOKU POS & Inventory
"""
import sys
import logging
from app.database import engine, Base, SessionLocal
from app.models import (
    Role, User, WarehouseStore, RackShelf, Category, Product,
    ProductStock, StockMovement, PriceTagQueue, ShiftLog,
    CashMovement, Transaction, TransactionDetail, DailyClosing
)
from app.seed_data import seed_initial_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

def main():
    logger.info("Membuat seluruh tabel database...")
    Base.metadata.create_all(bind=engine)
    logger.info("Tabel database berhasil dibuat.")

    db = SessionLocal()
    try:
        seed_initial_data(db, include_sample_products=False)
        logger.info("Inisialisasi database & seeding data sukses 100%!")
    except Exception as e:
        logger.error(f"Terjadi kesalahan saat seeding data: {e}")
        db.rollback()
        raise e
    finally:
        db.close()

if __name__ == "__main__":
    main()
