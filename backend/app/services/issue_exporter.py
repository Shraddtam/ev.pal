"""
Multi-format exporter for Owner Vehicle Problem / Issue reports.

Generates:
1. PDF (`application/pdf`) — pure-Python PDF 1.4 generator embedding full vehicle
   and diagnostic details plus attached JPEG/PNG photos directly into the PDF!
2. Plain Text (`text/plain`)
3. Markdown (`text/markdown`)
4. JSON (`application/json`)
5. Printable HTML (`text/html`) with inline base64 photos
"""

from __future__ import annotations

import base64
import html
import json
import struct
import textwrap
import zlib
from pathlib import Path
from typing import Any

from app.db.models import OwnerVehicle, VehicleIssue, VehicleIssueAttachment


def _vehicle_header_lines(vehicle: OwnerVehicle) -> list[str]:
    vtype = vehicle.vehicle_type.value if hasattr(vehicle.vehicle_type, "value") else str(vehicle.vehicle_type)
    lines = [
        f"Vehicle: {vehicle.make} {vehicle.model}" + (f" ({vehicle.variant_name})" if vehicle.variant_name else ""),
        f"Category: {vtype} | Registration: {vehicle.registration_number or 'Not provided'} | VIN: {vehicle.vin or 'Not provided'}",
        f"Odometer: {vehicle.odometer_km:,.0f} km | Battery: {f'{vehicle.battery_kwh} kWh' if vehicle.battery_kwh else 'N/A'}",
        f"Purchase Date: {vehicle.purchase_date.isoformat() if vehicle.purchase_date else 'Not provided'} | Warranty Expiry: {vehicle.warranty_expiry_date.isoformat() if vehicle.warranty_expiry_date else 'Not provided'}",
        f"Insurance: {vehicle.insurance_provider or 'Not provided'} (Policy: {vehicle.insurance_policy_no or 'N/A'})",
        f"Preferred Service Center: {vehicle.service_center_name or 'Not set'} | Email: {vehicle.service_center_email or 'N/A'} | Phone: {vehicle.service_center_phone or 'N/A'}",
    ]
    return lines


def export_as_text(vehicle: OwnerVehicle, issue: VehicleIssue) -> str:
    sep = "=" * 72
    lines = [
        sep,
        f"EV PAL — VEHICLE DIAGNOSTIC & ISSUE REPORT (#{issue.id})",
        sep,
        *_vehicle_header_lines(vehicle),
        "-" * 72,
        f"Issue Title   : {issue.title}",
        f"Category      : {issue.category}",
        f"Severity      : {issue.severity.upper()}",
        f"Status        : {issue.status}",
        f"Occurred On   : {issue.occurred_at.isoformat() if issue.occurred_at else 'Not specified'}",
        f"Odometer @Evt : {f'{issue.odometer_km:,.0f} km' if issue.odometer_km is not None else 'Not specified'}",
        f"Warning Lights: {issue.warning_lights or 'None reported'}",
        "",
        "SYMPTOMS & DESCRIPTION:",
        issue.symptoms.strip(),
    ]
    if issue.environment_notes:
        lines.extend(["", "CHARGING / ENVIRONMENT CONTEXT:", issue.environment_notes.strip()])
    if issue.resolution_notes:
        lines.extend(["", "SERVICE / RESOLUTION NOTES:", issue.resolution_notes.strip()])
    lines.append("")
    lines.append(f"ATTACHMENTS ({len(issue.attachments)}):")
    if not issue.attachments:
        lines.append("  (No attachments)")
    else:
        for idx, att in enumerate(issue.attachments, start=1):
            cap = f" — {att.caption}" if att.caption else ""
            lines.append(f"  {idx}. {att.original_filename} ({att.content_type}, {att.size_bytes:,} bytes){cap}")
    lines.append(sep)
    return "\n".join(lines) + "\n"


