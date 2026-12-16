import re, sys, zipfile, os

BASE = os.path.dirname(os.path.abspath(__file__))

def docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    import html
    xml = html.unescape(xml)
    lines = [l.strip() for l in xml.split("\n")]
    out = []
    for l in lines:
        if l:
            out.append(l)
        elif out and out[-1] != "":
            out.append("")
    return "\n".join(out)

def pptx_text(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        slides = sorted(
            [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)],
            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)),
        )
        out = []
        for i, n in enumerate(slides, 1):
            xml = z.read(n).decode("utf-8", "ignore")
            runs = re.findall(r"<a:t>(.*?)</a:t>", xml, flags=re.S)
            import html
            runs = [html.unescape(r) for r in runs]
            out.append(f"\n===== SLIDE {i} =====")
            out.append("\n".join(runs))
        notes = sorted([n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)])
        if notes:
            out.append("\n\n===== SPEAKER NOTES =====")
            for n in notes:
                xml = z.read(n).decode("utf-8", "ignore")
                runs = re.findall(r"<a:t>(.*?)</a:t>", xml, flags=re.S)
                if runs:
                    out.append(f"-- {n}: " + " ".join(runs))
        return "\n".join(out)

pptx_files = [f for f in os.listdir(BASE) if f.lower().endswith(".pptx")]
pptx_path = os.path.join(BASE, pptx_files[0]) if pptx_files else os.path.join(BASE, "missing.pptx")

targets = [
    (os.path.join(BASE, "..", "..", "..", "PROJECT_SYNOPSIS_DDOS_FINAL (1).docx"), "synopsis.txt", docx_text),
    (os.path.join(BASE, "DDoS_Project_Dataset_Description_Simple (1).docx"), "dataset_description.txt", docx_text),
    (pptx_path, "presentation.txt", pptx_text),
]

for path, outname, fn in targets:
    path = os.path.abspath(path)
    if not os.path.exists(path):
        print("MISSING:", path)
        continue
    txt = fn(path)
    dest = os.path.join(BASE, outname)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"OK {outname}: {len(txt)} chars, {txt.count(chr(10))} lines")
