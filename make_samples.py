#!/usr/bin/env python3
"""
make_samples.py — Generate realistic (but fully fictional) sample DME-adjacent PDFs:
  1. sample_cmn.pdf         — Certificate of Medical Necessity (power wheelchair)
  2. sample_lab.pdf         — Lab results panel (CBC + CMP)
  3. sample_sleep.pdf       — Sleep study / polysomnography report
  4. sample_soap.pdf        — Clinical SOAP progress note

These serve as test inputs to dme_deidentify.py.
All patient/provider names, addresses, and identifiers are fictional.
"""

from datetime import date
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, KeepTogether
)

W, H = letter
styles = getSampleStyleSheet()

def _doc(path, margins=0.65):
    m = margins * inch
    return SimpleDocTemplate(path, pagesize=letter,
                              leftMargin=m, rightMargin=m,
                              topMargin=m, bottomMargin=m)

def _tbl(data, col_widths, style_extras=None):
    base = [
        ("FONTSIZE",  (0,0),(-1,-1), 7.5),
        ("LEADING",   (0,0),(-1,-1), 9),
        ("PADDING",   (0,0),(-1,-1), 3),
        ("GRID",      (0,0),(-1,-1), 0.25, colors.HexColor("#cccccc")),
    ]
    if style_extras:
        base += style_extras
    t = Table(data, colWidths=col_widths)
    t.setStyle(TableStyle(base))
    return t


