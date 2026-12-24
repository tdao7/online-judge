"""Pure offline EMVCo / NAPAS 247 VietQR generator (ported from mysteries' OfflineVietQrGenerator)."""

import io
import re
import unicodedata

BANK_BINS = {
    'TPBank': '970423',
    'MB Bank': '970422',
    'Vietcombank': '970436',
    'Techcombank': '970407',
    'ACB': '970416',
    'BIDV': '970418',
    'VietinBank': '970415',
    'VPBank': '970432',
    'Sacombank': '970403',
    'Agribank': '970405',
    'VIB': '970441',
    'HDBank': '970437',
    'OCB': '970448',
    'SHB': '970443',
    'MSB': '970426',
    'SeABank': '970440',
}

DEFAULT_TPBANK_BIN = '970423'
_NAPAS_GUID = 'A000000727'
_SERVICE_CODE_TO_ACCOUNT = 'QRIBFTTA'
_CURRENCY_VND = '704'
_COUNTRY_VN = 'VN'


def _tlv(tag: str, value: str) -> str:
    return f'{tag}{len(value):02d}{value}'


def normalize_bank_bin(bank_bin: str) -> str:
    digits = re.sub(r'\D', '', bank_bin or '')
    return digits if len(digits) == 6 else DEFAULT_TPBANK_BIN


def normalize_account_number(account_number: str) -> str:
    return re.sub(r'[^A-Za-z0-9]', '', (account_number or '').strip())


def sanitize_transfer_content(text: str, max_len: int = 50) -> str:
    if not text:
        return ''
    normalized = unicodedata.normalize('NFKD', str(text))
    ascii_only = ''.join(ch for ch in normalized if not unicodedata.combining(ch))
    ascii_only = ascii_only.replace('đ', 'd').replace('Đ', 'D')
    cleaned = re.sub(r'[^A-Za-z0-9 ]+', ' ', ascii_only).upper()
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned[:max_len]


def compute_crc16_ccitt_false(data: str) -> str:
    crc = 0xFFFF
    for b in data.encode('utf-8'):
        crc ^= (b << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f'{crc:04X}'


def build_vietqr_payload(bank_bin: str, account_number: str, amount_vnd: int, transfer_content: str) -> str:
    """Build EMVCo Merchant-Presented Mode / NAPAS 247 VietQR string."""
    acct = normalize_account_number(account_number)
    if not acct:
        return ''
    bin_code = normalize_bank_bin(bank_bin)
    amt = int(amount_vnd or 0)
    content = sanitize_transfer_content(transfer_content)

    beneficiary_org = _tlv('00', bin_code) + _tlv('01', acct)
    merchant_info = _tlv('00', _NAPAS_GUID) + _tlv('01', beneficiary_org) + _tlv('02', _SERVICE_CODE_TO_ACCOUNT)

    parts = [
        _tlv('00', '01'),
        _tlv('01', '12' if amt > 0 else '11'),
        _tlv('38', merchant_info),
        _tlv('53', _CURRENCY_VND),
    ]
    if amt > 0:
        parts.append(_tlv('54', str(amt)))
    parts.append(_tlv('58', _COUNTRY_VN))
    if content:
        parts.append(_tlv('62', _tlv('08', content)))

    body = ''.join(parts) + '6304'
    return body + compute_crc16_ccitt_false(body)


def render_vietqr_png_bytes(qr_payload: str, size_px: int = 340) -> bytes:
    """Render QR payload into crisp PNG bytes using qrcode + Pillow."""
    if not qr_payload:
        return b''
    import qrcode
    from PIL import Image

    size = max(180, min(800, int(size_px or 340)))
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color='#0F172A', back_color='#FFFFFF').convert('RGB')
    resample = getattr(getattr(Image, 'Resampling', Image), 'NEAREST', Image.NEAREST)
    img = img.resize((size, size), resample=resample)
    buf = io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    return buf.getvalue()
