"""
⚡ CHART OF ACCOUNTS (CoA) SEED SERVICE
=============================================================================
Memuat daftar akun standar ritel Indonesia selaras ISTILAHAKUNTANSI.md &
PLAN_LAPORAN_KEUANGAN_BACKOFFICE.md.
Akun-akun ini berstatus `is_system=True` sehingga aman dari penghapusan tidak sengaja.
=============================================================================
"""

import logging
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.models import Account, AccountTypeEnum, NormalBalanceEnum

logger = logging.getLogger("tokoku.accounting.seed")

DEFAULT_ACCOUNTS = [
    # 1. ASET LANCAR
    {
        "code": "1101",
        "name": "Kas Tunai",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": True,
        "parent_code": None,
    },
    {
        "code": "1102",
        "name": "Bank",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": True,
        "parent_code": None,
    },
    {
        "code": "1103",
        "name": "Settlement QRIS",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": True,
        "parent_code": None,
    },
    {
        "code": "1104",
        "name": "Piutang Kartu Debit/Kredit",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "1201",
        "name": "Piutang Usaha (Pelanggan Tempo)",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "1202",
        "name": "Cadangan Kerugian Piutang",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Aset Kontra",
        "is_cash": False,
        "parent_code": "1201",
    },
    {
        "code": "1301",
        "name": "Persediaan Barang Dagang",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "1401",
        "name": "PPN Masukan (Pajak Dibayar di Muka)",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Lancar",
        "is_cash": False,
        "parent_code": None,
    },

    # 2. ASET TETAP & KONTRA
    {
        "code": "1501",
        "name": "Peralatan / Perlengkapan",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Aset Tetap",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "1502",
        "name": "Akumulasi Penyusutan Peralatan",
        "account_type": AccountTypeEnum.ASET,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Aset Kontra",
        "is_cash": False,
        "parent_code": "1501",
    },

    # 3. LIABILITAS / KEWAJIBAN
    {
        "code": "2101",
        "name": "Utang Usaha (Supplier)",
        "account_type": AccountTypeEnum.KEWAJIBAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Liabilitas Jangka Pendek",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "2102",
        "name": "Utang Gaji & Penggajian",
        "account_type": AccountTypeEnum.KEWAJIBAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Liabilitas Jangka Pendek",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "2103",
        "name": "Utang Pajak",
        "account_type": AccountTypeEnum.KEWAJIBAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Liabilitas Jangka Pendek",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "2201",
        "name": "Utang Bank (Jangka Panjang)",
        "account_type": AccountTypeEnum.KEWAJIBAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Liabilitas Jangka Panjang",
        "is_cash": False,
        "parent_code": None,
    },

    # 4. EKUITAS / MODAL
    {
        "code": "3101",
        "name": "Modal Pemilik",
        "account_type": AccountTypeEnum.EKUITAS,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Modal",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "3201",
        "name": "Ikhtisar Laba Rugi",
        "account_type": AccountTypeEnum.EKUITAS,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Ikhtisar LR",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "3301",
        "name": "Laba Ditahan",
        "account_type": AccountTypeEnum.EKUITAS,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Laba Ditahan",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "3401",
        "name": "Prive Pemilik",
        "account_type": AccountTypeEnum.EKUITAS,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Modal",
        "is_cash": False,
        "parent_code": "3101",
    },
    {
        "code": "3402",
        "name": "Bagi Laba / Dividen Pemilik",
        "account_type": AccountTypeEnum.EKUITAS,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Modal",
        "is_cash": False,
        "parent_code": "3101",
    },

    # 5. PENDAPATAN
    {
        "code": "4101",
        "name": "Penjualan Barang",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Pendapatan Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "4102",
        "name": "Retur Penjualan",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Pendapatan Kontra",
        "is_cash": False,
        "parent_code": "4101",
    },
    {
        "code": "4103",
        "name": "Diskon Penjualan",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Pendapatan Kontra",
        "is_cash": False,
        "parent_code": "4101",
    },
    {
        "code": "4104",
        "name": "Potongan Penjualan",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Pendapatan Kontra",
        "is_cash": False,
        "parent_code": "4101",
    },
    {
        "code": "4201",
        "name": "Pendapatan Lain-lain",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Pendapatan Lain",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "4202",
        "name": "Pendapatan Selisih Kas (lebih)",
        "account_type": AccountTypeEnum.PENDAPATAN,
        "normal_balance": NormalBalanceEnum.KREDIT,
        "report_group": "Pendapatan Lain",
        "is_cash": False,
        "parent_code": None,
    },

    # 6. HARGA POKOK PENJUALAN (HPP)
    {
        "code": "5101",
        "name": "Harga Pokok Penjualan (HPP)",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "HPP",
        "is_cash": False,
        "parent_code": None,
    },

    # 7. BEBAN OPERASIONAL & BEBAN LAIN
    {
        "code": "6101",
        "name": "Beban Gaji",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6102",
        "name": "Beban Sewa",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6103",
        "name": "Beban Listrik & Air",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6104",
        "name": "Beban Lain-lain",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Lain",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6105",
        "name": "Beban Penyusutan",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6106",
        "name": "Beban Penukaran Poin Member",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Usaha",
        "is_cash": False,
        "parent_code": None,
    },
    {
        "code": "6201",
        "name": "Beban Selisih Kas (kurang)",
        "account_type": AccountTypeEnum.BEBAN,
        "normal_balance": NormalBalanceEnum.DEBIT,
        "report_group": "Beban Lain",
        "is_cash": False,
        "parent_code": None,
    },
]


def seed_default_chart_of_accounts(db: Session) -> int:
    """
    Menyemai Chart of Accounts bawaan sistem jika belum ada di database.
    Mengembalikan jumlah akun baru yang berhasil ditambahkan.
    """
    existing_codes = {r[0] for r in db.query(Account.code).all()}
    inserted = 0
    for acc_data in DEFAULT_ACCOUNTS:
        if acc_data["code"] in existing_codes:
            continue
        acc = Account(
            code=acc_data["code"],
            name=acc_data["name"],
            account_type=acc_data["account_type"],
            normal_balance=acc_data["normal_balance"],
            report_group=acc_data["report_group"],
            is_cash=acc_data["is_cash"],
            is_active=True,
            is_system=True,
            parent_code=acc_data["parent_code"]
        )
        try:
            with db.begin_nested():
                db.add(acc)
                db.flush()
            existing_codes.add(acc_data["code"])
            inserted += 1
        except IntegrityError:
            existing_codes.add(acc_data["code"])
    if inserted > 0:
        logger.info(f"Berhasil menyemai {inserted} akun Chart of Accounts standar.")
    return inserted


# Alias untuk kemudahan pemanggilan
seed_default_accounts = seed_default_chart_of_accounts
