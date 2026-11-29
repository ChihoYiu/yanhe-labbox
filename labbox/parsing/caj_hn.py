"""Text extraction from CAJ HN/C8 page data.

The page container and text command encoding are the format handled by the
caj2pdf project's HNParsePage parser. This module keeps that small parser local
so a CAJ upload never depends on an external executable or an online converter.
Only text is recovered; vector/raster figures are not embedded in the generated
PDF.
"""

from __future__ import annotations

import struct
import zlib

from .errors import CAJ_UNSUPPORTED_FORMAT, ParseError


class HNParsePage:
    """Parse the text commands of one HN/C8 page."""

    def __init__(self, data: bytes, old_style: bool = False) -> None:
        self.data = data
        self.characters: list[str] = []
        self.figures: list[list[int]] = []
        self.offset = 0

        def text_command(_code: int) -> None:
            try:
                self.characters.append(
                    bytes([self.data[self.offset + 5], self.data[self.offset + 4]]).decode("gbk")
                )
            except IndexError:
                pass
            except UnicodeDecodeError:
                code = self.data[self.offset + 5] * 256 + self.data[self.offset + 4]
                self.characters.append(
                    {
                        0xA389: "\t",
                        0xA38A: "\n",
                        0xA38D: "\r",
                        0xA3A0: " ",
                    }.get(code, "")
                )
            self.offset += 6

        def text_multi(code: int) -> None:
            self.offset += 2
            if code == 0x8001:
                self.characters.append("\n")
            while True:
                try:
                    if self.data[self.offset + 1] == 0x80:
                        break
                except IndexError:
                    return
                try:
                    self.characters.append(
                        bytes(
                            [
                                self.data[self.offset + 3],
                                self.data[self.offset + 2],
                            ]
                        ).decode("gbk")
                    )
                except UnicodeDecodeError:
                    self.characters.append("")
                except IndexError:
                    return
                self.offset += 4

        def figure_command(_code: int) -> None:
            try:
                self.data[self.offset + 25]
            except IndexError:
                return
            (_, offset_x, offset_y, size_x, size_y, *_rest) = struct.unpack(
                "<HHHHHIIII", self.data[self.offset : self.offset + 26]
            )
            self.figures.append([offset_x, offset_y, size_x, size_y])
            self.offset += 26

        dispatch = (
            {0x8001: text_command, 0x8070: text_multi, 0x800A: figure_command}
            if old_style
            else {0x8001: text_command, 0x800A: figure_command}
        )
        while self.offset <= len(self.data) - 2:
            (dispatch_code,) = struct.unpack("H", self.data[self.offset : self.offset + 2])
            self.offset += 2
            handler = dispatch.get(dispatch_code)
            if handler is not None:
                handler(dispatch_code)
            else:
                self.offset += 2

    @property
    def text(self) -> str:
        return "".join(self.characters).replace("\x00", "").replace("\r", "")


def extract_hn_pages(payload: bytes) -> tuple[list[str], str]:
    """Return one text string per HN/C8 page and the detected format."""

    if not payload:
        raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 文件为空。")
    if payload[:1] == b"\xc8":
        source_format = "C8"
        page_number_offset = 0x08
        toc_end = 0x50
    elif payload.startswith(b"HN"):
        source_format = "HN"
        page_number_offset = 0x90
        if len(payload) >= 4 and payload[2:4] == b"\xc8\x00":
            toc_end = 0xD8
        else:
            toc_number_offset = 0x158
            if len(payload) < toc_number_offset + 4:
                raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 文件头不完整。")
            (toc_number,) = struct.unpack(
                "<i", payload[toc_number_offset : toc_number_offset + 4]
            )
            if not 0 <= toc_number <= 5000:
                raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 目录结构不完整。")
            toc_end = toc_number_offset + 4 + 0x134 * toc_number
    else:
        raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="不是 HN/C8 版式的 CAJ 文件。")

    if len(payload) < page_number_offset + 4:
        raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 文件头不完整。")
    (page_count,) = struct.unpack(
        "<i", payload[page_number_offset : page_number_offset + 4]
    )
    if not 1 <= page_count <= 5000:
        raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 页数信息异常。")

    pages: list[str] = []
    for index in range(page_count):
        struct_offset = toc_end + index * 20
        try:
            (
                page_data_offset,
                text_size,
                images_per_page,
                _page_no,
                _unknown,
                next_page_data_offset,
            ) = struct.unpack("<iihhii", payload[struct_offset : struct_offset + 20])
        except struct.error as exc:
            raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 页面索引不完整。") from exc
        if page_data_offset < 0 or text_size < 0 or page_data_offset >= len(payload):
            raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 页面偏移异常。")
        header = payload[page_data_offset : page_data_offset + 32]
        try:
            if header[8:20] == b"COMPRESSTEXT":
                offset = 8
            elif header[0:12] == b"COMPRESSTEXT":
                offset = 0
            else:
                offset = None
            if offset is not None:
                (expanded_size,) = struct.unpack(
                    "<i", header[12 + offset : 16 + offset]
                )
                compressed = payload[
                    page_data_offset + 16 + offset : page_data_offset + text_size
                ]
                output = zlib.decompress(compressed, bufsize=expanded_size)
            else:
                output = payload[page_data_offset : page_data_offset + text_size]
        except (struct.error, zlib.error) as exc:
            raise ParseError(CAJ_UNSUPPORTED_FORMAT, message="CAJ 页面文本解压失败。") from exc
        page = HNParsePage(output, old_style=next_page_data_offset > page_data_offset)
        text = page.text.strip()
        if text:
            pages.append(text)
        else:
            pages.append("")
    if not any(pages):
        raise ParseError(
            CAJ_UNSUPPORTED_FORMAT,
            message="该 HN/C8 CAJ 没有可提取的文本层，请在知网客户端导出 PDF 后再上传。",
        )
    return pages, source_format