def export_as_markdown(vehicle: OwnerVehicle, issue: VehicleIssue) -> str:
    md = [
        f"# EV Pal — Vehicle Issue Report #{issue.id}: {issue.title}",
        "",
        "## Vehicle Summary",
        *[f"- {line}" for line in _vehicle_header_lines(vehicle)],
        "",
        "## Issue Details",
        f"- **Category:** `{issue.category}`",
        f"- **Severity:** `{issue.severity.upper()}`",
        f"- **Status:** `{issue.status}`",
        f"- **Occurred On:** {issue.occurred_at.isoformat() if issue.occurred_at else 'Not specified'}",
        f"- **Odometer at Event:** {f'{issue.odometer_km:,.0f} km' if issue.odometer_km is not None else 'Not specified'}",
        f"- **Dashboard Warning Lights:** {issue.warning_lights or 'None reported'}",
        "",
        "### Symptoms & Description",
        issue.symptoms.strip(),
    ]
    if issue.environment_notes:
        md.extend(["", "### Charging / Environment Context", issue.environment_notes.strip()])
    if issue.resolution_notes:
        md.extend(["", "### Resolution Notes", issue.resolution_notes.strip()])
    md.extend(["", f"### Attached Photos & Files ({len(issue.attachments)})"])
    if not issue.attachments:
        md.append("- None")
    else:
        for att in issue.attachments:
            cap = f" — *{att.caption}*" if att.caption else ""
            md.append(f"- `{att.original_filename}` ({att.content_type}, {att.size_bytes:,} bytes){cap}")
    return "\n".join(md) + "\n"