# ─────────────────────────────────────────────────────────────────────────────
# 1. CMN / Power Wheelchair
# ─────────────────────────────────────────────────────────────────────────────
def make_cmn():
    doc = _doc("sample_cmn.pdf")
    S = styles
    lbl = ParagraphStyle("lbl", parent=S["Normal"],
                         fontName="Helvetica-Bold", fontSize=7,
                         textColor=colors.HexColor("#555"))
    val = ParagraphStyle("val", parent=S["Normal"],
                         fontName="Helvetica", fontSize=8)
    mono = ParagraphStyle("mono", parent=S["Normal"],
                          fontName="Courier", fontSize=7.5, leading=10)
    story = []

    # Header
    story.append(Paragraph(
        "CERTIFICATE OF MEDICAL NECESSITY — CMS-484", 
        ParagraphStyle("h", parent=S["Title"], fontSize=13)))
    story.append(Paragraph(
        "Power Mobility Device — HCPCS K0856 (Group 3 Standard PWC)",
        ParagraphStyle("h2", parent=S["Normal"],
                       fontName="Helvetica-Bold", fontSize=9)))
    story.append(HRFlowable(width="100%", thickness=1.5,
                            color=colors.HexColor("#1a5276")))
    story.append(Spacer(1, 6))

    def section(title, data, cw):
        story.append(Paragraph(title, lbl))
        story.append(Spacer(1, 2))
        t = Table(data, colWidths=cw)
        t.setStyle(TableStyle([
            ("FONTSIZE",  (0,0),(-1,-1), 7.5),
            ("FONTNAME",  (0,0),(0,-1), "Helvetica-Bold"),
            ("FONTNAME",  (2,0),(2,-1), "Helvetica-Bold"),
            ("BACKGROUND",(0,0),(-1,-1), colors.HexColor("#eaf2fb")),
            ("GRID",      (0,0),(-1,-1), 0.25, colors.grey),
            ("PADDING",   (0,0),(-1,-1), 3.5),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))

    section("SECTION A — SUPPLIER",
        [["Supplier Name:", "Acme Medical Supply, Inc.",    "NPI:",     "1234567891"],
         ["Address:",       "500 Commerce Park Dr Ste 100", "Phone:",   "(312) 555-0182"],
         ["City/ST/ZIP:",   "Chicago, IL 60601",            "Fax:",     "(312) 555-0199"],
         ["Medicare Sup #:","12D3456789",                   "Order Date:", "03/14/2025"]],
        [1.3*inch, 2.3*inch, 0.8*inch, 2.1*inch])

    section("SECTION B — PATIENT",
        [["Patient Name:",  "John A. Doe",              "DOB:",       "06/15/1951"],
         ["Address:",       "1847 Maple Street",        "Phone:",     "(773) 555-0147"],
         ["City/ST/ZIP:",   "Chicago, IL 60614",        "Gender:",    "Male"],
         ["Medicare #:",    "1EG4-TE5-MK72",            "Member ID:", "BCB00291847"],
         ["Height:",        "5'10\"",                   "Weight:",    "195 lbs"]],
        [1.3*inch, 2.3*inch, 0.8*inch, 2.1*inch])

    section("SECTION C — ORDERING PROVIDER",
        [["Provider Name:", "Dr. Sarah M. Brightwell, MD",             "NPI:",      "1982736450"],
         ["Specialty:",     "Physical Medicine & Rehabilitation",       "UPIN:",     "B04321"],
         ["Address:",       "2200 N. Michigan Ave, Suite 400",          "Phone:",    "(312) 555-0271"],
         ["City/ST/ZIP:",   "Chicago, IL 60611",                        "Fax:",      "(312) 555-0288"],
         ["Practice:",      "Chicago Rehabilitation Associates",        "License #:", "IL-036-123456"],
         ["DEA #:",         "BW2847193",                                "Tax ID:",   "36-1234567"]],
        [1.3*inch, 2.3*inch, 0.8*inch, 2.1*inch])

    story.append(Paragraph("SECTION D — EQUIPMENT", lbl))
    story.append(Spacer(1, 2))
    eq = Table(
        [["HCPCS", "Description", "Qty", "Start Date", "ICD-10"],
         ["K0856", "Power Wheelchair, Group 3 Standard", "1", "04/01/2025", "G35"],
         ["E2310", "PWC Back, Planar", "1", "04/01/2025", "G82.21"],
         ["E2340", "PWC Armrest, each", "2", "04/01/2025", ""]],
        colWidths=[0.75*inch, 3.1*inch, 0.45*inch, 1.0*inch, 1.2*inch])
    eq.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0), colors.HexColor("#1a5276")),
        ("TEXTCOLOR", (0,0),(-1,0), colors.white),
        ("FONTNAME",  (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",  (0,0),(-1,-1), 7.5),
        ("GRID",      (0,0),(-1,-1), 0.25, colors.grey),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),
         [colors.HexColor("#f0f8ff"), colors.white]),
        ("PADDING",   (0,0),(-1,-1), 3.5),
    ]))
    story.append(eq)
    story.append(Spacer(1, 8))

    story.append(Paragraph("SECTION E — CLINICAL ATTESTATION", lbl))
    story.append(Spacer(1, 3))
    for line in [
        "Patient: John A. Doe  |  DOB: 06/15/1951  |  MRN: CHI-00847291",
        "Evaluation Date: February 28, 2025  |  Evaluator: Dr. Sarah M. Brightwell",
        "",
        "I certify that the above-named patient has a mobility limitation that significantly",
        "impairs his/her ability to participate in one or more mobility-related activities of",
        "daily living (MRADLs) in the home. The power mobility device ordered is the least",
        "costly alternative that meets the patient's medical needs.",
        "",
        "A face-to-face encounter occurred on February 28, 2025 at Chicago Rehabilitation",
        "Associates, 2200 N. Michigan Ave, Chicago, IL 60611.",
        "",
        "Referring Physician: Dr. Alan Torres, MD  |  NPI: 1029384756",
        "Prior Auth submitted to Blue Cross Blue Shield of Illinois, Member ID: BCB00291847",
        "Auth submitted: 03/10/2025  |  Expected determination: 03/24/2025",
        "",
        "Signature: _______________________________   Date: 03/14/2025",
        "Dr. Sarah M. Brightwell, MD  |  (312) 555-0271  |  Fax: (312) 555-0288",
    ]:
        story.append(Paragraph(line or " ", mono))

    doc.build(story)
    print("✓ sample_cmn.pdf")


