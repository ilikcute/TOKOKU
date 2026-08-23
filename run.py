"""
Runner script for TOKOKU POS & Retail Inventory Server
"""
import uvicorn
from app.config import settings

if __name__ == "__main__":
    print("=" * 70)
    print(f" Memulai Server {settings.APP_NAME}")
    print(f" Akses POS Kasir & Inventori di: http://localhost:{settings.PORT}")
    print(f" Dokumentasi API Swagger di:   http://localhost:{settings.PORT}/docs")
    print("=" * 70)
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=settings.DEBUG)