def export_as_json(vehicle: OwnerVehicle, issue: VehicleIssue) -> str:
    payload: dict[str, Any] = {
        "report_type": "ev_pal_vehicle_issue_report",
        "issue_id": issue.id,
        "generated_by": "EV Pal Owner Workspace",
        "vehicle": {
            "id": vehicle.id,
            "make": vehicle.make,
            "model": vehicle.model,
            "variant_name": vehicle.variant_name,
            "registration_number": vehicle.registration_number,
            "vin": vehicle.vin,
            "odometer_km": vehicle.odometer_km,
            "battery_kwh": vehicle.battery_kwh,
            "purchase_date": vehicle.purchase_date.isoformat() if vehicle.purchase_date else None,
            "warranty_expiry_date": vehicle.warranty_expiry_date.isoformat() if vehicle.warranty_expiry_date else None,
            "service_center": {
                "name": vehicle.service_center_name,
                "email": vehicle.service_center_email,
                "phone": vehicle.service_center_phone,
                "address": vehicle.service_center_address,
            },
        },
        "issue": {
            "title": issue.title,
            "category": issue.category,
            "severity": issue.severity,
            "status": issue.status,
            "occurred_at": issue.occurred_at.isoformat() if issue.occurred_at else None,
            "odometer_km": issue.odometer_km,
            "symptoms": issue.symptoms,
            "warning_lights": issue.warning_lights,
            "environment_notes": issue.environment_notes,
            "resolution_notes": issue.resolution_notes,
            "created_at": issue.created_at.isoformat() if issue.created_at else None,
        },
        "attachments": [
            {
                "filename": a.original_filename,
                "content_type": a.content_type,
                "size_bytes": a.size_bytes,
                "caption": a.caption,
            }
            for a in issue.attachments
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def export_as_html(vehicle: OwnerVehicle, issue: VehicleIssue) -> str:
    esc = html.escape
    photo_blocks = []
    other_files = []
    for att in issue.attachments:
        p = Path(att.stored_path)
        if att.content_type.startswith("image/") and p.is_file():
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            cap_html = f"<figcaption>{esc(att.original_filename)}{' — ' + esc(att.caption) if att.caption else ''}</figcaption>"
            photo_blocks.append(
                f"<figure style='margin:0 0 14px;border:1px solid #d0d7de;border-radius:8px;padding:10px;'>"
                f"<img src='data:{esc(att.content_type)};base64,{b64}' style='max-width:100%;max-height:360px;border-radius:6px;display:block;' alt='{esc(att.original_filename)}'/>"
                f"{cap_html}</figure>"
            )
        else:
            other_files.append(f"<li>{esc(att.original_filename)} ({esc(att.content_type)}, {att.size_bytes:,} bytes)</li>")

    header_items = "".join(f"<li>{esc(line)}</li>" for line in _vehicle_header_lines(vehicle))
    photos_section = "".join(photo_blocks) if photo_blocks else "<p>No image photos attached.</p>"
    files_section = f"<ul>{''.join(other_files)}</ul>" if other_files else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>EV Pal Issue Report #{issue.id} — {esc(issue.title)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; color: #172534; max-width: 820px; margin: 24px auto; padding: 0 16px; line-height: 1.5; }}
  h1 {{ color: #075a51; margin-bottom: 4px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; background: #fff0be; color: #8b5400; font-weight: 700; font-size: 12px; text-transform: uppercase; }}
  .box {{ border: 1px solid #d8e5e5; border-radius: 10px; padding: 14px 18px; margin: 14px 0; background: #f8fbfb; }}
  pre {{ white-space: pre-wrap; font-family: inherit; margin: 0; }}
</style>
</head>
<body>
  <h1>EV Pal — Vehicle Diagnostic Report #{issue.id}</h1>
  <p><span class="badge">{esc(issue.severity)} severity</span> &nbsp; Status: <b>{esc(issue.status)}</b> &nbsp; Category: <b>{esc(issue.category)}</b></p>
  <div class="box"><h3>Vehicle Profile</h3><ul>{header_items}</ul></div>
  <div class="box">
    <h3>{esc(issue.title)}</h3>
    <p><b>Occurred:</b> {issue.occurred_at.isoformat() if issue.occurred_at else 'Not specified'} &nbsp;|&nbsp;
       <b>Odometer:</b> {f'{issue.odometer_km:,.0f} km' if issue.odometer_km is not None else 'N/A'} &nbsp;|&nbsp;
       <b>Warning Lights:</b> {esc(issue.warning_lights or 'None')}</p>
    <h4>Symptoms & Description</h4>
    <pre>{esc(issue.symptoms)}</pre>
    {f"<h4>Charging / Environment Notes</h4><pre>{esc(issue.environment_notes)}</pre>" if issue.environment_notes else ""}
    {f"<h4>Service / Resolution Notes</h4><pre>{esc(issue.resolution_notes)}</pre>" if issue.resolution_notes else ""}
  </div>
  <div class="box"><h3>Attached Photos & Evidence ({len(issue.attachments)})</h3>{photos_section}{files_section}</div>
</body>
</html>"""


def _pdf_escape(text: str) -> str:
    # Keep printable Latin-1 safe chars for standard Helvetica PDF Type1 font.
    cleaned = text.replace("₹", "INR ").replace("—", "-").replace("–", "-").replace("•", "*")
    latin = cleaned.encode("latin-1", errors="replace").decode("latin-1")
    return latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _jpeg_dimensions(data: bytes) -> tuple[int, int, int] | None:
    """Parse width, height, and color components from a JPEG byte stream."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        return None
    idx = 2
    n = len(data)
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while idx < n - 1:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < n and data[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = data[idx]
        idx += 1
        if marker in {0xD8, 0xD9} or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
        if seg_len < 2 or idx + seg_len > n:
            break
        if marker in sof_markers and seg_len >= 8:
            height, width, comps = struct.unpack(">HHB", data[idx + 3 : idx + 8])
            if width > 0 and height > 0 and comps in (1, 3):
                return width, height, comps
        idx += seg_len
    return None


def _decode_simple_png_rgb(data: bytes) -> tuple[int, int, bytes] | None:
    """Decode non-interlaced 8-bit RGB/RGBA PNG into raw RGB zlib stream for PDF /FlateDecode."""
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR" and len(chunk_data) >= 13:
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk_data[:13])
        elif ctype == b"IDAT":
            idat_parts.append(chunk_data)
        elif ctype == b"IEND":
            break
    if width <= 0 or height <= 0 or bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
        return None
    try:
        raw = zlib.decompress(b"".join(idat_parts))
    except zlib.error:
        return None
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    if len(raw) < height * (1 + stride):
        return None

    rgb_out = bytearray(width * height * 3)
    prev_row = bytearray(stride)
    src = 0
    dst = 0
    for _y in range(height):
        ftype = raw[src]
        src += 1
        cur = bytearray(raw[src : src + stride])
        src += stride
        if ftype == 1:  # Sub
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                cur[i] = (cur[i] + prev_row[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev_row[i]
                c = prev_row[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 0xFF
        elif ftype != 0:
            return None
        prev_row = cur
        if bpp == 3:
            rgb_out[dst : dst + stride] = cur
            dst += stride
        else:
            # Composite RGBA onto white background
            for px in range(0, stride, 4):
                r, g, b, alpha = cur[px], cur[px + 1], cur[px + 2], cur[px + 3]
                rgb_out[dst] = (r * alpha + 255 * (255 - alpha)) // 255
                rgb_out[dst + 1] = (g * alpha + 255 * (255 - alpha)) // 255
                rgb_out[dst + 2] = (b * alpha + 255 * (255 - alpha)) // 255
                dst += 3
    return width, height, zlib.compress(bytes(rgb_out))


def _extract_embeddable_images(attachments: list[VehicleIssueAttachment]) -> list[dict[str, Any]]:
    embedded: list[dict[str, Any]] = []
    for att in attachments:
        p = Path(att.stored_path)
        if not p.is_file():
            continue
        data = p.read_bytes()
        jpg = _jpeg_dimensions(data)
        if jpg is not None:
            w, h, comps = jpg
            embedded.append(
                {
                    "label": f"{att.original_filename}" + (f" ({att.caption})" if att.caption else ""),
                    "width": w,
                    "height": h,
                    "color_space": "/DeviceRGB" if comps == 3 else "/DeviceGray",
                    "filter": "/DCTDecode",
                    "stream": data,
                }
            )
            continue
        png = _decode_simple_png_rgb(data)
        if png is not None:
            w, h, compressed = png
            embedded.append(
                {
                    "label": f"{att.original_filename}" + (f" ({att.caption})" if att.caption else ""),
                    "width": w,
                    "height": h,
                    "color_space": "/DeviceRGB",
                    "filter": "/FlateDecode",
                    "stream": compressed,
                }
            )
    return embedded


def export_as_pdf(vehicle: OwnerVehicle, issue: VehicleIssue) -> bytes:
    """Build a valid multi-page PDF 1.4 document with text report + embedded photos."""
    raw_text = export_as_text(vehicle, issue)
    wrapped_lines: list[str] = []
    for line in raw_text.splitlines():
        if not line:
            wrapped_lines.append("")
        else:
            wrapped_lines.extend(textwrap.wrap(line, width=84) or [""])

    lines_per_page = 46
    text_pages = [wrapped_lines[i : i + lines_per_page] for i in range(0, max(1, len(wrapped_lines)), lines_per_page)]
    images = _extract_embeddable_images(list(issue.attachments))

    objects: list[bytes] = []

    def add_obj(payload: bytes) -> int:
        objects.append(payload)
        return len(objects)

    font_regular = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_obj_ids: list[int] = []
    pages_placeholder_id = add_obj(b"")  # filled after all pages are created

    for p_idx, page_lines in enumerate(text_pages):
        cmds = ["BT", "/F2 13 Tf", "50 790 Td"]
        if p_idx == 0:
            cmds.append(f"({_pdf_escape(f'EV Pal Vehicle Diagnostic Report #{issue.id}')}) Tj")
            cmds.append("0 -20 Td")
        cmds.append("/F1 9.5 Tf")
        for line in page_lines:
            cmds.append(f"({_pdf_escape(line)}) Tj")
            cmds.append("0 -15 Td")
        cmds.append("ET")
        stream_bytes = "\n".join(cmds).encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1") + stream_bytes + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("latin-1")
        )
        page_obj_ids.append(page_id)

    for idx, img in enumerate(images, start=1):
        img_header = (
            f"<< /Type /XObject /Subtype /Image /Width {img['width']} /Height {img['height']} "
            f"/ColorSpace {img['color_space']} /BitsPerComponent 8 /Filter {img['filter']} "
            f"/Length {len(img['stream'])} >>\nstream\n"
        ).encode("latin-1")
        img_obj_id = add_obj(img_header + img["stream"] + b"\nendstream")

        max_w, max_h = 495.0, 620.0
        scale = min(max_w / img["width"], max_h / img["height"], 1.0)
        draw_w = round(img["width"] * scale, 2)
        draw_h = round(img["height"] * scale, 2)
        pos_x = round(50.0 + (max_w - draw_w) / 2.0, 2)
        pos_y = round(740.0 - draw_h, 2)

        caption = f"Photo {idx}: {img['label']}"
        cmds = (
            f"BT /F2 11 Tf 50 790 Td ({_pdf_escape(caption)}) Tj ET\n"
            f"q {draw_w} 0 0 {draw_h} {pos_x} {pos_y} cm /Im1 Do Q"
        ).encode("latin-1")
        content_id = add_obj(f"<< /Length {len(cmds)} >>\nstream\n".encode("latin-1") + cmds + b"\nendstream")
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> "
            f"/XObject << /Im1 {img_obj_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("latin-1")
        )
        page_obj_ids.append(page_id)

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[pages_placeholder_id - 1] = (
        f"<< /Type /Pages /Kids [{kids_ref}] /Count {len(page_obj_ids)} >>".encode("latin-1")
    )
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("latin-1"))

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("latin-1"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
