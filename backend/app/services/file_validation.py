"""Checks what a file really is from its first bytes, ignoring its name and claimed type."""

from app.errors import UnsupportedFileError
from app.services.gemini_client import MediaInput

MP4_BRAND_OFFSET = 4


def detect_receipt_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def detect_audio_type(data: bytes) -> str | None:
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "audio/webm"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[MP4_BRAND_OFFSET:].startswith(b"ftyp"):
        return "audio/m4a"
    return None


def validate_receipt(data: bytes) -> MediaInput:
    mime_type = detect_receipt_type(data)
    if mime_type is None:
        raise UnsupportedFileError("Upload a JPG, PNG, WebP or PDF.", "file")
    return MediaInput(data, mime_type)


def validate_audio(data: bytes) -> MediaInput:
    mime_type = detect_audio_type(data)
    if mime_type is None:
        raise UnsupportedFileError("This recording format is not supported.", "file")
    return MediaInput(data, mime_type)
