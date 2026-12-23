const fs = require("fs");
const D = require("docx");
const dims = JSON.parse(fs.readFileSync(__dirname + "/img_dims.json"));
const W = 9638; // A4 content width in DXA (margins 1134)
const NAVY = "1F3864", BLUE = "2E5597", GREY = "F3F4F6", HEAD = "D9E2F3";
let numCounter = 0;
const numConfigs = [{ reference: "bullets", levels: [{ level: 0, format: D.LevelFormat.BULLET, text: "\u2022", alignment: D.AlignmentType.LEFT,
  style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }];

function runs(text, base = {}) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).filter(Boolean).map((t) => {
    if (t.startsWith("**")) return new D.TextRun({ text: t.slice(2, -2), bold: true, ...base });
    if (t.startsWith("`")) return new D.TextRun({ text: t.slice(1, -1), font: "Courier New", size: (base.size || 22) - 2, ...base, });
    return new D.TextRun({ text: t, ...base });
  });
}
const p = (t, o = {}) => new D.Paragraph({ children: runs(t, o.run || {}), spacing: { after: 120, line: 300 }, alignment: o.align, keepNext: o.keepNext, ...(o.para || {}) });
const h1 = (t) => new D.Paragraph({ heading: D.HeadingLevel.HEADING_1, children: [new D.TextRun(t)], pageBreakBefore: true });
const h1n = (t) => new D.Paragraph({ heading: D.HeadingLevel.HEADING_1, children: [new D.TextRun(t)] });
const h2 = (t) => new D.Paragraph({ heading: D.HeadingLevel.HEADING_2, children: [new D.TextRun(t)] });
const h3 = (t) => new D.Paragraph({ heading: D.HeadingLevel.HEADING_3, children: [new D.TextRun(t)] });
const bullets = (items) => items.map((t) => new D.Paragraph({ numbering: { reference: "bullets", level: 0 }, children: runs(t), spacing: { after: 60, line: 288 } }));
function numbered(items) {
  const ref = "num" + ++numCounter;
  numConfigs.push({ reference: ref, levels: [{ level: 0, format: D.LevelFormat.DECIMAL, text: "%1.", alignment: D.AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 540, hanging: 320 } } } }] });
  return items.map((t) => new D.Paragraph({ numbering: { reference: ref, level: 0 }, children: runs(t), spacing: { after: 60, line: 288 } }));
}
function code(text) {
  const lines = text.replace(/^\n/, "").split("\n");
  return lines.map((l, i) => new D.Paragraph({
    children: [new D.TextRun({ text: l === "" ? " " : l, font: "Courier New", size: 17 })],
    shading: { type: D.ShadingType.CLEAR, fill: GREY, color: "auto" }, indent: { left: 120, right: 120 },
    spacing: { after: 0, before: i === 0 ? 80 : 0, line: 240 }, keepLines: true,
    border: { left: { style: D.BorderStyle.SINGLE, size: 12, color: BLUE, space: 6 } } }))
    .concat([new D.Paragraph({ children: [], spacing: { after: 100 } })]);
}
function table(headers, rows, widths, o = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const b = { style: D.BorderStyle.SINGLE, size: 4, color: "BFC5D2" };
  const borders = { top: b, bottom: b, left: b, right: b };
  const cell = (t, w, head, fill) => new D.TableCell({ width: { size: w, type: D.WidthType.DXA }, borders,
    shading: head ? { type: D.ShadingType.CLEAR, fill: HEAD, color: "auto" } : fill ? { type: D.ShadingType.CLEAR, fill, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: String(t).split("\n").map((ln) => new D.Paragraph({ children: runs(ln, { size: o.size || 18, bold: head ? true : undefined }), spacing: { after: 20, line: 250 } })) });
  return [new D.Table({ width: { size: total, type: D.WidthType.DXA }, columnWidths: widths,
    rows: [new D.TableRow({ tableHeader: true, cantSplit: true, children: headers.map((h, i) => cell(h, widths[i], true)) }),
      ...rows.map((r) => new D.TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, widths[i], false, o.firstColFill && i === 0 ? "F7F9FC" : null)) }))] }),
    new D.Paragraph({ children: [], spacing: { after: 140 } })];
}
const figNo = { n: 0 };
function img(key, width = 620, caption) {
  const d = dims[key];
  const out = [new D.Paragraph({ alignment: D.AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
    children: [new D.ImageRun({ type: "png", data: fs.readFileSync(d.path), transformation: { width, height: Math.round(width * d.h / d.w) },
      altText: { title: caption || key, description: caption || key, name: key } })] })];
  if (caption) out.push(new D.Paragraph({ alignment: D.AlignmentType.CENTER, spacing: { after: 200 },
    children: [new D.TextRun({ text: `Figure ${++figNo.n}. ${caption}`, italics: true, size: 18, color: "444444" })] }));
  return out;
}
function callout(text, fill = "EAF1FB") {
  return [new D.Paragraph({ children: runs(text, { size: 20 }), shading: { type: D.ShadingType.CLEAR, fill, color: "auto" },
    indent: { left: 200, right: 200 }, spacing: { before: 80, after: 160, line: 276 },
    border: { left: { style: D.BorderStyle.SINGLE, size: 18, color: BLUE, space: 8 } } })];
}
function build(title, subtitle, children, outFile, footerTitle) {
  const doc = new D.Document({
    creator: "Agentic MCP project", title,
    styles: {
      default: { document: { run: { font: "Arial", size: 22 } } },
      paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Arial", size: 34, bold: true, color: NAVY }, paragraph: { spacing: { before: 240, after: 160 }, keepNext: true, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Arial", size: 27, bold: true, color: BLUE }, paragraph: { spacing: { before: 260, after: 100 }, keepNext: true, outlineLevel: 1 } },
        { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Arial", size: 23, bold: true, color: "333333" }, paragraph: { spacing: { before: 200, after: 80 }, keepNext: true, outlineLevel: 2 } } ] },
    numbering: { config: numConfigs },
    sections: [{
      properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1200, bottom: 1100, left: 1134, right: 1134 } }, titlePage: true },
      headers: { default: new D.Header({ children: [new D.Paragraph({ alignment: D.AlignmentType.RIGHT,
        children: [new D.TextRun({ text: footerTitle, size: 16, color: "777777" })] })] }), first: new D.Header({ children: [new D.Paragraph("")] }) },
      footers: { default: new D.Footer({ children: [new D.Paragraph({ alignment: D.AlignmentType.CENTER,
        children: [new D.TextRun({ text: "Page ", size: 16, color: "777777" }), new D.TextRun({ children: [D.PageNumber.CURRENT], size: 16, color: "777777" }),
          new D.TextRun({ text: " of ", size: 16, color: "777777" }), new D.TextRun({ children: [D.PageNumber.TOTAL_PAGES], size: 16, color: "777777" })] })] }),
        first: new D.Footer({ children: [new D.Paragraph("")] }) },
      children }] });
  return D.Packer.toBuffer(doc).then((b) => fs.writeFileSync(outFile, b));
}
function cover(title, sub, meta) {
  const c = [new D.Paragraph({ spacing: { before: 2400 }, children: [] }),
    new D.Paragraph({ children: [new D.TextRun({ text: title, font: "Arial", size: 56, bold: true, color: NAVY })], spacing: { after: 200 } }),
    new D.Paragraph({ children: [new D.TextRun({ text: sub, size: 30, color: BLUE })], spacing: { after: 400 },
      border: { bottom: { style: D.BorderStyle.SINGLE, size: 12, color: BLUE, space: 8 } } })];
  meta.forEach(([k, v]) => c.push(new D.Paragraph({ spacing: { after: 80 }, children: [new D.TextRun({ text: k + ": ", bold: true, size: 22 }), new D.TextRun({ text: v, size: 22 })] })));
  return c;
}
module.exports = { D, W, p, h1, h1n, h2, h3, bullets, numbered, code, table, img, callout, build, cover, runs };
