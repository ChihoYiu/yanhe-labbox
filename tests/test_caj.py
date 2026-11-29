import struct
import unittest
from pathlib import Path

from labbox.parsing.caj import convert_caj_bytes
from labbox.parsing.errors import CAJ_UNSUPPORTED_FORMAT, ParseError

PDF = Path(__file__).resolve().parents[1] / "samples" / "synthetic_paper.pdf"
KDH_KEY = b"FZHMEI"


def make_kdh(pdf: bytes) -> bytes:
    header = bytearray(254)
    header[:4] = b"KDH "
    encrypted = bytes(byte ^ KDH_KEY[index % len(KDH_KEY)] for index, byte in enumerate(pdf))
    return bytes(header) + encrypted


def make_hn(page_text: str = "中文测试") -> bytes:
    commands = bytearray()
    for char in page_text:
        raw = char.encode("gbk")
        commands.extend(b"\x01\x80\x00\x00\x00\x00" + bytes([raw[1], raw[0]]))
    payload = bytearray(0x200 + len(commands))
    payload[:4] = b"HN\x00\x00"
    struct.pack_into("<i", payload, 0x90, 1)
    struct.pack_into("<i", payload, 0x158, 0)
    struct.pack_into("<iiiiii", payload, 0x15C, 0x200, len(commands), 0, 1, 0, 0)
    payload[0x200:] = commands
    return bytes(payload)


def make_c8(page_text: str = "中文测试") -> bytes:
    commands = bytearray()
    for char in page_text:
        raw = char.encode("gbk")
        commands.extend(b"\x01\x80\x00\x00\x00\x00" + bytes([raw[1], raw[0]]))
    payload = bytearray(0x200 + len(commands))
    payload[0] = 0xC8
    struct.pack_into("<i", payload, 0x08, 1)
    struct.pack_into("<iiiiii", payload, 0x50, 0x200, len(commands), 0, 1, 0, 0)
    payload[0x200:] = commands
    return bytes(payload)


def make_caj(pdf: bytes) -> bytes:
    payload = bytearray(0x200 + len(pdf))
    payload[:3] = b"CAJ"
    struct.pack_into("<i", payload, 0x10, 1)
    struct.pack_into("<i", payload, 0x14, 0x100)
    struct.pack_into("<i", payload, 0x100, 0x200)
    payload[0x200:] = pdf
    return bytes(payload)


class CajConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = PDF.read_bytes()

    def test_pdf_wrapped_caj_is_accepted(self):
        result = convert_caj_bytes(self.pdf)
        self.assertEqual(result.source_format, "PDF")
        self.assertTrue(result.pdf.startswith(b"%PDF"))

    def test_kdh_is_decrypted(self):
        result = convert_caj_bytes(make_kdh(self.pdf))
        self.assertEqual(result.source_format, "KDH")
        self.assertTrue(result.pdf.startswith(b"%PDF"))

    def test_caj_container_is_extracted(self):
        result = convert_caj_bytes(make_caj(self.pdf))
        self.assertEqual(result.source_format, "CAJ")
        self.assertTrue(result.pdf.startswith(b"%PDF"))

    def test_hn_text_is_extracted(self):
        result = convert_caj_bytes(make_hn())
        self.assertEqual(result.source_format, "HN")
        self.assertTrue(result.pdf.startswith(b"%PDF"))
        import pymupdf as fitz

        document = fitz.open(stream=result.pdf, filetype="pdf")
        self.assertEqual(document.page_count, 1)
        self.assertIn("中文测试", document[0].get_text())
        document.close()

    def test_c8_text_is_extracted(self):
        result = convert_caj_bytes(make_c8())
        self.assertEqual(result.source_format, "C8")
        self.assertTrue(result.pdf.startswith(b"%PDF"))

    def test_image_only_hn_is_refused_with_code(self):
        with self.assertRaises(ParseError) as raised:
            convert_caj_bytes(b"HN" + b"\0" * 300)
        self.assertEqual(raised.exception.code, CAJ_UNSUPPORTED_FORMAT)


if __name__ == "__main__":
    unittest.main()
