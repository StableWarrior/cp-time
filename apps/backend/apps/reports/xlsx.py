"""Populate the supplied OOXML template without redesigning its two official forms."""

import re
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from math import ceil
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from apps.calculations.engine import MICRO

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
DOC_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
CUSTOM = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
VT = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
TEMPLATE = Path(__file__).with_name("templates") / "official.xlsx"
MONTHS = "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split()


def tag(name):
    return f"{{{MAIN}}}{name}"


def xml(element):
    return ET.tostring(element, encoding="utf-8", xml_declaration=False)


def package_xml(element, namespace):
    # Keep the template's default namespace for the OPC package manifests.
    # A namespace-prefixed Types root is rejected by the OpenXML package reader.
    element = deepcopy(element)
    for node in element.iter():
        node.tag = node.tag.removeprefix(f"{{{namespace}}}")
    element.set("xmlns", namespace)
    return xml(element)


def replace_element(source, name, element):
    # Preserve root namespaces, printer settings, column widths and extensions.
    pattern = rb"<" + name.encode() + rb"(?:\s[^>]*)?(?:/>|>.*?</" + name.encode() + rb">)"
    value, count = re.subn(pattern, lambda _: xml(element), source, count=1, flags=re.S)
    if count != 1:
        raise ValueError(f"Official template element missing: {name}")
    return value


def column(number):
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def safe_text(value):
    # OOXML escapes: literal escape sequences and XML control characters.
    value = re.sub(r"(_x[0-9A-Fa-f]{4}_)", lambda m: "_x005F_" + m[1][1:], str(value))
    return re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", lambda m: f"_x{ord(m[0]):04X}_", value
    )


def short_name(value):
    parts = value.split()
    if len(parts) == 2 and re.fullmatch(r"(?:[^\W\d_]\.)+", parts[1]):
        return value
    return parts[0] + " " + "".join(part[0] + "." for part in parts[1:]) if parts else ""


