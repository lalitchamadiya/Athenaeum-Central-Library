import base64
from io import BytesIO
import qrcode


def generate_qr_data_uri(payload: str, box_size: int = 6, border: int = 2) -> str:
    """Return a base64 PNG data URI for a QR code."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1B4332", back_color="#FFFFFF")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
