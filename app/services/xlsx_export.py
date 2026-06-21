"""
XLSX exporter — patches the official NEAA `Form-DP-10` workbook with the
data this system has collected.

Why raw ZIP/XML patching instead of openpyxl save-as:
  An XLSX is a ZIP of XML files. openpyxl's `load_workbook` + `save` cycle
  rewrites every part of the archive and drops modern extensions
  (conditional formatting extLst, data validation extLst, DrawingML
  shapes), structured-table internals, and sometimes the workbook's
  calcChain. The result opens with a "we found a problem with some
  content" repair dialog or refuses to open at all.

  Instead, we open the template as a ZIP, parse only the worksheet
  XMLs we need to modify, edit specific `<c r="...">` cell elements
  in place, and write everything else back unchanged. The official
  formulas, formatting, validation, macros (if any), and named tables
  are preserved verbatim.

What we fill:
  - Sheet `Q точки`: per-Q-indicator score (col L) and justification (col N)
  - Sheet `1. Първични данни на ДП`: per-N-indicator value column
"""
from __future__ import annotations
import io
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from ..config import GENERATED_DIR


# ---- Constants ----

Q_POINTS_SHEET = "Q точки"
PRIMARY_SHEET = "1. Първични данни на ДП"

# Columns on the Q точки sheet (header at row 7, first Q at row 8)
Q_CODE_COL = "J"            # source: read the Q-code from this column
Q_SCORE_COL = "L"           # target: write the numeric score here
Q_JUSTIFICATION_COL = "N"   # target: write the prose justification here
Q_FIRST_ROW = 8
Q_LAST_ROW = 80

# Namespaces
SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
ET.register_namespace("", SS_NS)