# ─────────────────────────────────────────────────────────────────────────────
# 2. Lab Results — CBC + CMP
# ─────────────────────────────────────────────────────────────────────────────
def make_lab():
    doc = _doc("sample_lab.pdf", margins=0.6)
    S = styles
    mono = ParagraphStyle("mono", parent=S["Normal"],
                          fontName="Courier", fontSize=7.5, leading=10)
    lbl = ParagraphStyle("lbl", parent=S["Normal"],
                         fontName="Helvetica-Bold", fontSize=7.5,
                         textColor=colors.HexColor("#555"))
    story = []

    story.append(Paragraph(
        "LABORATORY RESULTS REPORT",
        ParagraphStyle("h", parent=S["Title"], fontSize=13)))
    story.append(HRFlowable(width="100%", thickness=1.5,
                            color=colors.HexColor("#1e8449")))
    story.append(Spacer(1, 5))

    # Patient / order header
    hdr = Table([
        ["Patient:", "John A. Doe",             "DOB:", "06/15/1951",
         "MRN:", "CHI-00847291"],
        ["Address:", "1847 Maple Street",        "Gender:", "Male",
         "Phone:", "(773) 555-0147"],
        ["City/ST/ZIP:", "Chicago, IL 60614",    "Age:", "73 yrs",
         "Member ID:", "BCB00291847"],
        ["Ordering Provider:", "Dr. Sarah M. Brightwell, MD",
         "NPI:", "1982736450",   "Accession #:", "CHI-LAB-20250228-0042"],
        ["Facility:", "Northwestern Memorial Lab, 251 E Huron St, Chicago, IL 60611",
         "", "",
         "Collected:", "02/28/2025 07:14"],
        ["Reported:", "02/28/2025 09:52",        "Fax:", "(312) 555-0199",
         "Phone:", "(312) 555-4100"],
    ], colWidths=[1.1*inch, 2.0*inch, 0.7*inch, 1.0*inch, 1.0*inch, 1.7*inch])
    hdr.setStyle(TableStyle([
        ("FONTSIZE",  (0,0),(-1,-1), 7.5),
        ("FONTNAME",  (0,0),(0,-1), "Helvetica-Bold"),
        ("FONTNAME",  (2,0),(2,-1), "Helvetica-Bold"),
        ("FONTNAME",  (4,0),(4,-1), "Helvetica-Bold"),
        ("BACKGROUND",(0,0),(-1,-1), colors.HexColor("#eafaf1")),
        ("GRID",      (0,0),(-1,-1), 0.25, colors.grey),
        ("PADDING",   (0,0),(-1,-1), 3),
    ]))
    story.append(hdr)
    story.append(Spacer(1, 10))

    def result_table(title, rows):
        story.append(Paragraph(title, lbl))
        story.append(Spacer(1, 2))
        header = ["Test", "Result", "Flag", "Reference Range", "Units", "Status"]
        data = [header] + rows
        t = Table(data, colWidths=[2.2*inch, 0.9*inch, 0.4*inch,
                                    1.8*inch, 0.8*inch, 0.9*inch])
        flag_rows = [i+1 for i,r in enumerate(rows) if r[2] in ("H","L","C")]
        style = [
            ("BACKGROUND", (0,0),(-1,0), colors.HexColor("#1e8449")),
            ("TEXTCOLOR",  (0,0),(-1,0), colors.white),
            ("FONTNAME",   (0,0),(-1,0), "Helvetica-Bold"),
            ("FONTSIZE",   (0,0),(-1,-1), 7.5),
            ("GRID",       (0,0),(-1,-1), 0.25, colors.grey),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),
             [colors.HexColor("#f9fff9"), colors.white]),
            ("PADDING",    (0,0),(-1,-1), 3),
        ]
        for r in flag_rows:
            style.append(("TEXTCOLOR", (1,r),(2,r), colors.HexColor("#c0392b")))
            style.append(("FONTNAME",  (1,r),(2,r), "Helvetica-Bold"))
        t.setStyle(TableStyle(style))
        story.append(t)
        story.append(Spacer(1, 10))

    result_table("COMPLETE BLOOD COUNT (CBC) — Specimen: EDTA Whole Blood", [
        ["WBC (White Blood Cell Count)",   "11.2",  "H",  "4.0 – 10.5",   "K/uL",  "Final"],
        ["RBC (Red Blood Cell Count)",     "4.21",  "",   "4.20 – 5.80",  "M/uL",  "Final"],
        ["Hemoglobin",                     "12.8",  "L",  "13.5 – 17.5",  "g/dL",  "Final"],
        ["Hematocrit",                     "38.4",  "L",  "41.0 – 53.0",  "%",     "Final"],
        ["MCV",                            "91.2",  "",   "80.0 – 100.0", "fL",    "Final"],
        ["MCH",                            "30.4",  "",   "27.0 – 33.0",  "pg",    "Final"],
        ["MCHC",                           "33.4",  "",   "32.0 – 36.0",  "g/dL",  "Final"],
        ["Platelets",                      "224",   "",   "150 – 400",    "K/uL",  "Final"],
        ["Neutrophils %",                  "72.1",  "H",  "40.0 – 70.0",  "%",     "Final"],
        ["Lymphocytes %",                  "19.4",  "",   "20.0 – 40.0",  "%",     "Final"],
    ])

    result_table("COMPREHENSIVE METABOLIC PANEL (CMP) — Specimen: Serum", [
        ["Glucose",              "98",    "",  "70 – 99",     "mg/dL",  "Final"],
        ["BUN",                  "22",    "",  "7 – 25",      "mg/dL",  "Final"],
        ["Creatinine",           "1.32",  "H", "0.60 – 1.20", "mg/dL", "Final"],
        ["eGFR",                 "58",    "L", ">60",         "mL/min", "Final"],
        ["Sodium",               "139",   "",  "136 – 145",   "mEq/L",  "Final"],
        ["Potassium",            "4.1",   "",  "3.5 – 5.1",   "mEq/L",  "Final"],
        ["Chloride",             "103",   "",  "98 – 107",    "mEq/L",  "Final"],
        ["CO2",                  "24",    "",  "22 – 29",     "mEq/L",  "Final"],
        ["Calcium",              "9.4",   "",  "8.6 – 10.3",  "mg/dL",  "Final"],
        ["Total Protein",        "7.2",   "",  "6.3 – 8.2",   "g/dL",  "Final"],
        ["Albumin",              "4.0",   "",  "3.5 – 5.0",   "g/dL",  "Final"],
        ["ALT (SGPT)",           "38",    "",  "7 – 56",      "U/L",    "Final"],
        ["AST (SGOT)",           "29",    "",  "10 – 40",     "U/L",    "Final"],
        ["Alkaline Phosphatase", "112",   "",  "44 – 147",    "U/L",    "Final"],
        ["Total Bilirubin",      "0.8",   "",  "0.2 – 1.2",   "mg/dL",  "Final"],
    ])

    story.append(Paragraph(
        "Reported by: Northwest Memorial Clinical Laboratory  |  CLIA #: 14D0965917",
        ParagraphStyle("sm", parent=S["Normal"], fontSize=7.5,
                       textColor=colors.grey)))
    story.append(Paragraph(
        "Interpreted by: Dr. Patricia Chen, MD, Pathology  |  NPI: 1847362910",
        ParagraphStyle("sm", parent=S["Normal"], fontSize=7.5)))
    story.append(Paragraph(
        "251 E Huron St, Chicago, IL 60611  |  Phone: (312) 555-4100  |  "
        "Fax: (312) 555-4199  |  Report date: 02/28/2025",
        ParagraphStyle("sm", parent=S["Normal"], fontSize=7.5)))

    doc.build(story)
    print("✓ sample_lab.pdf")