class ReportWorkbook:
    def __init__(self, preview):
        with ZipFile(TEMPLATE) as archive:
            self.parts = {name: archive.read(name) for name in archive.namelist()}
        self.preview = preview
        self.strings = ET.fromstring(self.parts["xl/sharedStrings.xml"])
        self.templates = {
            number: ET.fromstring(self.parts[f"xl/worksheets/sheet{number}.xml"])
            for number in [1, 2]
        }
        self.original_rows = {
            number: {int(row.get("r")): row for row in sheet.find(tag("sheetData"))}
            for number, sheet in self.templates.items()
        }
        self.included = []
        self.values = []
        # The sample formats '%' as currency. Preserve font/borders/two decimals,
        # correcting only its number format. Values are percentage points, as in the sample.
        styles = ET.fromstring(self.parts["xl/styles.xml"])
        self.formats = styles.find(tag("cellXfs"))
        self.fonts = styles.find(tag("fonts"))
        self.borders = styles.find(tag("borders"))
        self.formats[49].set("numFmtId", "2")
        self.calendar_styles = {}

    def calendar_style(self, prototype, day, weekend):
        key = prototype, day == 31, weekend
        if key not in self.calendar_styles:
            row = self.original_rows[1][prototype]
            styles = {re.sub(r"\d", "", cell.get("r")): int(cell.get("s")) for cell in row}
            source = styles["J" if weekend else "G"]
            if day == 31:
                # Preserve the right border of the last calendar column.
                variant = deepcopy(self.formats[styles["AK"]])
                for attribute in ["fontId", "fillId"]:
                    variant.set(attribute, self.formats[source].get(attribute))
                source = next(
                    (index for index, item in enumerate(self.formats) if xml(item) == xml(variant)),
                    len(self.formats),
                )
                if source == len(self.formats):
                    self.formats.append(variant)
            self.calendar_styles[key] = source
        return self.calendar_styles[key]

    def restyle(self, cell, **changes):
        # Копия стиля ячейки с заменой только указанных свойств.
        variant = deepcopy(self.formats[int(cell.get("s", 0))])
        for key, value in changes.items():
            variant.set(key, str(value))
        index = next(
            (i for i, item in enumerate(self.formats) if xml(item) == xml(variant)),
            len(self.formats),
        )
        if index == len(self.formats):
            self.formats.append(variant)
        cell.set("s", str(index))

    def remove_fill(self, cell):
        self.restyle(cell, fillId=0)

    def bold(self, cell):
        font_id = int(self.formats[int(cell.get("s", 0))].get("fontId", 0))
        font = deepcopy(self.fonts[font_id])
        if font.find(tag("b")) is None:
            font.insert(0, ET.Element(tag("b")))
            font_id = len(self.fonts)
            self.fonts.append(font)
        self.restyle(cell, fontId=font_id, applyFont=1)

    def frame(self, rows):
        # Тонкие границы вокруг каждой ячейки таблицы B:G.
        border = ET.Element(tag("border"))
        for side in ["left", "right", "top", "bottom"]:
            ET.SubElement(border, tag(side), {"style": "thin"})
        ET.SubElement(border, tag("diagonal"))
        border_id = len(self.borders)
        self.borders.append(border)
        for row in rows:
            for col in "BCDEFG":
                address = f"{col}{row.get('r')}"
                cell = next((item for item in row if item.get("r") == address), None)
                if cell is None:
                    cell = ET.SubElement(row, tag("c"), {"r": address})
                self.restyle(cell, borderId=border_id, applyBorder=1)

    def copy_row(self, sheet, old, new, *, clear=False):
        source = self.original_rows[sheet].get(old)
        row = deepcopy(source) if source is not None else ET.Element(tag("row"))
        row.set("r", str(new))
        row.attrib.pop("spans", None)
        for cell in row:
            cell.set("r", re.sub(r"\d+", str(new), cell.get("r")))
            if clear:
                self.clear(cell)
            elif cell.get("t") == "s":
                shared = deepcopy(self.strings[int(cell.find(tag("v")).text)])
                shared.tag = tag("is")
                self.clear(cell)
                cell.set("t", "inlineStr")
                cell.append(shared)
        return row

    @staticmethod
    def clear(cell):
        cell.attrib.pop("t", None)
        for child in list(cell):
            cell.remove(child)

    def cell(self, row, col, value=None, *, formula=None, style=None):
        address = f"{col}{row.get('r')}"
        cell = next((item for item in row if item.get("r") == address), None)
        if cell is None:
            cell = ET.SubElement(row, tag("c"), {"r": address})
        self.clear(cell)
        if style is not None:
            cell.set("s", str(style))
        if formula is not None:
            ET.SubElement(cell, tag("f")).text = formula
            ET.SubElement(cell, tag("v")).text = str(value)
        elif isinstance(value, str):
            cell.set("t", "inlineStr")
            text = ET.SubElement(ET.SubElement(cell, tag("is")), tag("t"))
            text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            text.text = safe_text(value)
        elif value is not None:
            ET.SubElement(cell, tag("v")).text = str(value)
        return cell

    @staticmethod
    def fit_row(row, values, widths, minimum=15):
        # Fixed official widths; grow rows only when real text needs wrapping.
        lines = max(
            (ceil(len(value) / width) for value, width in zip(values, widths, strict=True)),
            default=1,
        )
        height = max(minimum, 14 * lines)
        if height > minimum:
            row.set("ht", str(min(409, height)))
            row.set("customHeight", "1")

    def set_sheet(self, number, rows, merges, last):
        data = ET.Element(tag("sheetData"))
        for row in rows:
            row[:] = sorted(row, key=lambda c: (len(re.sub(r"\d", "", c.get("r"))), c.get("r")))
            data.append(row)
        merged = ET.Element(tag("mergeCells"), {"count": str(len(merges))})
        for ref in merges:
            ET.SubElement(merged, tag("mergeCell"), {"ref": ref})
        path = f"xl/worksheets/sheet{number}.xml"
        source = self.parts[path]
        source = replace_element(source, "sheetData", data)
        source = replace_element(source, "mergeCells", merged)
        source = replace_element(
            source, "dimension", ET.Element(tag("dimension"), {"ref": f"A1:AL{last}"})
        )
        views = deepcopy(self.templates[number].find(tag("sheetViews")))
        view = views.find(tag("sheetView"))
        view.set("topLeftCell", "A19" if number == 2 else "A1")
        selection = view.find(tag("selection"))
        selection.set("activeCell", "B24" if number == 2 else "A1")
        selection.set("sqref", "B24" if number == 2 else "A1")
        self.parts[path] = replace_element(source, "sheetViews", views)
        self.included.append(number)

    def monthly(self, data):
        rows, merges = [], []
        groups = data["groups"] or [
            {
                "employee_name": "",
                "department_name": "",
                "position_name": "",
                "rows": [],
                "total": {"minutes": 0},
            }
        ]
        # Все сотрудники одного подразделения идут в одну таблицу с общей шапкой.
        departments = {}
        for group in groups:
            departments.setdefault(group["department_name"], []).append(group)
        offset = 0
        for department, members in departments.items():
            # Заголовок «График работы» (строки 1–3) нужен только перед первой таблицей.
            for original in range(1 if offset == 0 else 4, 7):
                row = self.copy_row(1, original, original + offset, clear=original == 4)
                if original == 3:
                    self.cell(
                        row, "A", f"на {MONTHS[data['month'].month - 1]} {data['month'].year}"
                    )
                elif original == 5:
                    self.cell(row, "A", department)
                elif original == 6:
                    for day in range(1, 32):
                        info = data["days"][day - 1] if day <= len(data["days"]) else None
                        self.cell(
                            row,
                            column(day + 6),
                            day if info else None,
                            style=self.calendar_style(6, day, bool(info and info["is_weekend"])),
                        )
                rows.append(row)
            if offset == 0:
                merges.extend(["A2:AI2", "A3:AI3"])
            merges.append(f"A{offset + 5}:AJ{offset + 5}")
            table_start = cursor = offset + 7
            for group in members:
                start = cursor
                tariffs = ["REGULAR", "OVERTIME"]
                tariffs += sorted({item["rate_code"] for item in group["rows"]} - set(tariffs))
                for tariff in tariffs:
                    items = [item for item in group["rows"] if item["rate_code"] == tariff]
                    count = max(4, len(items))
                    rate_start = cursor
                    for index in range(count):
                        prototype = (7 if tariff == "REGULAR" else 11) + min(index, 3)
                        row = self.copy_row(1, prototype, cursor, clear=True)
                        item = items[index] if index < len(items) else None
                        values = [
                            item[key] if item else ""
                            for key in ["service_name", "concessionaire_name", "work_type_name"]
                        ]
                        for col, value in zip(["D", "E", "F"], values, strict=True):
                            self.cell(row, col, value or None)
                        for day in range(1, 32):
                            cell = (
                                item["cells"][day - 1]
                                if item and day <= len(data["days"])
                                else None
                            )
                            info = data["days"][day - 1] if day <= len(data["days"]) else None
                            self.cell(
                                row,
                                column(day + 6),
                                Decimal(cell["minutes"]) / 60 if cell else None,
                                style=self.calendar_style(
                                    prototype, day, bool(info and info["is_weekend"])
                                ),
                            )
                        actual = item["total"]["minutes"] if item else 0
                        self.cell(
                            row, "AL", Decimal(actual) / 60, formula=f"SUM(G{cursor}:AK{cursor})"
                        )
                        self.cell(
                            row,
                            "A",
                            short_name(group["employee_name"]) if cursor == start else None,
                            style=57 if cursor == start else 58,
                        )
                        self.cell(
                            row,
                            "B",
                            group["position_name"] if cursor == start else None,
                            style=60 if cursor == start else 61,
                        )
                        label = (
                            "Работа по норме 40ч в неделю"
                            if tariff == "REGULAR"
                            else "Сверхурочная работа"
                            if tariff == "OVERTIME"
                            else items[0]["rate_type_name"]
                        )
                        self.cell(
                            row,
                            "C",
                            label if index == 0 else None,
                            style=57
                            if index == 0 and tariff == "REGULAR"
                            else 63
                            if index == 0
                            else 59
                            if index == count - 1
                            else 58,
                        )
                        for cell in row:
                            if re.sub(r"\d", "", cell.get("r")) not in {"A", "B", "C"}:
                                self.remove_fill(cell)
                        self.fit_row(row, values, [8, 23, 15])
                        rows.append(row)
                        cursor += 1
                    merges.append(f"C{rate_start}:C{cursor - 1}")
                self.cell(rows[-1], "A", None, style=59)
                self.cell(rows[-1], "B", None, style=62)
                merges.extend([f"A{start}:A{cursor - 1}", f"B{start}:B{cursor - 1}"])
            row = self.copy_row(1, 15, cursor, clear=True)
            function = "SUM(" if len(departments) == 1 else "SUBTOTAL(9,"
            minutes = sum(group["total"]["minutes"] for group in members)
            self.cell(
                row,
                "AL",
                Decimal(minutes) / 60,
                formula=f"{function}AL{table_start}:AL{cursor - 1})",
            )
            rows.append(row)
            offset = cursor - 3
        if len(departments) > 1:
            row = self.copy_row(1, 15, cursor + 2, clear=True)
            self.cell(row, "A", "Итого по выборке")
            self.cell(
                row,
                "AL",
                Decimal(data["total"]["minutes"]) / 60,
                formula=f"SUBTOTAL(9,AL7:AL{cursor})",
            )
            rows.append(row)
        self.set_sheet(1, rows, merges, int(rows[-1].get("r")))

    def summary(self, data):
        # Keep hidden rows 1–18 and visible A19/B23 anchors. Remove sample-person values
        # and obsolete manual calculations: exact business results come from the engine.
        rows = [self.copy_row(2, index, index, clear=True) for index in range(1, 19)]
        for row in rows:
            row.set("hidden", "1")
        employees = data["employees"] or [
            {
                "employee_name": "",
                "rows": [],
                "selected": {"weighted_units": 0},
                "selected_percent": "0.00",
            }
        ]
        # Одна шапка на всех сотрудников.
        for original in range(19, 24):
            rows.append(self.copy_row(2, original, original, clear=original == 22))
        start = 24
        for employee in employees:
            count = max(1, len(employee["rows"]))
            previous_position = None
            for index in range(count):
                row = self.copy_row(2, 24 + min(index, 5), start + index, clear=True)
                item = employee["rows"][index] if index < len(employee["rows"]) else None
                self.cell(row, "B", short_name(employee["employee_name"]) if index == 0 else None)
                if item:
                    position = item["position_name"]
                    self.cell(row, "C", position if position != previous_position else None)
                    previous_position = position
                    self.cell(row, "D", item["service_name"])
                    self.cell(row, "E", item["concessionaire_name"])
                    self.cell(row, "F", Decimal(item["weighted_units"]) / (60 * MICRO))
                    self.cell(row, "G", Decimal(item["percent"]))
                    self.fit_row(
                        row,
                        [
                            short_name(employee["employee_name"]) if index == 0 else "",
                            position,
                            item["service_name"],
                            item["concessionaire_name"],
                        ],
                        [16, 26, 8, 23],
                    )
                for cell in row:
                    if cell.get("r").startswith(("D", "E")):
                        self.remove_fill(cell)
                rows.append(row)
            total_row = start + count
            row = self.copy_row(2, 30, total_row)
            self.cell(
                row,
                "F",
                Decimal(employee["selected"]["weighted_units"]) / (60 * MICRO),
                formula=f"SUM(F{start}:F{total_row - 1})",
            )
            self.cell(
                row,
                "G",
                Decimal(employee["selected_percent"]),
                formula=f"SUM(G{start}:G{total_row - 1})",
            )
            rows.append(row)
            start = total_row + 1
        end = start - 1
        if len(employees) > 1:
            row = self.copy_row(2, 30, start, clear=True)
            self.cell(row, "E", "Итого по выборке")
            self.cell(
                row,
                "F",
                Decimal(data["totals"]["weighted_units"]) / (60 * MICRO),
                formula=f'SUMIF(E24:E{end},"итого",F24:F{end})',
            )
            for cell in row:
                if cell.get("r").startswith(("E", "F")):
                    self.bold(cell)
            rows.append(row)
            start += 1
        self.frame([row for row in rows if int(row.get("r")) >= 23])
        # Пояснения о ставках — один раз под таблицей.
        for original in range(31, 35):
            rows.append(self.copy_row(2, original, start + original - 31))
        merges = []
        for item in self.templates[2].find(tag("mergeCells")):
            ref = item.get("ref")
            first, last = map(int, re.findall(r"\d+", ref))
            if last < 24:
                merges.append(ref)
            elif first >= 31:
                shift = start - 31
                merges.append(re.sub(r"\d+", lambda m, shift=shift: str(int(m[0]) + shift), ref))
        self.set_sheet(2, rows, merges, int(rows[-1].get("r")))

    def metadata(self, values):
        self.values = values

    def finish(self):
        # Metadata belongs to document properties and audit, not extra visible worksheets.
        for name, element in [
            ("fonts", self.fonts),
            ("borders", self.borders),
            ("cellXfs", self.formats),
        ]:
            element.set("count", str(len(element)))
            self.parts["xl/styles.xml"] = replace_element(
                self.parts["xl/styles.xml"], name, element
            )
        workbook = self.parts["xl/workbook.xml"]
        for number in [1, 2]:
            if number not in self.included:
                workbook = re.sub(
                    rf'<sheet name="Приложение {number}"[^>]*/>'.encode(), b"", workbook
                )
        workbook = re.sub(
            rb"<calcPr[^>]*/>", b'<calcPr calcId="191029" fullCalcOnLoad="1"/>', workbook
        )
        self.parts["xl/workbook.xml"] = workbook
        relationships = ET.fromstring(self.parts["xl/_rels/workbook.xml.rels"])
        remove = {"xl/calcChain.xml", "xl/sharedStrings.xml"}
        for number in [1, 2]:
            if number not in self.included:
                remove.update(
                    [
                        f"xl/worksheets/sheet{number}.xml",
                        f"xl/worksheets/_rels/sheet{number}.xml.rels",
                        f"xl/printerSettings/printerSettings{number}.bin",
                    ]
                )
        for item in list(relationships):
            if "xl/" + item.get("Target") in remove:
                relationships.remove(item)
        self.parts["xl/_rels/workbook.xml.rels"] = package_xml(relationships, REL)
        types = ET.fromstring(self.parts["[Content_Types].xml"])
        for item in list(types):
            if item.get("PartName", "").lstrip("/") in remove:
                types.remove(item)
        ET.SubElement(
            types,
            f"{{{CONTENT}}}Override",
            {
                "PartName": "/docProps/custom.xml",
                "ContentType": (
                    "application/vnd.openxmlformats-officedocument.custom-properties+xml"
                ),
            },
        )
        self.parts["[Content_Types].xml"] = package_xml(types, CONTENT)
        root_relationships = ET.fromstring(self.parts["_rels/.rels"])
        ET.SubElement(
            root_relationships,
            f"{{{REL}}}Relationship",
            {
                "Id": "rIdCPTime",
                "Type": f"{DOC_REL}/custom-properties",
                "Target": "docProps/custom.xml",
            },
        )
        self.parts["_rels/.rels"] = package_xml(root_relationships, REL)
        properties = ET.Element(f"{{{CUSTOM}}}Properties")
        for index, (key, value) in enumerate(self.values, 2):
            prop = ET.SubElement(
                properties,
                f"{{{CUSTOM}}}property",
                {
                    "fmtid": "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}",
                    "pid": str(index),
                    "name": str(key),
                },
            )
            ET.SubElement(prop, f"{{{VT}}}lpwstr").text = safe_text(value)
        self.parts["docProps/custom.xml"] = xml(properties)
        app = ET.fromstring(self.parts["docProps/app.xml"])
        for vector in app.iter(f"{{{VT}}}vector"):
            if vector.get("baseType") == "lpstr":
                vector[:] = []
                vector.set("size", str(len(self.included)))
                for number in self.included:
                    ET.SubElement(vector, f"{{{VT}}}lpstr").text = f"Приложение {number}"
        for count in app.iter(f"{{{VT}}}i4"):
            count.text = str(len(self.included))
        self.parts["docProps/app.xml"] = xml(app)
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for name, content in self.parts.items():
                if name not in remove:
                    archive.writestr(name, content)
        return output.getvalue()