def fill_form(
    template_path: Path,
    rows: list[dict[str, Any]],
    q_scores: dict[str, dict[str, Any]],
    header_fields: dict[str, str] | None = None,
    report: dict[str, Any] | None = None,
) -> Path:
    """Patch the template and return the path to the filled workbook."""
    if not template_path.exists():
        raise FileNotFoundError(f"XLSX template not found: {template_path}")

    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = GENERATED_DIR / f"sar_form_{uuid.uuid4().hex[:8]}.xlsx"

    # Byte-for-byte copy first so we can patch in place
    shutil.copyfile(template_path, out_path)

    with zipfile.ZipFile(out_path, "r") as zin:
        names = zin.namelist()
        # Resolve sheet name → internal XML path
        sheet_path_by_name = _resolve_sheet_paths(zin)

        # Build new {path: bytes} dict for any file we modify
        replacements: dict[str, bytes] = {}

        try:
            shared_xml = zin.read("xl/sharedStrings.xml").decode("utf-8")
        except KeyError:
            shared_xml = ""
        shared_strings = _load_shared_strings(shared_xml)

        if Q_POINTS_SHEET in sheet_path_by_name:
            sheet_xml = zin.read(sheet_path_by_name[Q_POINTS_SHEET]).decode("utf-8")
            patched = _patch_q_points(sheet_xml, shared_strings, q_scores)
            if patched is not None:
                replacements[sheet_path_by_name[Q_POINTS_SHEET]] = patched.encode("utf-8")

        if PRIMARY_SHEET in sheet_path_by_name:
            sheet_xml = zin.read(sheet_path_by_name[PRIMARY_SHEET]).decode("utf-8")
            patched = _patch_primary_data(sheet_xml, shared_strings, rows)
            if patched is not None:
                replacements[sheet_path_by_name[PRIMARY_SHEET]] = patched.encode("utf-8")

        # ---- Header fields (programme name, institution, field) on Т-4.1. ----
        if "Т-4.1." in sheet_path_by_name and header_fields:
            t41_path = sheet_path_by_name["Т-4.1."]
            t41_xml = replacements.get(t41_path)
            t41_xml = t41_xml.decode("utf-8") if t41_xml else zin.read(t41_path).decode("utf-8")
            # Input cells on Т-4.1. live in column D (merged with E). Above each
            # input is a tooltip row in D5/D7/D9/D11 describing what goes there.
            t41_xml = _write_string_cells(t41_xml, [
                ("D4", header_fields.get("programme_name", "")),
                ("D8", header_fields.get("field_code", "")),
                ("D10", header_fields.get("institution", "")),
            ])
            replacements[t41_path] = t41_xml.encode("utf-8")

        # ---- Override the visible Стойност column on the Т-4.1. sheet ----
        # The form's display table on Т-4.1. uses a mix of mechanisms to read
        # each N-value: some via nN<code> defined names (only 17 exist), some
        # via Bulgarian-language defined names (e.g. `брДокторанти`), some via
        # structured-table references. Rather than chase all of those, we
        # overwrite the visible cell (column E) on Т-4.1. directly with a
        # scalar. The user sees the right number; downstream sheets that
        # read Т-4.1.!E pick up the scalar via their existing formulas.
        if "Т-4.1." in sheet_path_by_name:
            t41_path = sheet_path_by_name["Т-4.1."]
            t41_xml = replacements.get(t41_path)
            t41_xml = t41_xml.decode("utf-8") if t41_xml else zin.read(t41_path).decode("utf-8")
            t41_xml = _patch_t41_stoynost(t41_xml, shared_strings, rows)
            replacements[t41_path] = t41_xml.encode("utf-8")

        # Force Excel to recalculate all formulas on open. Without this, sheets
        # that pull from our patched cells via formulas keep showing the
        # template's stale cached values (0.00 / 0%).
        wb_xml = zin.read("xl/workbook.xml").decode("utf-8")
        wb_patched = _force_full_recalc_on_open(wb_xml)
        if wb_patched != wb_xml:
            replacements["xl/workbook.xml"] = wb_patched.encode("utf-8")

        # Drop calcChain.xml — it lists every formula cell with a stale order;
        # removing it makes Excel rebuild it cleanly using the recalc above.
        if "xl/calcChain.xml" in names:
            replacements["xl/calcChain.xml"] = b""  # sentinel: drop entirely

        # ---- Append AI-generated content as new sheets ----
        # The official template has 28 sheets of NEAA structure. We add our
        # generated content as additional sheets at the end so reviewers see
        # the AI's analytical output (narratives, SWOT, action plan, insights,
        # score suggestions, validation) alongside the structural data.
        if report:
            ai_sheets = _build_ai_sheets(report)
            if ai_sheets:
                _append_sheets(
                    replacements=replacements,
                    original_zip=zin,
                    sheets_to_add=ai_sheets,
                )

        # Strip cached <v>...</v> values from every formula cell in EVERY
        # sheet, including the ones we already patched. The patched cells
        # (Q-score numbers, justification strings) don't contain <f>, so the
        # strip leaves them alone. Without this, sheets that pull from our
        # source cells via formulas keep showing the template's stale
        # cached 0.00 / 0% / empty values until F9 is pressed.
        for sheet_name, sheet_path in sheet_path_by_name.items():
            if sheet_path in replacements:
                # Already patched; strip caches from the patched XML too
                sheet_xml = replacements[sheet_path].decode("utf-8")
            else:
                sheet_xml = zin.read(sheet_path).decode("utf-8")
            stripped = _strip_formula_caches(sheet_xml)
            if stripped != sheet_xml or sheet_path not in replacements:
                if stripped != sheet_xml:
                    replacements[sheet_path] = stripped.encode("utf-8")

    if replacements:
        _rewrite_zip(out_path, replacements)

    return out_path


# ---------------------------------------------------------------------------
# ZIP / sheet plumbing
# ---------------------------------------------------------------------------

def _resolve_sheet_paths(zin: zipfile.ZipFile) -> dict[str, str]:
    """Return {sheet display name: xl/worksheets/sheetN.xml}."""
    workbook = ET.fromstring(zin.read("xl/workbook.xml"))
    rels = ET.fromstring(zin.read("xl/_rels/workbook.xml.rels"))
    rel_target = {r.get("Id"): r.get("Target") for r in rels.findall(f"{{{PKG_REL_NS}}}Relationship")}

    by_name: dict[str, str] = {}
    sheets_el = workbook.find(f"{{{SS_NS}}}sheets")
    if sheets_el is None:
        return by_name
    for sheet in sheets_el.findall(f"{{{SS_NS}}}sheet"):
        rid = sheet.get(f"{{{REL_NS}}}id")
        name = sheet.get("name")
        target = rel_target.get(rid, "")
        # Targets are typically "worksheets/sheet1.xml" — normalise to full path
        if target.startswith("/"):
            full = target.lstrip("/")
        else:
            full = f"xl/{target}"
        by_name[name] = full
    return by_name


