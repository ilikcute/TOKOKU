"""
=============================================================================
SERVER-SIDE LICENSE ACTIVATION & VERIFICATION ROUTER
=============================================================================
Memindahkan otoritas penandatanganan dan verifikasi lisensi aplikasi dari client
ke Backend Server, mencegah bypass serial number lokal / hardcoded salt.
"""

import os
import re
import json
import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel, Field

from app.auth import require_permission
from app.models import User
from desktop.license_core import (
    calculate_activation_blocks,
    verify_license_signature,
    verify_asymmetric_license,
    MASTER_ED25519_PUBLIC_KEY_HEX
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/license", tags=["License & Activation"])

HWID_REGEX = re.compile(r"^HW-[0-9A-F]{4}-[0-9A-F]{4}$", re.IGNORECASE)

def sign_server_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, private_key_hex: Optional[str] = None) -> str:
    """
    Menandatangani lisensi menggunakan Kunci Privat Asimetris Ed25519 resmi di server.
    Kunci HANYA dibaca dari environment variable server; tidak ada default di source code.
    """
    priv_hex = private_key_hex or os.getenv("DEV_LICENSE_PRIVATE_KEY", "").strip()
    if not priv_hex:
        raise RuntimeError("DEV_LICENSE_PRIVATE_KEY belum dikonfigurasi di server.")
    from cryptography.hazmat.primitives.asymmetric import ed25519
    priv_key = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(priv_hex))
    payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
    sig = priv_key.sign(payload)
    return sig.hex()


class LicenseActivationRequest(BaseModel):
    app_code: str = Field(..., description="Kode modul aplikasi, contoh: MT02")
    install_date: str = Field(..., description="Tanggal instalasi YYYY-MM-DD")
    user_name: str = Field(..., description="Nama toko atau pengguna terdaftar")
    phone: str = Field(..., description="Nomor telepon/HP pengguna")
    hwid: str = Field(..., description="Hardware ID komputer kasir (HW-XXXX-XXXX)")
    serial: str = Field(..., description="Serial number aktivasi 5-blok")


class LicenseVerificationRequest(BaseModel):
    app_code: str = Field(..., description="Kode modul aplikasi")
    hwid: str = Field(..., description="Hardware ID komputer kasir")
    serial: str = Field(..., description="Serial number aktivasi")
    signature: str = Field(..., description="Digital signature lisensi (Ed25519)")
    user_name: Optional[str] = Field(None, description="Nama pengguna terdaftar jika ada")
    phone: Optional[str] = Field(None, description="Nomor telepon jika ada")
    install_date: Optional[str] = Field(None, description="Tanggal instalasi jika ada")


@router.post("/activate")
def activate_license(
    req: LicenseActivationRequest,
    current_user: User = Depends(require_permission("settings_profile"))
):
    """
    Endpoint Aktivasi Server-Side:
    Memvalidasi data aktivasi stasiun kasir, menghitung blok serial yang sah,
    menandatangani payload dengan Private Key Asimetris Ed25519 resmi di server,
    dan mengembalikan signature digital terverifikasi.
    Wajib autentikasi dengan role Administrator / hak akses settings_profile.
    """
    clean_hwid = req.hwid.strip().upper()
    if not HWID_REGEX.match(clean_hwid):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Format Hardware ID '{req.hwid}' tidak valid. Harus berformat HW-XXXX-XXXX."
        )

    expected_serial, _ = calculate_activation_blocks(
        req.app_code, req.install_date, req.user_name, req.phone, clean_hwid
    )

    clean_serial = req.serial.strip().upper()
    if clean_serial != expected_serial:
        logger.warning(
            f"[LicenseServer] Aktivasi ditolak untuk HWID {clean_hwid}: serial '{clean_serial}' != '{expected_serial}'"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kode aktivasi / serial number tidak cocok dengan data pendaftaran toko dan Hardware ID ini."
        )

    # Server menandatangani lisensi menggunakan Kunci Privat Asimetris Ed25519
    try:
        signature = sign_server_asymmetric_license(
            req.app_code, clean_hwid, req.user_name, req.phone, req.install_date, clean_serial
        )
    except Exception as e:
        logger.error(f"[LicenseServer] Gagal menandatangani lisensi secara asimetris: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server lisensi belum dikonfigurasi untuk menandatangani aktivasi. Hubungi Developer."
        )

    logger.info(f"[LicenseServer] Lisensi berhasil diaktivasi untuk '{req.user_name}' (HWID: {clean_hwid})")

    return {
        "status": "ACTIVATED",
        "app_code": req.app_code,
        "hwid": clean_hwid,
        "serial": clean_serial,
        "signature": signature,
        "public_key": MASTER_ED25519_PUBLIC_KEY_HEX,
        "message": "Aktivasi berhasil. Lisensi telah ditandatangani secara kriptografis oleh Server TOKOKU."
    }


@router.post("/verify")
def verify_license(req: LicenseVerificationRequest):
    """
    Endpoint Verifikasi Server-Side:
    Memeriksa keaslian signature dan kecocokan serial number dengan HWID stasiun kasir.
    """
    clean_hwid = req.hwid.strip().upper()
    clean_serial = req.serial.strip().upper()

    is_valid = False
    if req.user_name and req.phone and req.install_date:
        is_valid = verify_license_signature(
            req.app_code, clean_hwid, req.user_name, req.phone, req.install_date, clean_serial, req.signature
        )
    else:
        # Verifikasi asymmetric signature langsung dengan public key
        is_valid = verify_asymmetric_license(
            req.app_code, clean_hwid, req.user_name or "", req.phone or "", req.install_date or "", clean_serial, req.signature
        )

    if not is_valid:
        return {
            "status": "INVALID",
            "is_valid": False,
            "hwid": clean_hwid,
            "serial": clean_serial,
            "message": "Signature atau serial number lisensi tidak valid untuk Hardware ID ini."
        }

    return {
        "status": "ACTIVATED",
        "is_valid": True,
        "hwid": clean_hwid,
        "serial": clean_serial,
        "message": "Lisensi sah dan terverifikasi oleh server."
    }
