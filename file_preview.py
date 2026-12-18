"""
Lightweight, zero-dependency document preview parsers (PPTX, DOCX, XLSX, ZIP)
using Python's standard library (zipfile + xml.etree.ElementTree).
"""

from __future__ import annotations

import mimetypes
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List, Optional, Tuple

BROWSER_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}

MEDIA_MIMETYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
}

NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _resolve_zip_target(base_dir: str, target: str) -> str:
    cleaned = (target or "").replace("\\", "/")
    if cleaned.startswith("/"):
        return posixpath.normpath(cleaned.lstrip("/"))
    joined = posixpath.join(base_dir, cleaned) if base_dir else cleaned
    return posixpath.normpath(joined)


def _load_rels(zf: zipfile.ZipFile, rels_path: str, base_dir: str) -> Dict[str, Tuple[str, str]]:
    """Return {rId: (rel_type, resolved_zip_path)} for a .rels XML file."""
    if rels_path not in zf.namelist():
        return {}
    try:
        root = ET.fromstring(zf.read(rels_path))
    except ET.ParseError:
        return {}

    rels: Dict[str, Tuple[str, str]] = {}
    for rel in root:
        if _local_name(rel.tag) != "Relationship":
            continue
        rid = rel.attrib.get("Id", "")
        rtype = rel.attrib.get("Type", "")
        target = rel.attrib.get("Target", "")
        if rid and target:
            rels[rid] = (rtype, _resolve_zip_target(base_dir, target))
    return rels


def _is_browser_image(zip_member: str) -> bool:
    ext = posixpath.splitext(zip_member)[1].lower()
    return ext in BROWSER_IMAGE_EXTS


def _extract_drawingml_table(tbl_el: ET.Element) -> List[List[str]]:
    rows: List[List[str]] = []
    for tr in tbl_el.findall(f"{{{NS_A}}}tr"):
        row_cells: List[str] = []
        for tc in tr.findall(f"{{{NS_A}}}tc"):
            paras: List[str] = []
            for p in tc.findall(f".//{{{NS_A}}}p"):
                txt = "".join(t.text or "" for t in p.findall(f".//{{{NS_A}}}t")).strip()
                if txt:
                    paras.append(txt)
            row_cells.append("\n".join(paras))
        if any(cell for cell in row_cells):
            rows.append(row_cells)
    return rows


