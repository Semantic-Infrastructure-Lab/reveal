"""Base class for ZIP-based office documents (OpenXML and ODF).

Both formats share the same fundamental structure:
- ZIP archive containing XML files
- Metadata in dedicated files
- Content in main XML file(s)
- Embedded media (images, etc.)

This base class provides shared infrastructure for both format families.
"""

import lzma
import zipfile
import zlib
import xml.etree.ElementTree as ET
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from ...base import FileAnalyzer
from ...utils import format_size
from ...utils.results import FailureCause, ResultBuilder
from reveal.reveal_types import CONTRACT_VERSION


MAX_XML_PART_SIZE = 50 * 1024 * 1024  # 50 MB per XML part
MAX_COMPRESSION_RATIO = 1000  # Flag suspicious compression ratios

# What reading one archive member and parsing it as XML raises on a damaged or hostile file:
#   zipfile.BadZipFile       bad header, CRC mismatch (zipfile docs)
#   KeyError                 ZipFile.getinfo/read of a name the archive does not hold
#   ValueError               _safe_read's own size and compression-ratio guards
#   OSError                  file cannot be opened/read; the bz2 decompressor raises it
#   lzma.LZMAError           damaged LZMA member: zipfile lets it through and it is NOT an OSError
#                            (found by the xlsx corrupt-LZMA control, BACK-1059)
#   RuntimeError             encrypted member (zipfile docs); NotImplementedError (unsupported
#                            compression method) and RecursionError are subclasses
#   EOFError, zlib.error     truncated or corrupt deflate stream
#   ET.ParseError            malformed XML in the part
#   LookupError              ET.fromstring(bytes) with an unknown encoding in the XML declaration
# AttributeError/TypeError are deliberately absent: they would be bugs in this code.
_ARCHIVE_PART_ERRORS = (
    zipfile.BadZipFile, KeyError, ValueError, OSError, RuntimeError,
    EOFError, zlib.error, lzma.LZMAError, ET.ParseError, LookupError,
)


class OversizedPart(ValueError, zipfile.BadZipFile):
    """A workbook or document part refused for its unpacked size; a reader's handler for a damaged part takes it."""


def read_part(archive: zipfile.ZipFile, name: str) -> bytes:
    """One part of an office archive, never more than ``MAX_XML_PART_SIZE`` of it: the one read of a part (BACK-3314)."""
    info = archive.getinfo(name)
    if info.file_size > MAX_XML_PART_SIZE:
        raise OversizedPart(f"Part {name} too large: {info.file_size} bytes (limit {MAX_XML_PART_SIZE})")
    if info.compress_size > 0 and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
        raise OversizedPart(f"Part {name} has suspicious compression ratio "
                            f"({info.file_size}/{info.compress_size}), possible zip bomb")
    return archive.read(name)


def inflate_part(data: bytes, name: str) -> bytes:
    """A raw deflate stream found inside a part, under the same limit; ``zlib.error`` for a damaged one."""
    stream = zlib.decompressobj(-15)
    unpacked = stream.decompress(data, MAX_XML_PART_SIZE + 1)
    if len(unpacked) > MAX_XML_PART_SIZE:
        raise OversizedPart(f"Part {name} too large: over {MAX_XML_PART_SIZE} bytes unpacked")
    if not stream.eof:
        raise zlib.error('incomplete or truncated stream')
    return unpacked


def heading_name(text: str, blank: str) -> str:
    """What an outline calls a heading: its text, clipped at 80 characters, or *blank* where it has none. A read by name
    compares with this too, so every name the outline prints finds its section (BACK-3555)."""
    return (text[:80] + '...' if len(text) > 80 else text) or blank