def _rewrite_zip(out_path: Path, replacements: dict[str, bytes]) -> None:
    """Rebuild the ZIP, swapping in the patched files, preserving everything else.
    An empty-bytes value in `replacements` means "drop this entry entirely";
    its matching <Override> in [Content_Types].xml is also stripped.
    New entries added via replacements but not present in the original ZIP
    are appended at the end.
    """
    drop = {name for name, data in replacements.items() if data == b""}

    # Resolve [Content_Types].xml: start from the patched version if any,
    # else the original. Then apply dropped-override removal on top.
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    with zipfile.ZipFile(out_path, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        original_names = set(zin.namelist())

        # Build the final [Content_Types].xml
        if "[Content_Types].xml" in replacements:
            ct_xml = replacements["[Content_Types].xml"].decode("utf-8")
        else:
            ct_xml = zin.read("[Content_Types].xml").decode("utf-8")
        for dropped in drop:
            ct_xml = re.sub(
                rf'<Override\s+PartName="/{re.escape(dropped)}"[^/]*/>',
                "",
                ct_xml,
            )
        replacements["[Content_Types].xml"] = ct_xml.encode("utf-8")

        # Pass 1: write everything from the original, with replacements applied
        written: set[str] = set()
        for item in zin.infolist():
            if item.filename in drop:
                continue
            data = replacements.get(item.filename)
            if data is None:
                data = zin.read(item.filename)
            zout.writestr(item, data)
            written.add(item.filename)

        # Pass 2: write any NEW entries that weren't in the original
        for name, data in replacements.items():
            if name in written or data == b"":
                continue
            zout.writestr(name, data)

    tmp.replace(out_path)


_FULL_CELL_RE = re.compile(r"<c\b[^>]*>(?:(?!</c>).)*?</c>", re.DOTALL)


def _patch_t41_stoynost(
    sheet_xml: str,
    shared_strings: list[str],
    rows: list[dict[str, Any]],
) -> str:
    """
    On the Т-4.1. sheet, walk every row. For each row whose F column holds an
    N-code we have a value for, overwrite the E column cell with that value
    (scaled by 0.01 when the row's unit is "%", since Excel's `0.00%` format
    multiplies the stored value by 100 for display).
    """
    # Index our rows by stripped indicator code
    rows_by_code: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = (r.get("indicator") or "").strip().rstrip(".")
        if code:
            rows_by_code[code] = r

    # First pass: build {row_num: f_text} from cells in column F
    row_to_code: dict[int, str] = {}
    for m in _FULL_CELL_RE.finditer(sheet_xml):
        cell = m.group(0)
        ref_m = re.search(r'r="([A-Z]+)(\d+)"', cell)
        if not ref_m or ref_m.group(1) != "F":
            continue
        row = int(ref_m.group(2))
        text = _cell_text(m, shared_strings)
        if text and text.startswith("N"):
            row_to_code[row] = text.rstrip(".")

    if not row_to_code:
        return sheet_xml

    # Second pass: overwrite E<row> cells
    def _replace_cell(m: re.Match) -> str:
        cell = m.group(0)
        ref_m = re.search(r'r="([A-Z]+)(\d+)"', cell)
        if not ref_m or ref_m.group(1) != "E":
            return cell
        row = int(ref_m.group(2))
        code = row_to_code.get(row)
        if not code:
            return cell
        data = rows_by_code.get(code)
        if not data or data.get("value") is None:
            return cell
        value = data["value"]
        # Percent unit → divide by 100 so Excel's % format renders correctly
        if data.get("unit") == "%":
            try:
                value = float(value) / 100.0
            except (TypeError, ValueError):
                pass
        try:
            num = float(value)
            num_str = str(int(num)) if num.is_integer() else f"{num:g}"
        except (TypeError, ValueError):
            return cell
        style_m = re.search(r'\s+s="\d+"', cell)
        style = style_m.group(0) if style_m else ""
        return f'<c r="E{row}"{style}><v>{num_str}</v></c>'

    sheet_xml = _FULL_CELL_RE.sub(_replace_cell, sheet_xml)
    # Also handle self-closing cells
    self_close_re = re.compile(r'<c\b[^>]*r="E\d+"[^>]*/>')
    sheet_xml = self_close_re.sub(_replace_cell, sheet_xml)
    return sheet_xml


# Defined-name targets look like:  'Станд. 1.'!$L$8   or   Sheet1!$A$1
_DEFINED_NAME_TARGET_RE = re.compile(r"^'?([^'!]+?)'?!\$?([A-Z]+)\$?(\d+)$")


def _parse_defined_names(workbook_xml: str) -> dict[str, tuple[str, str]]:
    """
    Return {name: (sheet_name, cell_ref)} for every <definedName> whose target
    is a single absolute cell. Names with range targets or formula targets are
    ignored.
    """
    out: dict[str, tuple[str, str]] = {}
    pattern = re.compile(
        r'<definedName[^>]*\bname="([^"]+)"[^>]*>([^<]*)</definedName>',
        re.DOTALL,
    )
    for m in pattern.finditer(workbook_xml):
        name = m.group(1)
        target = m.group(2).strip()
        ref = _DEFINED_NAME_TARGET_RE.match(target)
        if not ref:
            continue
        sheet_name = ref.group(1)
        cell_ref = f"{ref.group(2)}{ref.group(3)}"
        out[name] = (sheet_name, cell_ref)
    return out


def _write_string_cells(sheet_xml: str, writes: list[tuple[str, str]]) -> str:
    """Replace specific cells with inline-string values, preserving style."""
    targets = {ref: text for ref, text in writes if text}
    if not targets:
        return sheet_xml

    def _replace_cell(m: re.Match) -> str:
        cell = m.group(0)
        ref_m = re.search(r'r="([A-Z]+\d+)"', cell)
        if not ref_m or ref_m.group(1) not in targets:
            return cell
        text = targets[ref_m.group(1)]
        style_m = re.search(r'\s+s="\d+"', cell)
        style = style_m.group(0) if style_m else ""
        escaped = _xml_escape(text)
        return f'<c r="{ref_m.group(1)}"{style} t="inlineStr"><is><t xml:space="preserve">{escaped}</t></is></c>'

    sheet_xml = _FULL_CELL_RE.sub(_replace_cell, sheet_xml)
    self_close_re = re.compile(r'<c\b[^>]*/>')
    sheet_xml = self_close_re.sub(_replace_cell, sheet_xml)
    return sheet_xml


def _write_scalar_cells(sheet_xml: str, writes: list[tuple[str, Any]]) -> str:
    """
    Replace specific cells with scalar numeric values, regardless of what they
    held before (formula, empty, shared string). Inserts the cell if missing.
    """
    targets = {ref: value for ref, value in writes}

    def _coerce(value: Any) -> str | None:
        try:
            f = float(value)
        except (TypeError, ValueError):
            return None
        return str(int(f)) if f.is_integer() else str(f)

    def _replace_cell(m: re.Match) -> str:
        cell = m.group(0)
        ref_m = re.search(r'r="([A-Z]+\d+)"', cell)
        if not ref_m or ref_m.group(1) not in targets:
            return cell
        num_str = _coerce(targets[ref_m.group(1)])
        if num_str is None:
            return cell
        style_m = re.search(r'\s+s="\d+"', cell)
        style = style_m.group(0) if style_m else ""
        return f'<c r="{ref_m.group(1)}"{style}><v>{num_str}</v></c>'

    # Match both paired and self-closing cells
    paired_re = re.compile(r"<c\b[^>]*>(?:(?!</c>).)*?</c>", re.DOTALL)
    self_close_re = re.compile(r"<c\b[^>]*/>")

    sheet_xml = paired_re.sub(_replace_cell, sheet_xml)
    sheet_xml = self_close_re.sub(_replace_cell, sheet_xml)
    return sheet_xml


def _strip_formula_caches(sheet_xml: str) -> str:
    """
    Remove cached <v>...</v> elements from cells that contain an <f> formula
    (either paired <f>...</f> or self-closing <f .../>). Excel will then have
    no choice but to recompute them on open.
    """
    def _repl(m: re.Match) -> str:
        cell = m.group(0)
        if "<f" not in cell:
            return cell
        # Match both <v>...</v> and self-closing <v/>
        cell = re.sub(r"<v\b[^>]*/>", "", cell)
        cell = re.sub(r"<v\b[^>]*>.*?</v>", "", cell, flags=re.DOTALL)
        return cell

    return _FULL_CELL_RE.sub(_repl, sheet_xml)


def _force_full_recalc_on_open(workbook_xml: str) -> str:
    """
    Set `fullCalcOnLoad="1"` on the workbook's <calcPr> element so Excel
    recomputes every formula when the file is opened. Creates the element
    if missing.
    """
    # If a <calcPr ... /> exists, ensure fullCalcOnLoad="1" is set
    def _set_attr(match: re.Match) -> str:
        tag = match.group(0)
        if 'fullCalcOnLoad=' in tag:
            return re.sub(r'fullCalcOnLoad="[^"]*"', 'fullCalcOnLoad="1"', tag)
        # Insert before the closing /> or >
        if tag.endswith("/>"):
            return tag[:-2] + ' fullCalcOnLoad="1"/>'
        return tag[:-1] + ' fullCalcOnLoad="1">'

    if re.search(r"<calcPr\b[^>]*/?>", workbook_xml):
        return re.sub(r"<calcPr\b[^>]*/?>", _set_attr, workbook_xml, count=1)

    # No calcPr element — insert one before </workbook>
    return workbook_xml.replace(
        "</workbook>",
        '<calcPr fullCalcOnLoad="1" calcMode="auto"/></workbook>',
    )


# ---------------------------------------------------------------------------
# Q точки sheet — write Q-score (number) and justification (inline string)
# ---------------------------------------------------------------------------

# Match a single cell element. The XML has many variants:
#   <c r="L8" s="42"/>                                  (empty, just style)
#   <c r="L8" s="42"><v>7</v></c>                       (number)
#   <c r="L8" s="42" t="s"><v>3</v></c>                 (shared string idx)
#   <c r="L8" t="inlineStr"><is><t>foo</t></is></c>     (inline string)
_CELL_RE = re.compile(
    r'(<c\b[^>]*?r="([A-Z]+)(\d+)"[^>]*?)(?:(/>)|(>(?:(?!</c>).)*</c>))',
    re.DOTALL,
)


def _patch_q_points(
    sheet_xml: str,
    shared_strings: list[str],
    q_scores: dict[str, dict[str, Any]],
) -> str | None:
    """
    Walk every cell. When we see a cell in the Q-code column whose value is a
    Q-code we know, set the matching cells in the score and justification
    columns on the same row.
    """
    # First pass: extract Q-codes by row.
    row_to_qcode: dict[int, str] = {}
    for m in _CELL_RE.finditer(sheet_xml):
        col = m.group(2)
        row = int(m.group(3))
        if col != Q_CODE_COL or not (Q_FIRST_ROW <= row <= Q_LAST_ROW):
            continue
        text = _cell_text(m, shared_strings)
        if text and text.startswith("Q"):
            row_to_qcode[row] = text.rstrip(".")

    if not row_to_qcode:
        return None

    # Second pass: replace cells in the score/justification columns whose row matches.
    def _replace_cell(m: re.Match) -> str:
        col = m.group(2)
        row = int(m.group(3))
        if row not in row_to_qcode:
            return m.group(0)
        code = row_to_qcode[row]
        entry = q_scores.get(code) or q_scores.get(code + ".") or {}

        if col == Q_SCORE_COL and entry.get("score") is not None:
            return _set_number(m, entry["score"])
        if col == Q_JUSTIFICATION_COL and entry.get("justification"):
            return _set_inline_string(m, str(entry["justification"]))
        return m.group(0)

    return _CELL_RE.sub(_replace_cell, sheet_xml)


# ---------------------------------------------------------------------------
# Primary-data sheet — write N-indicator values
# ---------------------------------------------------------------------------

def _patch_primary_data(
    sheet_xml: str,
    shared_strings: list[str],
    rows: list[dict[str, Any]],
) -> str | None:
    """
    Find the header row (look for a cell whose text is one of
    {Индикатор, Показател, N}) and the value-column header (Стойност / Value),
    then write each N-indicator value into the right (row, column) cell.
    """
    cell_text: dict[tuple[int, str], str] = {}
    for m in _CELL_RE.finditer(sheet_xml):
        col, row = m.group(2), int(m.group(3))
        cell_text[(row, col)] = _cell_text(m, shared_strings)

    # Find header row + indicator/value columns.
    # Indicator header is "Индикатор" / "Показател" / "N"; value header is any
    # cell whose lowercased text contains "стойност" or "value" (so it accepts
    # the official form's "nСтойност" prefix).
    def _looks_indicator(s: str) -> bool:
        n = s.strip().lower()
        return n in ("индикатор", "показател", "n", "n индикатор")

    def _looks_value(s: str) -> bool:
        n = s.strip().lower()
        return "стойност" in n or n == "value" or n == "n стойност"

    indicator_col, value_col, header_row = None, None, None
    # First find the indicator-column header
    for (row, col), text in sorted(cell_text.items()):
        if _looks_indicator(text):
            header_row = row
            indicator_col = col
            break
    # Then look for the value-column header on the same row
    if header_row is not None:
        for (row, col), text in cell_text.items():
            if row == header_row and _looks_value(text):
                value_col = col
                break

    if not (indicator_col and value_col and header_row):
        return None

    # Build {N-code: value}
    by_code = {(r.get("indicator") or "").strip().rstrip("."): r.get("value") for r in rows}

    # Map row → N-code for rows below the header
    row_to_value: dict[int, Any] = {}
    for (row, col), text in cell_text.items():
        if col != indicator_col or row <= header_row:
            continue
        code = text.strip().rstrip(".")
        if code in by_code and by_code[code] is not None:
            row_to_value[row] = by_code[code]

    if not row_to_value:
        return None

    def _replace_cell(m: re.Match) -> str:
        col = m.group(2)
        row = int(m.group(3))
        if col != value_col or row not in row_to_value:
            return m.group(0)
        return _set_number(m, row_to_value[row])

    return _CELL_RE.sub(_replace_cell, sheet_xml)


# ---------------------------------------------------------------------------
# Cell-level helpers
# ---------------------------------------------------------------------------

def _load_shared_strings(shared_xml: str) -> list[str]:
    if not shared_xml:
        return []
    strings: list[str] = []
    root = ET.fromstring(shared_xml)
    for si in root.findall(f"{{{SS_NS}}}si"):
        # A shared string item may be a single <t> or rich text with multiple <r><t>...</t></r>
        parts: list[str] = []
        for t in si.iter(f"{{{SS_NS}}}t"):
            parts.append(t.text or "")
        strings.append("".join(parts))
    return strings


def _cell_text(m: re.Match, shared_strings: list[str]) -> str:
    """Resolve any cell match to its display text. Works with both _CELL_RE
    (groups 1,5) and _FULL_CELL_RE (group 0 only)."""
    full = m.group(0)
    open_tag_m = re.match(r"(<c\b[^>]*>)", full)
    if not open_tag_m:
        return ""
    tag = open_tag_m.group(1)
    inner = full[len(tag):-len("</c>")] if full.endswith("</c>") else ""
    if not inner:
        return ""
    if 't="s"' in tag:
        v = re.search(r"<v>(\d+)</v>", inner)
        if v:
            idx = int(v.group(1))
            if 0 <= idx < len(shared_strings):
                return shared_strings[idx].strip()
        return ""
    if 't="inlineStr"' in tag or 't="str"' in tag:
        t = re.search(r"<t[^>]*>(.*?)</t>", inner, re.DOTALL)
        return _xml_unescape(t.group(1)).strip() if t else ""
    v = re.search(r"<v>(.*?)</v>", inner, re.DOTALL)
    return v.group(1).strip() if v else ""


# ---------------------------------------------------------------------------
# Appending new sheets (raw XML, no openpyxl save-cycle risk)
# ---------------------------------------------------------------------------

_SHEET_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
_SHEET_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"


def _col_letter(n: int) -> str:
    """1=A, 26=Z, 27=AA, ..."""
    result = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def _make_sheet_xml(rows: list[list[Any]]) -> str:
    """Build a worksheet XML with inline strings / numbers. No styles, no
    formulas. Each input row is a list of cell values; None or '' cells are
    skipped."""
    body_lines: list[str] = []
    for r_idx, row in enumerate(rows, start=1):
        row_cells: list[str] = []
        for c_idx, val in enumerate(row, start=1):
            if val is None or (isinstance(val, str) and val == ""):
                continue
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, bool):
                row_cells.append(f'<c r="{ref}"><v>{1 if val else 0}</v></c>')
            elif isinstance(val, (int, float)):
                num = val if isinstance(val, int) else (int(val) if float(val).is_integer() else val)
                row_cells.append(f'<c r="{ref}"><v>{num}</v></c>')
            else:
                escaped = _xml_escape(str(val))
                row_cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escaped}</t></is></c>'
                )
        if row_cells:
            body_lines.append(f'<row r="{r_idx}">{"".join(row_cells)}</row>')
    body = "".join(body_lines)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheetData>{body}</sheetData>'
        '</worksheet>'
    )


