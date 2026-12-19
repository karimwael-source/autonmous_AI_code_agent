"""IEEE conference-style letter pages with two 3.5-inch columns, rules and captions."""
from reportlab.lib.colors import HexColor, black
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

WIDTH = 252
LEFT = 45
GUTTER = 18
INK = HexColor("#173752")
TEAL = HexColor("#21635E")


class Paper:
    def __init__(self, path, title):
        self.c = Canvas(str(path), pagesize=(612, 792), invariant=True)
        self.c.setTitle(title)
        self.c.setAuthor("SW403 · Local SWE Agent Evaluation")
        self.x, self.y = LEFT, 740
        self.bottom = 49

    def label(self, x, y, text, size=9, face="Times-Roman", align="center", color=black):
        self.c.setFont(face, size)
        self.c.setFillColor(color)
        draw = {"center": self.c.drawCentredString, "left": self.c.drawString, "right": self.c.drawRightString}
        draw[align](x, y, text)

    def rule(self, x, y, width, weight=0.5):
        self.c.setStrokeColor(black)
        self.c.setLineWidth(weight)
        self.c.line(x, y, x + width, y)

    def start(self, number, title=None):
        self.number = number
        if number > 1:
            self.c.showPage()
        self.x, self.y = LEFT, 740
        if title:
            for line in title:
                self.label(306, self.y - 18, line, 23)
                self.y -= 26
            self.label(306, self.y - 13, "SW403   ·   AI in Modern Software Engineering   ·   Fall 2026", 11)
            self.y -= 34
        else:
            self.label(LEFT, 759, "SW403     /     LOCAL SOFTWARE REPAIR AGENTS", 7.5, "Times-Roman", "left", INK)
            self.label(567, 759, "EMPIRICAL EVALUATION     ·     FALL 2026", 7.5, "Times-Roman", "right", INK)
            self.rule(LEFT, 753, 522, 0.35)
        self.label(306, 29, str(number), 9)
        self.top = self.y

    def check(self):
        print("page", self.number, "column", 1 if self.x == LEFT else 2,
              "remaining points", round(self.y - self.bottom))
        if self.y < self.bottom - 3:
            raise ValueError(f"Page {self.number} column overflow: {self.y:.1f}")

    def right(self):
        self.check()
        self.x, self.y = LEFT + WIDTH + GUTTER, self.top

    def para(self, text, *, size=10, bold=False, indent=True, gap=4, leading=None):
        style = ParagraphStyle("paper", fontName="Times-Bold" if bold else "Times-Roman",
                               fontSize=size, leading=leading or size * 1.18, alignment=TA_JUSTIFY,
                               firstLineIndent=10 if indent else 0, textColor=black)
        paragraph = Paragraph(text, style)
        _, height = paragraph.wrap(WIDTH, 900)
        self.y -= height
        paragraph.drawOn(self.c, self.x, self.y)
        self.y -= gap

    def section(self, text):
        self.y -= 14
        self.label(self.x + WIDTH / 2, self.y, text, 10.2)
        self.y -= 7

    def sub(self, text):
        self.y -= 13
        self.label(self.x, self.y, text, 10, "Times-Italic", "left")
        self.y -= 5

    def table(self, num, title, rows, widths, size=8.6, row_h=13.3):
        if sum(widths) != WIDTH:
            raise ValueError("Wrong table width")
        self.y -= 10
        self.label(self.x + WIDTH / 2, self.y, "TABLE " + num, 8.7)
        self.y -= 11
        self.label(self.x + WIDTH / 2, self.y, title.upper(), 8.2)
        self.y -= 5
        self.rule(self.x, self.y, WIDTH, 0.75)
        for i, row in enumerate(rows):
            self.y -= row_h
            x = self.x
            for j, (value, w) in enumerate(zip(row, widths, strict=True)):
                face = "Times-Bold" if not i else "Times-Roman"
                if stringWidth(str(value), face, size) > w - 4:
                    raise ValueError(f"Table {num} cell too long: {value}")
                self.label(x + w - 2 if j else x + 2, self.y + 3.5, str(value), size, face, "right" if j else "left")
                x += w
            if not i:
                self.rule(self.x, self.y, WIDTH, 0.36)
        self.rule(self.x, self.y, WIDTH, 0.75)
        self.y -= 8

    def architecture(self):
        x, y = self.x, self.y - 5

        def node(dx, dy, width, line1, line2, color=INK):
            self.c.setFillColor(HexColor("#F4F7F8"))
            self.c.setStrokeColor(color)
            self.c.setLineWidth(0.65)
            self.c.rect(x + dx, y - dy - 29, width, 29, stroke=1, fill=1)
            self.label(x + dx + width / 2, y - dy - 12, line1, 8.2, "Helvetica-Bold", color=color)
            self.label(x + dx + width / 2, y - dy - 22, line2, 7.1, "Helvetica", color=color)

        def arrow(left, top, right, bottom, both=False):
            self.c.setStrokeColor(INK)
            self.c.setLineWidth(0.7)
            self.c.line(x + left, y - top, x + right, y - bottom)
            for u, v, direction in [(right, bottom, 1)] + ([(left, top, -1)] if both else []):
                for sign in (-1, 1):
                    dx, dy = (4 * direction, sign * 2) if top == bottom else (sign * 2, 4 * direction)
                    self.c.line(x + u, y - v, x + u - dx, y - v + dy)
        node(0, 0, 73, "OpenHands", "SDK + LiteLLM")
        node(90, 0, 72, "HTTP bridge", "optional proxy", TEAL)
        node(179, 0, 73, "Ollama", "local inference")
        arrow(73, 14, 90, 14, True)
        arrow(162, 14, 179, 14, True)
        arrow(36, 29, 36, 60, True)
        self.label(x + 41, y - 47, "tool I/O", 7.3, "Helvetica", "left")
        node(0, 60, 73, "Sandbox", "no network")
        node(90, 60, 72, "Patch", "frozen diff")
        node(179, 60, 73, "Grader", "clean sandbox")
        arrow(73, 74, 90, 74)
        arrow(162, 74, 179, 74)
        self.y = y - 95
        self.para("Fig. 1.  The agent receives terminal output. Only the grader sees the regression patch. The proxy is enabled in the paired condition.",
                  size=8.5, indent=False, gap=7)
