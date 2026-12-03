"""Five-column legacy-compatible export, using already calculated summary percentages."""

import json
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from .xlsx import CONTENT, MAIN, REL, ReportWorkbook, column, package_xml, safe_text, tag, xml

TEMPLATE = Path(__file__).with_name("templates") / "one_c.xlsx"
FORMAT_VERSION = "CP_TIME_1C_XLSX_V1"
HEADERS = ("таб.ном", "сотрудник", "сервис", "концедент", "%")
DC = "http://purl.org/dc/elements/1.1/"


class OneCWorkbook:
    def __init__(self, preview):
        with ZipFile(TEMPLATE) as archive:
            self.parts = {name: archive.read(name) for name in archive.namelist()}
        self.preview = preview
        self.values = []

    def one_c(self, summary):
        sheet = ET.fromstring(self.parts["xl/worksheets/sheet1.xml"])
        data = sheet.find(tag("sheetData"))
        prototype = next(row for row in data if row.get("r") == "2")
        styles = {cell.get("r")[0]: cell.get("s", "0") for cell in prototype}
        data[:] = [row for row in data if row.get("r") == "1"]
        index = 1
        for employee in summary["employees"]:
            # A transfer or multiple work types must not duplicate a project/party row.
            # Historical names remain distinct when the source snapshot distinguishes them.
            grouped = {}
            for item in employee["rows"]:
                key = (
                    item["service_id"] or 0,
                    item["concessionaire_id"] or 0,
                    item["service_name"],
                    item["concessionaire_name"],
                )
                grouped[key] = grouped.get(key, Decimal(0)) + Decimal(item["percent"])
            for key, percentage in sorted(grouped.items()):
                index += 1
                values = [
                    employee["personnel_number"],
                    employee["employee_name"],
                    key[2],
                    key[3],
                    percentage,
                ]
                row = ET.SubElement(
                    data, tag("row"), {"r": str(index), "ht": "28", "customHeight": "1"}
                )
                for position, value in enumerate(values, 1):
                    col = column(position)
                    cell = ET.SubElement(row, tag("c"), {"r": f"{col}{index}", "s": styles[col]})
                    if isinstance(value, str):
                        cell.set("t", "inlineStr")
                        text = ET.SubElement(ET.SubElement(cell, tag("is")), tag("t"))
                        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        text.text = safe_text(value)
                    else:
                        ET.SubElement(cell, tag("v")).text = format(value, ".2f")
                ReportWorkbook.fit_row(row, values[:4], [18, 40, 45, 32], minimum=28)
        dimension = sheet.find(tag("dimension"))
        if dimension is None:
            dimension = ET.Element(tag("dimension"))
            sheet.insert(0, dimension)
        dimension.set("ref", f"A1:E{index}")
        self.parts["xl/worksheets/sheet1.xml"] = package_xml(sheet, MAIN)

    def metadata(self, values):
        self.values = values

    def finish(self):
        # Keep import data at A1:E...; status, period and evidence are document properties.
        core = ET.Element(
            "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties"
        )
        for name, value in {
            "title": "Для 1С (предварительно)" if self.preview else "Для 1С",
            "description": json.dumps(dict(self.values), ensure_ascii=False),
        }.items():
            node = core.find(f"{{{DC}}}{name}")
            if node is None:
                node = ET.SubElement(core, f"{{{DC}}}{name}")
            node.text = safe_text(value)
        self.parts["docProps/core.xml"] = xml(core)
        relationships = ET.fromstring(self.parts["_rels/.rels"])
        ET.SubElement(
            relationships,
            f"{{{REL}}}Relationship",
            {
                "Id": "rIdCPTimeCore",
                "Type": f"{REL}/metadata/core-properties",
                "Target": "docProps/core.xml",
            },
        )
        self.parts["_rels/.rels"] = package_xml(relationships, REL)
        types = ET.fromstring(self.parts["[Content_Types].xml"])
        ET.SubElement(
            types,
            f"{{{CONTENT}}}Override",
            {
                "PartName": "/docProps/core.xml",
                "ContentType": "application/vnd.openxmlformats-package.core-properties+xml",
            },
        )
        self.parts["[Content_Types].xml"] = package_xml(types, CONTENT)
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for name, content in self.parts.items():
                archive.writestr(name, content)
        return output.getvalue()