def _append_sheets(
    replacements: dict[str, bytes],
    original_zip: zipfile.ZipFile,
    sheets_to_add: list[tuple[str, str]],
) -> None:
    """
    Add new sheets to the workbook by emitting fresh sheetN.xml files and
    updating workbook.xml, the workbook rels file, and [Content_Types].xml.

    sheets_to_add: [(display_name, sheet_xml_content)]
    """
    if not sheets_to_add:
        return

    # Read current state of the three manifest files (use patched versions if
    # we've already touched them in this run).
    def _get(name: str) -> str:
        if name in replacements:
            return replacements[name].decode("utf-8")
        return original_zip.read(name).decode("utf-8")

    wb_xml = _get("xl/workbook.xml")
    rels_xml = _get("xl/_rels/workbook.xml.rels")
    ct_xml = _get("[Content_Types].xml")

    # Allocate fresh IDs that don't collide with existing ones
    existing_sheet_ids = [int(m) for m in re.findall(r'\bsheetId="(\d+)"', wb_xml)]
    existing_rids = [int(m) for m in re.findall(r'\bId="rId(\d+)"', rels_xml)]
    existing_sheet_files = [
        m.group(1) for p in original_zip.namelist()
        for m in [re.match(r"xl/worksheets/sheet(\d+)\.xml$", p)]
        if m
    ]
    next_sheet_num = (max(int(s) for s in existing_sheet_files) if existing_sheet_files else 0) + 1
    next_sheet_id = (max(existing_sheet_ids) if existing_sheet_ids else 0) + 1
    next_rid = (max(existing_rids) if existing_rids else 0) + 1

    new_sheet_elements: list[str] = []
    new_rel_elements: list[str] = []
    new_ct_overrides: list[str] = []

    for display_name, sheet_xml in sheets_to_add:
        sheet_num = next_sheet_num
        sheet_id = next_sheet_id
        rid = next_rid
        next_sheet_num += 1
        next_sheet_id += 1
        next_rid += 1

        sheet_path = f"xl/worksheets/sheet{sheet_num}.xml"
        replacements[sheet_path] = sheet_xml.encode("utf-8")

        escaped_name = _xml_escape(display_name)[:31]  # Excel name limit
        new_sheet_elements.append(
            f'<sheet name="{escaped_name}" sheetId="{sheet_id}" r:id="rId{rid}"/>'
        )
        new_rel_elements.append(
            f'<Relationship Id="rId{rid}" Type="{_SHEET_REL_TYPE}" '
            f'Target="worksheets/sheet{sheet_num}.xml"/>'
        )
        new_ct_overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{sheet_num}.xml" '
            f'ContentType="{_SHEET_CT}"/>'
        )

    # Inject into manifest files
    wb_xml = wb_xml.replace("</sheets>", "".join(new_sheet_elements) + "</sheets>")
    rels_xml = rels_xml.replace("</Relationships>", "".join(new_rel_elements) + "</Relationships>")
    ct_xml = ct_xml.replace("</Types>", "".join(new_ct_overrides) + "</Types>")

    replacements["xl/workbook.xml"] = wb_xml.encode("utf-8")
    replacements["xl/_rels/workbook.xml.rels"] = rels_xml.encode("utf-8")
    replacements["[Content_Types].xml"] = ct_xml.encode("utf-8")