# ─────────────────────────────────────────────────────────────────────────────
# 3. Sleep Study Report
# ─────────────────────────────────────────────────────────────────────────────
def make_sleep():
    doc = _doc("sample_sleep.pdf", margins=0.6)
    S = styles
    lbl = ParagraphStyle("lbl", parent=S["Normal"],
                         fontName="Helvetica-Bold", fontSize=7.5,
                         textColor=colors.HexColor("#555"))
    mono = ParagraphStyle("mono", parent=S["Normal"],
                          fontName="Courier", fontSize=7.5, leading=10)
    story = []

    story.append(Paragraph(
        "POLYSOMNOGRAPHY REPORT — ATTENDED LEVEL I SLEEP STUDY",
        ParagraphStyle("h", parent=S["Title"], fontSize=12)))
    story.append(Paragraph(
        "Springfield Sleep Diagnostics Center  |  AASM-Accredited",
        ParagraphStyle("h2", parent=S["Normal"],
                       fontName="Helvetica-Bold", fontSize=8.5,
                       textColor=colors.HexColor("#7d3c98"))))
    story.append(HRFlowable(width="100%", thickness=1.5,
                            color=colors.HexColor("#7d3c98")))
    story.append(Spacer(1, 5))

    # Patient / referral info
    pi = Table([
        ["Patient:", "John A. Doe",                 "DOB:", "06/15/1951",  "MRN:", "CHI-00847291"],
        ["Address:", "1847 Maple Street",            "Gender:", "Male",    "Phone:", "(773) 555-0147"],
        ["City/ST/ZIP:", "Chicago, IL 60614",        "BMI:", "29.4",       "Neck:", "17.5 in"],
        ["Referring Physician:", "Dr. Sarah M. Brightwell, MD",
         "Ref. NPI:", "1982736450",  "Date Referred:", "03/01/2025"],
        ["Sleep Center:", "Springfield Sleep Diagnostics",
         "Technician:", "M. Valenzuela",  "Study Date:", "03/06/2025"],
        ["Interpreting MD:", "Dr. Alan Torres, MD",
         "Int. NPI:", "1029384756",  "Report Date:", "03/08/2025"],
        ["Payor:", "Blue Cross Blue Shield of Illinois",
         "Member ID:", "BCB00291847",  "Auth #:", "AUTH-20250306"],
    ], colWidths=[1.2*inch, 1.9*inch, 0.9*inch, 1.1*inch, 0.9*inch, 1.6*inch])
    pi.setStyle(TableStyle([
        ("FONTSIZE",  (0,0),(-1,-1), 7.5),
        ("FONTNAME",  (0,0),(0,-1), "Helvetica-Bold"),
        ("FONTNAME",  (2,0),(2,-1), "Helvetica-Bold"),
        ("FONTNAME",  (4,0),(4,-1), "Helvetica-Bold"),
        ("BACKGROUND",(0,0),(-1,-1), colors.HexColor("#f5eef8")),
        ("GRID",      (0,0),(-1,-1), 0.25, colors.grey),
        ("PADDING",   (0,0),(-1,-1), 3),
    ]))
    story.append(pi)
    story.append(Spacer(1, 10))

    story.append(Paragraph("SLEEP ARCHITECTURE SUMMARY", lbl))
    story.append(Spacer(1, 2))
    arch = Table([
        ["Parameter", "Patient Value", "% of TST", "Normal Range"],
        ["Total Recording Time (TRT)", "452 min", "—", "—"],
        ["Total Sleep Time (TST)", "387 min", "100%", "≥ 360 min"],
        ["Sleep Efficiency", "85.6%", "—", "≥ 85%"],
        ["Sleep Onset Latency", "14 min", "—", "< 20 min"],
        ["REM Onset Latency", "98 min", "—", "70 – 120 min"],
        ["WASO (Wake After Sleep Onset)", "51 min", "—", "< 30 min"],
        ["Stage N1", "58 min", "15.0%", "2 – 5%"],
        ["Stage N2", "194 min", "50.1%", "45 – 55%"],
        ["Stage N3 (SWS)", "62 min", "16.0%", "10 – 20%"],
        ["Stage R (REM)", "73 min", "18.9%", "20 – 25%"],
    ], colWidths=[2.6*inch, 1.3*inch, 1.0*inch, 1.7*inch])
    arch.setStyle(TableStyle([
        ("BACKGROUND", (0,0),(-1,0), colors.HexColor("#7d3c98")),
        ("TEXTCOLOR",  (0,0),(-1,0), colors.white),
        ("FONTNAME",   (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",   (0,0),(-1,-1), 7.5),
        ("GRID",       (0,0),(-1,-1), 0.25, colors.grey),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),
         [colors.HexColor("#fdf5ff"), colors.white]),
        ("PADDING",    (0,0),(-1,-1), 3),
    ]))
    story.append(arch)
    story.append(Spacer(1, 10))

    story.append(Paragraph("RESPIRATORY INDICES", lbl))
    story.append(Spacer(1, 2))
    resp = Table([
        ["Index", "Value", "Severity / Reference"],
        ["AHI — Overall (Apnea-Hypopnea Index)", "28.4 /hr", "Moderate OSA (15–29.9)"],
        ["AHI — NREM", "22.1 /hr", ""],
        ["AHI — REM", "47.8 /hr", "REM-predominant"],
        ["Obstructive Apneas", "41 events", ""],
        ["Mixed Apneas", "8 events", ""],
        ["Hypopneas", "133 events", ""],
        ["Central Apneas", "3 events", ""],
        ["RERA Index (UARS)", "4.2 /hr", ""],
        ["Oxygen Desaturation Index (ODI ≥3%)", "26.1 /hr", "Moderate"],
        ["Baseline SpO2", "96%", ""],
        ["Minimum SpO2", "82%", "ABNORMAL"],
        ["% Time SpO2 < 90%", "6.4%", "Clinically significant"],
        ["Snore Index", "112 /hr", "Frequent"],
    ], colWidths=[2.9*inch, 1.4*inch, 2.3*inch])
    resp.setStyle(TableStyle([
        ("BACKGROUND", (0,0),(-1,0), colors.HexColor("#7d3c98")),
        ("TEXTCOLOR",  (0,0),(-1,0), colors.white),
        ("FONTNAME",   (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",   (0,0),(-1,-1), 7.5),
        ("GRID",       (0,0),(-1,-1), 0.25, colors.grey),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),
         [colors.HexColor("#fdf5ff"), colors.white]),
        ("PADDING",    (0,0),(-1,-1), 3),
        ("TEXTCOLOR",  (1,12),(2,12), colors.HexColor("#c0392b")),
        ("FONTNAME",   (0,12),(2,12), "Helvetica-Bold"),
    ]))
    story.append(resp)
    story.append(Spacer(1, 10))

    story.append(Paragraph("INTERPRETATION & RECOMMENDATIONS", lbl))
    story.append(Spacer(1, 3))
    interp = [
        "Patient John A. Doe, DOB 06/15/1951, underwent attended Level I",
        "polysomnography on the night of March 6, 2025 at Springfield Sleep",
        "Diagnostics, 900 W. Madison St, Chicago, IL 60607.",
        "",
        "IMPRESSION: Moderate obstructive sleep apnea (AHI 28.4/hr), REM-predominant.",
        "Clinically significant nocturnal hypoxemia with SpO2 nadir of 82%.",
        "",
        "RECOMMENDATION: Auto-titrating CPAP (APAP) therapy, pressure range 6–14 cm H2O.",
        "HCPCS E0601 — CPAP device; E0561 — heated humidifier.",
        "",
        f"Referring Physician notified: Dr. Sarah M. Brightwell  |  (312) 555-0271",
        "Results faxed to ordering provider on 03/08/2025 at 14:22.",
        "",
        "Electronically signed: Dr. Alan Torres, MD  |  NPI: 1029384756  |  03/08/2025",
        "Springfield Sleep Diagnostics  |  900 W. Madison St, Chicago, IL 60607",
        "Phone: (312) 555-9200  |  Fax: (312) 555-9299  |  CLIA #: 14D1122334",
    ]
    for line in interp:
        story.append(Paragraph(line or " ", mono))

    doc.build(story)
    print("✓ sample_sleep.pdf")