def parse_pptx(file_path: str) -> Dict[str, Any]:
    """Parse a .pptx archive into ordered slide cards with text, tables, images, and notes."""
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names_set = set(zf.namelist())
            pres_rels = _load_rels(zf, "ppt/_rels/presentation.xml.rels", "ppt")

            slide_paths: List[str] = []
            if "ppt/presentation.xml" in names_set:
                try:
                    pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
                    for sld_id in pres_root.findall(f".//{{{NS_P}}}sldId"):
                        rid = sld_id.attrib.get(f"{{{NS_REL}}}id", "")
                        if rid in pres_rels:
                            candidate = pres_rels[rid][1]
                            if candidate in names_set:
                                slide_paths.append(candidate)
                except ET.ParseError:
                    pass

            if not slide_paths:
                slide_paths = sorted(
                    [
                        n
                        for n in names_set
                        if re.match(r"^ppt/slides/slide\d+\.xml$", n)
                    ],
                    key=lambda p: int(re.search(r"slide(\d+)\.xml$", p).group(1)),
                )

            slides: List[Dict[str, Any]] = []
            for idx, slide_path in enumerate(slide_paths, start=1):
                slide_file = posixpath.basename(slide_path)
                slide_dir = posixpath.dirname(slide_path)
                slide_rels_path = posixpath.join(slide_dir, "_rels", f"{slide_file}.rels")
                slide_rels = _load_rels(zf, slide_rels_path, slide_dir)

                title = ""
                paragraphs: List[str] = []
                tables: List[List[List[str]]] = []
                images: List[Dict[str, str]] = []
                notes: List[str] = []

                try:
                    s_root = ET.fromstring(zf.read(slide_path))
                except ET.ParseError:
                    slides.append({
                        "number": idx,
                        "title": f"Slide {idx}",
                        "paragraphs": ["(Unable to parse slide XML)"],
                        "tables": [],
                        "images": [],
                        "notes": [],
                    })
                    continue

                # Shapes (text boxes, titles, placeholders)
                for sp in s_root.findall(f".//{{{NS_P}}}sp"):
                    ph = sp.find(f".//{{{NS_P}}}ph")
                    ph_type = ph.attrib.get("type", "") if ph is not None else ""
                    if ph_type == "sldNum":
                        continue

                    sp_paras: List[str] = []
                    for p in sp.findall(f".//{{{NS_A}}}p"):
                        txt = "".join(t.text or "" for t in p.findall(f".//{{{NS_A}}}t")).strip()
                        if txt:
                            sp_paras.append(txt)

                    if not sp_paras:
                        continue

                    if ph_type in ("title", "ctrTitle") and not title:
                        title = " ".join(sp_paras)
                    else:
                        paragraphs.extend(sp_paras)

                # Tables
                for tbl in s_root.findall(f".//{{{NS_A}}}tbl"):
                    parsed_tbl = _extract_drawingml_table(tbl)
                    if parsed_tbl:
                        tables.append(parsed_tbl)

                # Embedded images
                seen_media = set()
                for blip in s_root.findall(f".//{{{NS_A}}}blip"):
                    rid = blip.attrib.get(f"{{{NS_REL}}}embed", "")
                    if rid in slide_rels:
                        media_path = slide_rels[rid][1]
                        if (
                            media_path in names_set
                            and media_path not in seen_media
                            and _is_browser_image(media_path)
                        ):
                            seen_media.add(media_path)
                            images.append({
                                "part": media_path,
                                "name": posixpath.basename(media_path),
                            })

                # Speaker notes
                for _, (rtype, target_path) in slide_rels.items():
                    if rtype.endswith("/notesSlide") and target_path in names_set:
                        try:
                            n_root = ET.fromstring(zf.read(target_path))
                            for sp in n_root.findall(f".//{{{NS_P}}}sp"):
                                ph = sp.find(f".//{{{NS_P}}}ph")
                                if ph is not None and ph.attrib.get("type") == "sldNum":
                                    continue
                                for p in sp.findall(f".//{{{NS_A}}}p"):
                                    txt = "".join(t.text or "" for t in p.findall(f".//{{{NS_A}}}t")).strip()
                                    if txt:
                                        notes.append(txt)
                        except ET.ParseError:
                            pass

                slides.append({
                    "number": idx,
                    "title": title,
                    "paragraphs": paragraphs,
                    "tables": tables,
                    "images": images,
                    "notes": notes,
                })

            return {
                "preview_type": "pptx",
                "slide_count": len(slides),
                "slides": slides,
            }
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"Unable to read PowerPoint file: {exc}")


