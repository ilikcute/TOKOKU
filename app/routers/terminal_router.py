from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.models import POSTerminal, WarehouseStore, User
from app.schemas import TerminalCreateSchema, TerminalUpdateSchema, TerminalOut
from app.auth import get_current_user, require_permission

router = APIRouter(prefix="/api/terminals", tags=["POS Terminals & Hardware Configuration"])

@router.get("", response_model=List[TerminalOut])
def get_all_terminals(
    store_id: Optional[int] = None,
    current_user: User = Depends(require_permission("settings_station")),
    db: Session = Depends(get_db)
):
    """Mengambil seluruh daftar terminal / station POS terdaftar (Admin & Supervisor)."""
    query = db.query(POSTerminal)
    if store_id:
        query = query.filter(POSTerminal.store_id == store_id)
    terminals = query.order_by(POSTerminal.code).all()

    result = []
    for t in terminals:
        t_dict = {
            "id": t.id,
            "code": t.code,
            "name": t.name,
            "store_id": t.store_id,
            "store_name": t.store.name if t.store else "-",
            "type": t.type,
            "hostname": t.hostname,
            "mac_address": t.mac_address,
            "ip_address": t.ip_address,
            "os_info": t.os_info,
            "printer_name": t.printer_name,
            "scanner_port": t.scanner_port,
            "is_active": t.is_active,
            "notes": t.notes,
            "created_at": t.created_at
        }
        result.append(t_dict)
    return result

@router.get("/{id}", response_model=TerminalOut)
def get_terminal_detail(
    id: int,
    current_user: User = Depends(require_permission("settings_station")),
    db: Session = Depends(get_db)
):
    """Mengambil detail station POS berdasarkan ID."""
    t = db.query(POSTerminal).filter(POSTerminal.id == id).first()
    if not t:
        raise HTTPException(status_code=404, detail=f"Station POS dengan ID {id} tidak ditemukan.")
    return {
        "id": t.id,
        "code": t.code,
        "name": t.name,
        "store_id": t.store_id,
        "store_name": t.store.name if t.store else "-",
        "type": t.type,
        "hostname": t.hostname,
        "mac_address": t.mac_address,
        "ip_address": t.ip_address,
        "os_info": t.os_info,
        "printer_name": t.printer_name,
        "scanner_port": t.scanner_port,
        "is_active": t.is_active,
        "notes": t.notes,
        "created_at": t.created_at
    }

@router.post("", response_model=TerminalOut, status_code=status.HTTP_201_CREATED)
def create_terminal(
    payload: TerminalCreateSchema,
    current_user: User = Depends(require_permission("settings_station")),
    db: Session = Depends(get_db)
):
    """Mendaftarkan station POS / hardware baru ke sistem database."""
    # Cek duplikasi kode station
    exist = db.query(POSTerminal).filter(POSTerminal.code == payload.code.upper()).first()
    if exist:
        raise HTTPException(status_code=400, detail=f"Station dengan kode '{payload.code.upper()}' sudah terdaftar!")

    # Cek store_id
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Cabang Toko tujuan tidak ditemukan!")

    terminal = POSTerminal(
        code=payload.code.upper(),
        name=payload.name,
        store_id=payload.store_id,
        type=payload.type or "KASIR_STANDALONE",
        hostname=payload.hostname,
        mac_address=payload.mac_address,
        ip_address=payload.ip_address,
        os_info=payload.os_info,
        printer_name=payload.printer_name,
        scanner_port=payload.scanner_port,
        is_active=payload.is_active if payload.is_active is not None else True,
        notes=payload.notes
    )
    db.add(terminal)
    db.commit()
    db.refresh(terminal)

    return {
        "id": terminal.id,
        "code": terminal.code,
        "name": terminal.name,
        "store_id": terminal.store_id,
        "store_name": store.name,
        "type": terminal.type,
        "hostname": terminal.hostname,
        "mac_address": terminal.mac_address,
        "ip_address": terminal.ip_address,
        "os_info": terminal.os_info,
        "printer_name": terminal.printer_name,
        "scanner_port": terminal.scanner_port,
        "is_active": terminal.is_active,
        "notes": terminal.notes,
        "created_at": terminal.created_at
    }

@router.put("/{id}", response_model=TerminalOut)
def update_terminal(
    id: int,
    payload: TerminalUpdateSchema,
    current_user: User = Depends(require_permission("settings_station")),
    db: Session = Depends(get_db)
):
    """Memperbarui konfigurasi identitas station POS."""
    terminal = db.query(POSTerminal).filter(POSTerminal.id == id).first()
    if not terminal:
        raise HTTPException(status_code=404, detail=f"Station POS dengan ID {id} tidak ditemukan.")

    if payload.code:
        exist = db.query(POSTerminal).filter(POSTerminal.code == payload.code.upper(), POSTerminal.id != id).first()
        if exist:
            raise HTTPException(status_code=400, detail=f"Kode Station '{payload.code.upper()}' sudah digunakan oleh station lain!")
        terminal.code = payload.code.upper()

    if payload.name is not None: terminal.name = payload.name
    if payload.store_id is not None: terminal.store_id = payload.store_id
    if payload.type is not None: terminal.type = payload.type
    if payload.hostname is not None: terminal.hostname = payload.hostname
    if payload.mac_address is not None: terminal.mac_address = payload.mac_address
    if payload.ip_address is not None: terminal.ip_address = payload.ip_address
    if payload.os_info is not None: terminal.os_info = payload.os_info
    if payload.printer_name is not None: terminal.printer_name = payload.printer_name
    if payload.scanner_port is not None: terminal.scanner_port = payload.scanner_port
    if payload.is_active is not None: terminal.is_active = payload.is_active
    if payload.notes is not None: terminal.notes = payload.notes

    db.commit()
    db.refresh(terminal)

    store = db.query(WarehouseStore).filter(WarehouseStore.id == terminal.store_id).first()

    return {
        "id": terminal.id,
        "code": terminal.code,
        "name": terminal.name,
        "store_id": terminal.store_id,
        "store_name": store.name if store else "-",
        "type": terminal.type,
        "hostname": terminal.hostname,
        "mac_address": terminal.mac_address,
        "ip_address": terminal.ip_address,
        "os_info": terminal.os_info,
        "printer_name": terminal.printer_name,
        "scanner_port": terminal.scanner_port,
        "is_active": terminal.is_active,
        "notes": terminal.notes,
        "created_at": terminal.created_at
    }

@router.delete("/{id}")
def delete_terminal(
    id: int,
    current_user: User = Depends(require_permission("settings_station")),
    db: Session = Depends(get_db)
):
    """Menghapus data station POS."""
    terminal = db.query(POSTerminal).filter(POSTerminal.id == id).first()
    if not terminal:
        raise HTTPException(status_code=404, detail=f"Station POS dengan ID {id} tidak ditemukan.")

    code = terminal.code
    db.delete(terminal)
    db.commit()
    return {"message": f"Station POS '{code}' berhasil dihapus dari database."}
