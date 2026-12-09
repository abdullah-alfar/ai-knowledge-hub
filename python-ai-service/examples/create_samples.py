"""Rebuild the small fictional sample files; no models or extra PDF writer needed."""

from pathlib import Path

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

root = Path(__file__).parent / "samples"
text = (root / "policies.txt").read_text()
(root / "policies.md").write_text("# " + text, encoding="utf-8")
document = Document()
for paragraph in text.split("\n\n"):
    document.add_paragraph(paragraph.strip())
document.add_table(rows=1, cols=2).rows[0].cells[0].text = "Owner: Training Team"
document.save(root / "policies.docx")
writer = PdfWriter()
font = DictionaryObject(
    {
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }
)
for paragraph in text.split("\n\n"):
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    import textwrap

    commands = ["BT /F1 12 Tf 50 740 Td 16 TL"]
    for line in textwrap.wrap(paragraph, width=75):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append(f"({escaped}) Tj T*")
    commands.append("ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
writer.write(root / "policies.pdf")
print(f"Created fictional TXT/Markdown/DOCX/PDF fixtures in {root}")