def _build_ai_sheets(report: dict[str, Any]) -> list[tuple[str, str]]:
    """Build the AI-generated sheets from a pipeline run result."""
    sheets: list[tuple[str, str]] = []

    # 1) Executive summary
    exec_summary = report.get("executive_summary") or ""
    metrics = report.get("metrics", {}) or {}
    cfg = report.get("config", {}) or {}
    exec_rows: list[list[Any]] = [
        ["AI-GENERATED EXECUTIVE SUMMARY"],
        [""],
        ["Programme", cfg.get("programme_name", "")],
        ["Institution", cfg.get("institution", "")],
        ["Field", cfg.get("field_code", "")],
        ["Period", cfg.get("period", "")],
        ["Programme score", metrics.get("programme_score") or metrics.get("weighted_quality_score")],
        ["N-indicators", metrics.get("n_indicator_count")],
        ["Q-indicators", metrics.get("q_indicator_count")],
        [""],
        ["Executive summary:"],
        [exec_summary],
    ]
    sheets.append(("AI · Executive summary", _make_sheet_xml(exec_rows)))

    # 2) Per-Q narratives
    sections = report.get("sections") or []
    narrative_rows: list[list[Any]] = [
        ["Standard", "Criterion", "Q-code", "Q-description", "Score", "Compliance", "Narrative", "Justification"],
    ]
    for sec in sections:
        for crit in sec.get("criteria", []):
            for q in crit.get("q_blocks", []):
                narrative_rows.append([
                    f"{sec['standard']}. {sec.get('title','')}",
                    crit.get("criterion", ""),
                    q.get("q_code", ""),
                    q.get("q_description", ""),
                    q.get("q_score", ""),
                    q.get("compliance_band", ""),
                    q.get("narrative", ""),
                    q.get("justification", ""),
                ])
    sheets.append(("AI · Q-narratives", _make_sheet_xml(narrative_rows)))

    # 3) SWOT
    swot = report.get("swot") or {}
    swot_rows: list[list[Any]] = [["AI-GENERATED SWOT ANALYSIS"], [""]]
    for key, label in (("strengths", "Strengths"), ("weaknesses", "Weaknesses"),
                       ("opportunities", "Opportunities"), ("threats", "Threats")):
        swot_rows.append([label])
        for item in swot.get(key, []):
            swot_rows.append(["", item])
        swot_rows.append([""])
    sheets.append(("AI · SWOT", _make_sheet_xml(swot_rows)))

    # 4) Action plan
    plan = report.get("action_plan") or []
    plan_rows: list[list[Any]] = [
        ["ID", "Type", "Standard", "Criterion", "Q-code", "Priority", "Issue", "Action", "Owner", "Deadline", "KPI"],
    ]
    for item in plan:
        plan_rows.append([
            item.get("id", ""),
            item.get("type", "per_q"),
            item.get("standard", ""),
            item.get("criterion", ""),
            item.get("q_code", ""),
            item.get("priority", ""),
            item.get("issue", ""),
            item.get("action", ""),
            item.get("owner", ""),
            item.get("deadline", ""),
            item.get("kpi", ""),
        ])
    sheets.append(("AI · Action plan", _make_sheet_xml(plan_rows)))

    # 5) Score suggestions
    suggestions = report.get("score_suggestions") or {}
    sug_rows: list[list[Any]] = [
        ["Q-code", "Current score", "AI-suggested score", "Δ", "Agreement", "Reasoning"],
    ]
    for code, sug in sorted(suggestions.items()):
        sug_rows.append([
            code,
            sug.get("current_score", ""),
            sug.get("suggested_score") if sug.get("suggested_score") is not None else "",
            sug.get("delta", ""),
            sug.get("agreement", ""),
            sug.get("reasoning", ""),
        ])
    sheets.append(("AI · Score suggestions", _make_sheet_xml(sug_rows)))

    # 6) Insights
    insights = report.get("insights") or []
    ins_rows: list[list[Any]] = [
        ["Severity", "Category", "Title", "Detail", "Related codes"],
    ]
    for it in insights:
        ins_rows.append([
            it.get("severity", ""),
            it.get("category", ""),
            it.get("title", ""),
            it.get("detail", ""),
            ", ".join(it.get("related_codes", [])),
        ])
    sheets.append(("AI · Insights", _make_sheet_xml(ins_rows)))

    # 7) Validation
    val_issues = report.get("validation_issues") or []
    val_rows: list[list[Any]] = [["Severity", "Indicator", "Message"]]
    for issue in val_issues:
        val_rows.append([
            issue.get("severity", ""),
            issue.get("indicator", "") or "",
            issue.get("message", ""),
        ])
    sheets.append(("AI · Validation", _make_sheet_xml(val_rows)))

    return sheets


def _xml_unescape(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&"))


def _xml_escape(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;")
             .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def _strip_type_attr(open_tag: str) -> str:
    """Remove t="..." from a cell open tag, since we're rewriting its content type."""
    return re.sub(r'\s+t="[^"]*"', "", open_tag)


def _set_number(m: re.Match, value: Any) -> str:
    """Rewrite a cell to hold a numeric value, preserving the style attribute."""
    open_tag = _strip_type_attr(m.group(1))
    try:
        # Use Excel's preferred numeric serialisation
        if isinstance(value, bool):
            num = 1 if value else 0
        else:
            num = float(value)
            if num.is_integer():
                num = int(num)
    except (TypeError, ValueError):
        return m.group(0)
    return f"{open_tag}><v>{num}</v></c>"


def _set_inline_string(m: re.Match, text: str) -> str:
    """Rewrite a cell to hold an inline string, preserving the style attribute."""
    open_tag = _strip_type_attr(m.group(1)).rstrip(">") + ' t="inlineStr">'
    escaped = _xml_escape(text)
    return f'{open_tag}<is><t xml:space="preserve">{escaped}</t></is></c>'