def _extract_w_paragraph_text(p_el: ET.Element) -> str:
    parts: List[str] = []
    for elem in p_el.iter():
        lname = _local_name(elem.tag)
        if lname == "t" and elem.text:
            parts.append(elem.text)
        elif lname == "tab":
            parts.append("\t")
        elif lname in ("br", "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def parse_docx(file_path: str) -> Dict[str, Any]:
    """Parse a .docx archive into headings, paragraphs, list items, tables, and images."""
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names_set = set(zf.namelist())
            if "word/document.xml" not in names_set:
                raise ValueError("Missing word/document.xml in document.")

            doc_rels = _load_rels(zf, "word/_rels/document.xml.rels", "word")
            root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{{{NS_W}}}body")
            if body is None:
                return {"preview_type": "docx", "blocks": []}

            blocks: List[Dict[str, Any]] = []
            for child in body:
                lname = _local_name(child.tag)
                if lname == "p":
                    # Check inline drawings/images
                    for blip in child.findall(f".//{{{NS_A}}}blip"):
                        rid = blip.attrib.get(f"{{{NS_REL}}}embed", "")
                        if rid in doc_rels:
                            media_path = doc_rels[rid][1]
                            if media_path in names_set and _is_browser_image(media_path):
                                blocks.append({
                                    "kind": "image",
                                    "part": media_path,
                                    "name": posixpath.basename(media_path),
                                })

                    text = _extract_w_paragraph_text(child)
                    if not text:
                        continue

                    pstyle = child.find(f"./{{{NS_W}}}pPr/{{{NS_W}}}pStyle")
                    style_val = pstyle.attrib.get(f"{{{NS_W}}}val", "") if pstyle is not None else ""
                    num_pr = child.find(f"./{{{NS_W}}}pPr/{{{NS_W}}}numPr")

                    style_lower = style_val.lower()
                    if style_lower == "title":
                        blocks.append({"kind": "heading", "level": 1, "text": text})
                    elif style_lower == "subtitle":
                        blocks.append({"kind": "heading", "level": 2, "text": text})
                    elif style_lower.startswith("heading"):
                        m = re.search(r"(\d+)", style_lower)
                        level = min(int(m.group(1)), 4) if m else 2
                        blocks.append({"kind": "heading", "level": level, "text": text})
                    elif num_pr is not None or "list" in style_lower:
                        blocks.append({"kind": "list_item", "text": text})
                    else:
                        blocks.append({"kind": "paragraph", "text": text})

                elif lname == "tbl":
                    rows: List[List[str]] = []
                    for tr in child.findall(f"./{{{NS_W}}}tr"):
                        row_cells: List[str] = []
                        for tc in tr.findall(f"./{{{NS_W}}}tc"):
                            cell_paras = [
                                _extract_w_paragraph_text(p)
                                for p in tc.findall(f"./{{{NS_W}}}p")
                            ]
                            row_cells.append("\n".join(t for t in cell_paras if t))
                        if any(c for c in row_cells):
                            rows.append(row_cells)
                    if rows:
                        blocks.append({"kind": "table", "rows": rows})

            return {"preview_type": "docx", "blocks": blocks}
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        raise ValueError(f"Unable to read Word document: {exc}")


def _col_ref_to_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(idx - 1, 0)


def parse_xlsx(file_path: str, max_rows: int = 200, max_cols: int = 50) -> Dict[str, Any]:
    """Parse an .xlsx workbook into sheets with tabular row data."""
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names_set = set(zf.namelist())

            shared_strings: List[str] = []
            if "xl/sharedStrings.xml" in names_set:
                try:
                    ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in ss_root.findall(f"{{{NS_SS}}}si"):
                        shared_strings.append("".join(t.text or "" for t in si.findall(f".//{{{NS_SS}}}t")))
                except ET.ParseError:
                    pass

            wb_rels = _load_rels(zf, "xl/_rels/workbook.xml.rels", "xl")
            sheet_entries: List[Tuple[str, str]] = []
            if "xl/workbook.xml" in names_set:
                try:
                    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                    for sh in wb_root.findall(f".//{{{NS_SS}}}sheet"):
                        sname = sh.attrib.get("name", "Sheet")
                        rid = sh.attrib.get(f"{{{NS_REL}}}id", "")
                        if rid in wb_rels:
                            spath = wb_rels[rid][1]
                            if spath in names_set:
                                sheet_entries.append((sname, spath))
                except ET.ParseError:
                    pass

            if not sheet_entries:
                sheet_paths = sorted(
                    n for n in names_set if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)
                )
                sheet_entries = [(posixpath.basename(p), p) for p in sheet_paths]

            sheets: List[Dict[str, Any]] = []
            for sname, spath in sheet_entries:
                try:
                    sh_root = ET.fromstring(zf.read(spath))
                except ET.ParseError:
                    continue

                raw_rows: List[Tuple[int, List[str]]] = []
                max_col_seen = 0
                total_rows = 0

                for row_el in sh_root.findall(f".//{{{NS_SS}}}sheetData/{{{NS_SS}}}row"):
                    total_rows += 1
                    if len(raw_rows) >= max_rows:
                        continue

                    row_map: Dict[int, str] = {}
                    fallback_col = 0
                    for c_el in row_el.findall(f"{{{NS_SS}}}c"):
                        ref = c_el.attrib.get("r", "")
                        col_idx = _col_ref_to_index(ref) if ref else fallback_col
                        fallback_col = col_idx + 1
                        if col_idx >= max_cols:
                            continue

                        ctype = c_el.attrib.get("t", "")
                        val_text = ""
                        if ctype == "s":
                            v_el = c_el.find(f"{{{NS_SS}}}v")
                            if v_el is not None and v_el.text and v_el.text.isdigit():
                                s_idx = int(v_el.text)
                                if 0 <= s_idx < len(shared_strings):
                                    val_text = shared_strings[s_idx]
                        elif ctype == "inlineStr":
                            val_text = "".join(t.text or "" for t in c_el.findall(f".//{{{NS_SS}}}t"))
                        elif ctype == "b":
                            v_el = c_el.find(f"{{{NS_SS}}}v")
                            if v_el is not None and v_el.text is not None:
                                val_text = "TRUE" if v_el.text == "1" else "FALSE"
                        else:
                            v_el = c_el.find(f"{{{NS_SS}}}v")
                            if v_el is not None and v_el.text is not None:
                                val_text = v_el.text

                        row_map[col_idx] = val_text
                        if val_text and col_idx + 1 > max_col_seen:
                            max_col_seen = col_idx + 1

                    if row_map:
                        raw_rows.append((max(row_map.keys()) + 1, [row_map.get(i, "") for i in range(max(row_map.keys()) + 1)]))
                    else:
                        raw_rows.append((0, []))

                width = max(max_col_seen, 1)
                normalized_rows = [
                    r + [""] * (width - len(r)) for _, r in raw_rows
                ]
                # Trim trailing completely empty rows
                while normalized_rows and not any(normalized_rows[-1]):
                    normalized_rows.pop()

                sheets.append({
                    "name": sname,
                    "rows": normalized_rows,
                    "total_rows": total_rows,
                    "truncated": total_rows > max_rows,
                })

            return {"preview_type": "xlsx", "sheets": sheets}
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"Unable to read Excel workbook: {exc}")


