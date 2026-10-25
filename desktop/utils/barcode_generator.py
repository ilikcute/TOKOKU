"""
=============================================================================
ENGINE GENERATOR BARCODE ASLI CODE-128 (SCANNABLE 1D BARCODE)
=============================================================================
Modul murni Python untuk menghasilkan Barcode Code 128 (Subset B) berstandar
internasional ISO/IEC 15417.

Menghasilkan:
1. PIL Image / Tkinter PhotoImage untuk tampilan preview di layar & GUI POS
2. ESC/POS Command Bytes untuk pencetakan langsung ke printer thermal fisik
3. Scannable oleh seluruh jenis barcode scanner laser/CCD/2D camera.
"""

from typing import Optional, Tuple
try:
    from PIL import Image, ImageDraw, ImageFont
    _HAS_PIL = True
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None
    _HAS_PIL = False

from desktop.styles import PRINT_PAPER_WHITE, PRINT_INK_BLACK

# 107 Pola Standar Code 128 (Pola 0 - 106)
# Setiap digit merepresentasikan lebar bar hitam dan spasi putih (Total 11 module per karakter, kecuali STOP = 13 module)
CODE128_PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112"
]

START_B = 104  # Start Code B (ASCII 32 - 126)
STOP_CODE = 106  # Stop Code

class Code128Generator:
    """Generator Barcode Code-128 Subset B Standar Industri"""

    @classmethod
    def encode_text_to_modules(cls, text: str) -> str:
        """
        Mengonversi teks alfanumerik menjadi deretan string bit biner ('1' = bar, '0' = spasi).
        Dilengkapi penghitungan checksum modulo 103 otomatis.
        """
        if not text or not str(text).strip():
            raise ValueError("Teks barcode tidak boleh kosong!")

        clean_text = str(text).strip()

        # 1. Nilai karakter (Subset B: ASCII 32 spasi s/d 126 tilde)
        values = [START_B]
        for ch in clean_text:
            code_val = ord(ch) - 32
            if 0 <= code_val <= 94:
                values.append(code_val)
            else:
                raise ValueError(
                    f"Karakter '{ch}' (ASCII {ord(ch)}) pada barcode '{clean_text}' "
                    f"tidak didukung oleh Code 128 Subset B (hanya mendukung karakter ASCII 32-126)!"
                )

        # 2. Hitung Checksum modulo 103
        checksum = values[0]
        for idx, val in enumerate(values[1:], start=1):
            checksum += idx * val
        checksum %= 103
        values.append(checksum)

        # 3. Tambahkan Stop Code
        values.append(STOP_CODE)

        # 4. Bangun module bitstring
        modules = []
        for val in values:
            pattern = CODE128_PATTERNS[val]
            is_bar = True
            for digit_char in pattern:
                width = int(digit_char)
                modules.append(("1" if is_bar else "0") * width)
                is_bar = not is_bar

        # Termination bar (selalu 2 module hitam di akhir stop code)
        return "".join(modules)

    @classmethod
    def generate_image(
        cls,
        text: str,
        module_width: int = 2,
        height: int = 50,
        quiet_zone: int = 15,
        show_text: bool = True,
        font_size: int = 11,
        bg_color: str = PRINT_PAPER_WHITE,
        fg_color: str = PRINT_INK_BLACK
    ) -> "Image.Image":
        """
        Menghasilkan objek PIL Image barcode yang jernih dan scannable.
        """
        modules = cls.encode_text_to_modules(text)
        barcode_px_width = len(modules) * module_width
        total_width = barcode_px_width + (2 * quiet_zone)
        
        extra_text_height = (font_size + 8) if show_text else 0
        total_height = height + extra_text_height

        img = Image.new("RGB", (total_width, total_height), bg_color)
        draw = ImageDraw.Draw(img)

        # 1. Gambar Garis-Garis Barcode
        x_pos = quiet_zone
        for bit in modules:
            if bit == "1":
                draw.rectangle(
                    [x_pos, 4, x_pos + module_width - 1, height],
                    fill=fg_color
                )
            x_pos += module_width

        # 2. Gambar Teks Human-Readable di Bawah Barcode (Jika aktif)
        if show_text:
            text_str = f"*{text}*"
            try:
                # Coba load font default
                font = ImageFont.load_default()
            except Exception:
                font = None

            # Hitung posisi tengah teks
            # Estimasi lebar per karakter ~6-7px pada font default
            approx_text_width = len(text_str) * 6
            text_x = max(0, (total_width - approx_text_width) // 2)
            text_y = height + 2
            draw.text((text_x, text_y), text_str, fill=fg_color, font=font)

        return img

    @classmethod
    def generate_escpos_bytes(cls, text: str, height: int = 50, width: Optional[int] = None) -> bytes:
        """
        Menghasilkan byte sequence ESC/POS hardware untuk dikirim ke printer thermal fisik.
        Menggunakan perintah GS k (Code 128).
        
        Parameter:
        - height: Tinggi barcode dalam dots (40-50 untuk 58mm, 50-60 untuk 80mm)
        - width: Lebar module (2 untuk 58mm, 3 untuk 80mm)
        """
        if not text or not str(text).strip():
            raise ValueError("Teks barcode tidak boleh kosong!")
        clean_text = str(text).strip()
        for ch in clean_text:
            if not (32 <= ord(ch) <= 126):
                raise ValueError(
                    f"Karakter '{ch}' (ASCII {ord(ch)}) pada barcode '{clean_text}' "
                    f"tidak didukung oleh Code 128 (hanya mendukung karakter ASCII 32-126)!"
                )
        data_bytes = clean_text.encode("ascii")
        
        # Default width jika tidak diberikan
        if width is None:
            # Auto-detect berdasarkan panjang teks
            total_modules = (len(clean_text) * 11) + 35
            if total_modules * 2 > 380:  # 58mm = ~384 dots
                width = 1
            else:
                width = 2
        
        cmds = bytearray()
        
        # Set tinggi barcode
        cmds.extend(b"\x1d\x68" + bytes([max(20, min(255, height))]))
        
        # Set lebar module
        cmds.extend(b"\x1d\x77" + bytes([max(1, min(6, width))]))
        
        # HRI position: 0 = tidak cetak teks di barcode (kita cetak manual)
        cmds.extend(b"\x1d\x48\x00")
        
        # HRI Font
        cmds.extend(b"\x1d\x66\x00")
        
        # Code 128 ESC/POS: GS k 67 (Code 128)
        # Format: 1D 6B 49 pn cn fn n1 n2 [d1...dk] nul
        code128_payload = b"{B" + data_bytes
        
        cmds.extend(b"\x1d\x6b\x49" + bytes([len(code128_payload)]) + code128_payload)
        
        return bytes(cmds)

# Global helper function
def create_barcode_image(text: str, module_width: int = 2, height: int = 48) -> "Image.Image":
    """Shortcut helper untuk membuat PIL Barcode Image"""
    return Code128Generator.generate_image(text, module_width=module_width, height=height)