# ─────────────────────────────────────────────────────────────────────────────
# 4. Clinical SOAP Note
# ─────────────────────────────────────────────────────────────────────────────
def make_soap():
    doc = _doc("sample_soap.pdf", margins=0.7)
    S = styles
    lbl = ParagraphStyle("lbl", parent=S["Normal"],
                         fontName="Helvetica-Bold", fontSize=8.5,
                         textColor=colors.HexColor("#1a5276"),
                         spaceBefore=6)
    mono = ParagraphStyle("mono", parent=S["Normal"],
                          fontName="Courier", fontSize=7.5, leading=10.5)
    story = []

    story.append(Paragraph(
        "PROGRESS NOTE — OUTPATIENT CLINIC VISIT",
        ParagraphStyle("h", parent=S["Title"], fontSize=12)))
    story.append(HRFlowable(width="100%", thickness=1.2,
                            color=colors.HexColor("#1a5276")))
    story.append(Spacer(1, 4))

    hdr = Table([
        ["Patient:", "John A. Doe",                  "DOB:", "06/15/1951",      "MRN:", "CHI-00847291"],
        ["Provider:", "Dr. Sarah M. Brightwell, MD", "NPI:", "1982736450",      "Date of Visit:", "03/14/2025"],
        ["Practice:", "Chicago Rehabilitation Associates",
         "Address:", "2200 N. Michigan Ave Ste 400, Chicago, IL 60611", "",  ""],
        ["Phone:", "(312) 555-0271",                 "Fax:", "(312) 555-0288",  "License #:", "IL-036-123456"],
        ["Payor:", "Blue Cross Blue Shield of IL",   "Member ID:", "BCB00291847", "Referral #:", "REF-20250301-0048"],
    ], colWidths=[0.9*inch, 2.1*inch, 0.8*inch, 2.1*inch, 1.0*inch, 1.1*inch])
    hdr.setStyle(TableStyle([
        ("FONTSIZE",  (0,0),(-1,-1), 7.5),
        ("FONTNAME",  (0,0),(0,-1), "Helvetica-Bold"),
        ("FONTNAME",  (2,0),(2,-1), "Helvetica-Bold"),
        ("FONTNAME",  (4,0),(4,-1), "Helvetica-Bold"),
        ("BACKGROUND",(0,0),(-1,-1), colors.HexColor("#ebf5fb")),
        ("GRID",      (0,0),(-1,-1), 0.25, colors.grey),
        ("PADDING",   (0,0),(-1,-1), 3.5),
    ]))
    story.append(hdr)
    story.append(Spacer(1, 8))

    sections = {
        "S — SUBJECTIVE": [
            "Mr. Doe is a 73-year-old male with a known history of relapsing-remitting",
            "multiple sclerosis (dx. January 12, 2023) who presents today for follow-up of",
            "progressive bilateral lower extremity weakness and functional mobility decline.",
            "He reports continued difficulty ambulating more than 10–15 feet without rest.",
            "He denies new falls since his last visit on 01/15/2025 but describes increasing",
            "fatigue and difficulty with community mobility. He lives at 1847 Maple Street,",
            "Chicago, IL 60614, alone. Daughter Jane Doe (773) 555-0184 is his emergency contact.",
            "Current medications include Tecfidera 240 mg BID, Baclofen 10 mg TID, and Vitamin D3.",
        ],
        "O — OBJECTIVE": [
            "Vitals:  BP 128/76  HR 72  RR 16  Temp 98.6°F  SpO2 97% on room air",
            "Weight: 195 lbs  Height: 5'10\"  BMI: 27.9",
            "",
            "Neurological: A&Ox3. CN II-XII intact. UE strength 4/5 bilaterally.",
            "LE strength 2/5 bilateral hip flexors, 3/5 knee extensors.",
            "Spasticity: Modified Ashworth Scale 2/4 bilateral LE.",
            "Sensation: Decreased light touch bilateral LE to knee level.",
            "",
            "Functional: FAC score 1/5. Unable to negotiate stairs. Timed Up-and-Go: 38 sec.",
            "Wheelchair propulsion: Unable to self-propel manual WC > 20 ft without fatigue.",
            "",
            "Recent labs (02/28/2025 — Northwestern Memorial Lab, Accession CHI-LAB-20250228-0042):",
            "  Hemoglobin 12.8 g/dL (L)  Creatinine 1.32 mg/dL (H)  eGFR 58 mL/min (L)",
            "",
            "Sleep study (03/06/2025 — Springfield Sleep Diagnostics, Dr. Alan Torres NPI 1029384756):",
            "  AHI 28.4/hr (Moderate OSA)  SpO2 nadir 82%  CPAP therapy recommended.",
        ],
        "A — ASSESSMENT": [
            "1. Multiple sclerosis, relapsing-remitting (G35) — stable, no recent exacerbation.",
            "2. Paraplegia, incomplete (G82.21) — progressive functional decline noted.",
            "3. Moderate obstructive sleep apnea (G47.33) — newly diagnosed.",
            "4. Mobility limitation — unable to ambulate safely without assistive device.",
            "   Patient does not meet criteria for manual WC self-propulsion; power mobility indicated.",
        ],
        "P — PLAN": [
            "1. Power Mobility Device: Ordering Group 3 PWC (K0856). CMN completed today 03/14/2025.",
            "   Submitted to Blue Cross Blue Shield of Illinois (Member ID: BCB00291847).",
            "   Supplier: Acme Medical Supply, Inc. (NPI: 1234567891)  (312) 555-0182.",
            "",
            "2. Sleep apnea: CPAP (E0601) ordered per sleep study recommendation.",
            "   Auth #: AUTH-20250306. CPAP setup scheduled for week of 03/17/2025.",
            "",
            "3. PT referral placed for LE strengthening and transfer training.",
            "4. Neurology follow-up: Dr. Mariana Vega, NPI 1738291047, appt 04/10/2025.",
            "5. Labs: Repeat CMP and CBC in 6 weeks (04/25/2025).",
            "6. RTC: 4 weeks or sooner if condition changes.",
            "",
            "Electronically signed: Dr. Sarah M. Brightwell, MD   Date: 03/14/2025 15:47",
            "NPI: 1982736450   DEA #: BW2847193   License: IL-036-123456",
            "Chicago Rehabilitation Associates | 2200 N. Michigan Ave Ste 400 | Chicago IL 60611",
            "(312) 555-0271  |  Fax: (312) 555-0288",
        ],
    }

    for title, lines in sections.items():
        story.append(Paragraph(title, lbl))
        for line in lines:
            story.append(Paragraph(line or " ", mono))

    doc.build(story)
    print("✓ sample_soap.pdf")


if __name__ == "__main__":
    make_cmn()
    make_lab()
    make_sleep()
    make_soap()
    print("\nAll samples generated.")