def parse_zip(file_path: str, max_entries: int = 500) -> Dict[str, Any]:
    """List contents of a .zip archive."""
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            infos = zf.infolist()
            entries = [
                {
                    "filename": info.filename,
                    "file_size": info.file_size,
                    "compress_size": info.compress_size,
                    "is_dir": info.is_dir(),
                }
                for info in infos[:max_entries]
            ]
            return {
                "preview_type": "zip",
                "total_entries": len(infos),
                "entries": entries,
                "truncated": len(infos) > max_entries,
            }
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"Unable to read zip archive: {exc}")


def read_office_media(file_path: str, part_path: str) -> Tuple[bytes, str]:
    """Safely extract an embedded image from a .pptx or .docx archive."""
    norm = posixpath.normpath((part_path or "").replace("\\", "/").lstrip("/"))
    if ".." in norm.split("/") or not (norm.startswith("ppt/media/") or norm.startswith("word/media/")):
        raise ValueError("Invalid media path.")

    ext = posixpath.splitext(norm)[1].lower()
    if ext not in BROWSER_IMAGE_EXTS:
        raise ValueError("Unsupported media format.")

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if norm not in zf.namelist():
                raise ValueError("Embedded media not found.")
            data = zf.read(norm)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"Unable to read embedded media: {exc}")

    mimetype = MEDIA_MIMETYPES.get(ext) or mimetypes.guess_type(norm)[0] or "application/octet-stream"
    return data, mimetype