class ZipXMLAnalyzer(FileAnalyzer):
    """Base analyzer for ZIP archives containing XML documents.

    Subclasses define:
    - CONTENT_PATH: Path to main content XML within archive
    - NAMESPACES: XML namespaces used in the format
    - _parse_content(): Format-specific content parsing
    """

    CONTENT_PATH: str = ''  # Override in subclass
    NAMESPACES: Dict[str, str] = {}  # Override in subclass
    # The outline categories whose rows ``extract_element`` reads. A row's ``line`` here is its place in the document, not a
    # line of text, so a row of any other category has no text to read: naming one is a miss (BACK-3555).
    READS_BY_NAME: Tuple[str, ...] = ()

    def _error_result(self, result_type: str, message: str) -> Dict[str, Any]:
        """Build a get_structure() failed result: ``error`` is the message string the
        Output Contract defines, not a list (``reveal bad.xlsx`` printed the raw list, BACK-2281)."""
        return ResultBuilder.create_error(
            result_type=result_type,
            source=self.path,
            error=message,
            contract_version=CONTRACT_VERSION,
        )

    def __init__(self, path: str):
        # Don't call super().__init__ - we handle file reading differently
        self.path = Path(path)
        self.parse_error: Optional[str] = None
        self.archive: Optional[zipfile.ZipFile] = None
        self.parts: List[str] = []
        self.metadata: Dict[str, Any] = {}
        self.content_tree: Optional[ET.Element] = None
        self.structure_failure_cause = FailureCause.ANALYSIS

        # For compatibility with base class
        self.lines: List[str] = []
        self.content: str = ''

        self._open_archive()

    def _safe_read(self, part_path: str) -> bytes:
        """Read a part from the archive with decompressed-size guard."""
        assert self.archive is not None
        return read_part(self.archive, part_path)

    def _open_archive(self) -> None:
        """Open ZIP archive and parse structure."""
        try:
            self.archive = zipfile.ZipFile(self.path, 'r')
            self.parts = self.archive.namelist()

            if self.CONTENT_PATH and self.CONTENT_PATH not in self.parts:
                self.structure_failure_cause = FailureCause.INVALID_REQUEST

            # Parse main content if available
            if self.CONTENT_PATH and self.CONTENT_PATH in self.parts:
                xml_content = self._safe_read(self.CONTENT_PATH)
                self.content_tree = ET.fromstring(xml_content)

            # Parse metadata
            self._parse_metadata()

        except zipfile.BadZipFile as e:
            # A rejected container is not this document format. A bad member in an
            # already opened archive is required analysis loss (CRC/header corruption).
            if self.archive is None:
                self.structure_failure_cause = FailureCause.INVALID_REQUEST
            self.parse_error = f"Invalid ZIP archive: {e}"
        except ET.ParseError as e:
            self.parse_error = f"Invalid XML content: {e}"
        except _ARCHIVE_PART_ERRORS as e:
            from ...utils.causes import failure_message
            self.parse_error = f"Error opening document: {failure_message(e)}"

    @staticmethod
    def _get_xml_text(xml_tree: ET.Element, tag: str, prefix: str,
                      namespaces: Dict[str, str]) -> Optional[str]:
        """Extract text from an XML element by tag and namespace prefix."""
        ns_uri = namespaces.get(prefix, '')
        elem = xml_tree.find(f'.//{{{ns_uri}}}{tag}')
        return elem.text if elem is not None and elem.text else None

    def _parse_metadata(self) -> None:
        """Parse document metadata from core.xml (title, creator, dates)."""
        core = self._read_xml('docProps/core.xml')
        if core is None:
            return

        ns = self.NAMESPACES

        def get(tag, pfx):
            return self._get_xml_text(core, tag, pfx, ns)
        self.metadata = {k: v for k, v in {
            'title': get('title', 'dc'),
            'creator': get('creator', 'dc'),
            'created': get('created', 'dcterms'),
            'modified': get('modified', 'dcterms'),
        }.items() if v}

    def _read_xml(self, part_path: str) -> Optional[ET.Element]:
        """Read and parse an XML part from the archive."""
        if not self.archive or part_path not in self.parts:
            return None
        try:
            xml_content = self._safe_read(part_path)
            return ET.fromstring(xml_content)
        except _ARCHIVE_PART_ERRORS as e:
            logging.warning(f"Failed to read/parse XML part {part_path}: {e}")
            return None

    def _read_part(self, part_path: str) -> Optional[bytes]:
        """Read raw bytes from a part in the archive."""
        if not self.archive or part_path not in self.parts:
            return None
        try:
            return self._safe_read(part_path)
        except _ARCHIVE_PART_ERRORS as e:
            logging.warning(f"Failed to read part {part_path}: {e}")
            return None

    def _extract_text(self, element: ET.Element, text_tag: str, ns_prefix: str = '') -> str:
        """Extract all text from elements matching tag.

        Args:
            element: Root element to search
            text_tag: Tag name to find (e.g., 't' for text runs)
            ns_prefix: Namespace prefix (e.g., 'w' for Word)

        Returns:
            Concatenated text content
        """
        ns = self.NAMESPACES.get(ns_prefix, '')
        full_tag = f'{{{ns}}}{text_tag}' if ns else text_tag

        texts = []
        for text_elem in element.iter(full_tag):
            if text_elem.text:
                texts.append(text_elem.text)
        return ''.join(texts)

    def _find_elements(self, element: ET.Element, tag: str, ns_prefix: str = '') -> List[ET.Element]:
        """Find all elements matching tag with namespace.

        Args:
            element: Root element to search
            tag: Tag name to find
            ns_prefix: Namespace prefix

        Returns:
            List of matching elements
        """
        ns = self.NAMESPACES.get(ns_prefix, '')
        full_tag = f'{{{ns}}}{tag}' if ns else tag
        return list(element.iter(full_tag))

    def _get_embedded_media(self) -> List[Dict[str, Any]]:
        """Get list of embedded media files (images, etc.)."""
        if not self.archive:
            return []

        media = []
        media_extensions = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.svg', '.emf', '.wmf'}

        for part in self.parts:
            ext = Path(part).suffix.lower()
            if ext in media_extensions:
                try:
                    info = self.archive.getinfo(part)
                    media.append({
                        'path': part,
                        'name': Path(part).name,
                        'size': info.file_size,
                        'type': ext[1:].upper(),
                    })
                except KeyError as e:
                    # getinfo of a name namelist() just returned; one bad zip entry
                    # shouldn't drop the rest of the media list.
                    logging.warning(f"Failed to extract media info for {part}: {e}")
        return media

    def _media_rows(self) -> List[Dict[str, Any]]:
        """The outline's rows of the embedded media files; ``size`` is in bytes."""
        return [{'name': media['name'], 'format': media['type'], 'size': media['size'], 'line': index}
                for index, media in enumerate(self._get_embedded_media(), 1)]

    def get_metadata(self) -> Dict[str, Any]:
        """Return file metadata including document-specific info."""
        import os
        stat = os.stat(self.path)

        base_meta = {
            'path': str(self.path),
            'name': self.path.name,
            'size': stat.st_size,
            'size_human': format_size(stat.st_size),
            'parts_count': len(self.parts),
        }

        # Add document-specific metadata
        base_meta.update(self.metadata)

        return base_meta

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Return document structure. Override in subclass."""
        if self.parse_error:
            return self._error_result('zip_xml_structure', self.parse_error)
        return {}

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a specific element by name. Override in subclass for semantic extraction."""
        return None

    def __del__(self):
        """Clean up ZIP archive handle."""
        if self.archive:
            try:
                self.archive.close()
            except OSError as e:
                # ZipFile.close() closes the underlying file object. Nothing can receive an
                # exception from __del__; any other type goes to the interpreter's
                # unraisable-exception report instead of being swallowed here.
                logging.debug(f"Failed to close archive {self.path}: {e}")
