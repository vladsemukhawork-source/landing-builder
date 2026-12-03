#!/usr/bin/env python3
"""Автопроверка лендинга по правилам скилла landing-builder.

Использование:  python3 check_landing.py путь/к/index.html
Работает на готовом HTML (для React/Vue — на собранной или сохранённой
странице). Только стандартная библиотека Python 3.8+.

Проверяет то, что можно посчитать: объём текста по блокам, заголовки,
кнопки, форму, мета-теги, запрещённые слова и шаблоны, метки [ПОДТВЕРДИТЬ].
Смысл, язык клиента и логику истории проверяй по checklist.md сам.
"""
import re
import sys
from html.parser import HTMLParser

LIMITS = {
    "block_words": 90,      # блок целиком, без FAQ, формы и визуала
    "solution_words": 150,  # блок «Решение» (id="solution")
    "h2_words": 8,
    "value_words": 12,      # фраза ценности под названием
    "faq_answer_words": 50,
    "list_items": 4,
    "page_words_max": 800,  # без FAQ
    "sections_max": 10,
}

BANNED_WORDS = [
    "уникальн", "инновацион", "эффективн", "комплексн", "качественн",
    "лучший", "лучшее", "мощн", "бесшовн", "на новый уровень",
    "раскройте потенциал", "откройте для себя", "революцион",
    "современн", "на базе ии", "умная систем", "в современном мире",
    "мы рады предложить",
]
AI_PATTERNS = [
    (r"\bэто не просто\b", "«Это не просто X — это Y»"),
    (r"\bбольше,? чем\b", "«Больше, чем X»"),
    (r"\bне [а-яё]+(?: [а-яё]+)?, а [а-яё]+", "«не X, а Y»"),
    (r"\bбез [а-яё]+,\s*без [а-яё]+", "перечисление «без X, без Y»"),
    (r"[а-яё]+\?\s+[А-ЯЁ][^?.!]{0,40}[.!]", "вопрос и сам себе ответ"),
]
WEAK_BUTTONS = {"отправить", "подробнее", "узнать больше", "далее", "submit"}
SKIP_TAGS = {"script", "style", "noscript", "svg", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr"}


def words(text):
    return re.findall(r"[0-9A-Za-zА-Яа-яЁё][0-9A-Za-zА-Яа-яЁё%\-]*", text)


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children, self.text = [], []

    def all_text(self, skip_visual=False):
        out = list(self.text)
        for c in self.children:
            if c.tag in SKIP_TAGS:
                continue
            if skip_visual and "data-visual" in c.attrs:
                continue
            out.append(c.all_text(skip_visual))
        return " ".join(t for t in out if t).strip()

    def find(self, pred):
        res = []
        for c in self.children:
            if pred(c):
                res.append(c)
            res.extend(c.find(pred))
        return res

    def ancestor(self, tag):
        p = self.parent
        while p is not None:
            if p.tag == tag:
                return p
            p = p.parent
        return None


class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", [], None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        if data.strip():
            self.cur.text.append(" ".join(data.split()))


def label(sec):
    return sec.attrs.get("id") or sec.attrs.get("class") or "без id"


def main(path):
    html = open(path, encoding="utf-8").read()
    p = Parser()
    p.feed(html)
    root = p.root
    issues, notes = [], []

    def warn(msg):
        issues.append(msg)

    # --- мета ---
    title = root.find(lambda n: n.tag == "title")
    if not title or not title[0].all_text():
        warn("Нет <title>")
    metas = {(m.attrs.get("name") or m.attrs.get("property") or ""): m.attrs.get("content", "")
             for m in root.find(lambda n: n.tag == "meta")}
    for key in ("description", "og:title", "og:description", "og:image"):
        if not metas.get(key):
            warn(f"Нет meta {key}")
    if "viewport" not in metas:
        warn("Нет meta viewport — страница не будет адаптивной")
    htmltag = root.find(lambda n: n.tag == "html")
    if htmltag and not htmltag[0].attrs.get("lang"):
        warn("Нет lang у <html>")

    # --- h1 и первый экран ---
    h1s = root.find(lambda n: n.tag == "h1")
    if len(h1s) != 1:
        warn(f"<h1> должен быть один (название продукта), найдено: {len(h1s)}")
    sections = root.find(lambda n: n.tag == "section")
    if h1s:
        h1 = h1s[0]
        notes.append(f"Название (h1): «{h1.all_text()}»")
        if "?" in h1.all_text():
            warn("В <h1> вопрос — на первом экране должно быть название продукта")
        if len(words(h1.all_text())) > 5:
            warn(f"<h1> длинный ({len(words(h1.all_text()))} слов) — это должно быть название, а фраза ценности отдельно")
        hero = h1.ancestor("section") or h1.parent
        paras = [n for n in hero.find(lambda n: n.tag == "p") if n.all_text()]
        if paras:
            v = paras[0].all_text()
            notes.append(f"Фраза ценности: «{v}» ({len(words(v))} слов)")
            if len(words(v)) > LIMITS["value_words"]:
                warn(f"Фраза ценности длиннее {LIMITS['value_words']} слов")
            if "?" in v:
                warn("Фраза ценности — вопрос")
        else:
            warn("Под названием нет фразы ценности (<p> в первом блоке)")

    # --- блоки ---
    if len(sections) > LIMITS["sections_max"]:
        warn(f"Блоков {len(sections)} — больше {LIMITS['sections_max']}, ищи повторы")
    page_words = 0
    rows = []
    for s in sections:
        lab = label(s)
        is_faq = bool(s.find(lambda n: n.tag == "details")) or "faq" in lab.lower()
        is_form = bool(s.find(lambda n: n.tag == "form"))
        # текст без формы
        t = s.all_text(skip_visual=True)
        if is_form:
            form_txt = " ".join(f.all_text(True) for f in s.find(lambda n: n.tag == "form"))
            n = max(0, len(words(t)) - len(words(form_txt)))
        else:
            n = len(words(t))
        if not is_faq:
            page_words += n
        kind = "FAQ" if is_faq else "форма" if is_form else ""
        rows.append((lab, n, kind))
        limit = LIMITS["solution_words"] if s.attrs.get("id") == "solution" else LIMITS["block_words"]
        if not (is_faq or is_form) and n > limit:
            warn(f"Блок «{lab}»: {n} слов (лимит {limit}) — сократи")
        for h2 in s.find(lambda n: n.tag == "h2"):
            hw = len(words(h2.all_text()))
            if hw > LIMITS["h2_words"]:
                warn(f"Заголовок длиннее {LIMITS['h2_words']} слов: «{h2.all_text()}»")
            if h2.all_text().strip().lower() in {"возможности", "о продукте", "преимущества", "о нас", "функции"}:
                warn(f"Заголовок-рубрика: «{h2.all_text()}» — нужен заголовок-мысль")
        if not s.find(lambda n: n.tag == "h2") and not s.find(lambda n: n.tag == "h1"):
            warn(f"Блок «{lab}» без <h2>")
        if is_faq:
            for d in s.find(lambda n: n.tag == "details"):
                summ = " ".join(x.all_text() for x in d.find(lambda n: n.tag == "summary"))
                ans = len(words(d.all_text())) - len(words(summ))
                if ans > LIMITS["faq_answer_words"]:
                    warn(f"Ответ в FAQ длиннее {LIMITS['faq_answer_words']} слов: «{summ}» ({ans})")
    if page_words > LIMITS["page_words_max"]:
        warn(f"На странице {page_words} слов без FAQ (ориентир 500–{LIMITS['page_words_max']})")

    # --- списки ---
    for ul in root.find(lambda n: n.tag in ("ul", "ol")):
        if ul.ancestor("form") or ul.ancestor("nav") or ul.ancestor("footer"):
            continue
        items = [c for c in ul.children if c.tag == "li"]
        if len(items) > LIMITS["list_items"]:
            warn(f"Список из {len(items)} пунктов (лимит {LIMITS['list_items']}): «{items[0].all_text()[:40]}…»")

    # --- кнопки и форма ---
    forms = root.find(lambda n: n.tag == "form")
    form_ids = set()
    for f in forms:
        if f.attrs.get("id"):
            form_ids.add(f.attrs["id"])
        sec = f.ancestor("section")
        if sec is not None and sec.attrs.get("id"):
            form_ids.add(sec.attrs["id"])
    if not forms:
        warn("Нет формы (<form>) — проверь, что целевое действие доступно")
    cta = [a for a in root.find(lambda n: n.tag == "a")
           if a.attrs.get("href", "").lstrip("#") in form_ids and a.attrs.get("href", "").startswith("#")]
    cta_texts = sorted({a.all_text() for a in cta if a.all_text()})
    notes.append(f"Кнопок к форме: {len(cta)}; формулировки: {cta_texts}")
    if len(cta) < 3:
        warn("Меньше 3 кнопок к форме (нужны: шапка, первый экран, после «Решения», «Как начать»)")
    if len(cta_texts) > 1:
        warn(f"Разные формулировки кнопки целевого действия: {cta_texts}")
    header = root.find(lambda n: n.tag == "header")
    if header and not header[0].find(lambda n: n.tag == "a" and n.attrs.get("href", "").lstrip("#") in form_ids):
        warn("В шапке нет кнопки целевого действия")
    for b in root.find(lambda n: n.tag in ("button", "a") or (n.tag == "input" and n.attrs.get("type") == "submit")):
        bt = (b.all_text() or b.attrs.get("value", "")).strip().lower()
        if bt in WEAK_BUTTONS:
            warn(f"Слабая кнопка: «{bt}»")
    for f in forms:
        inputs = f.find(lambda n: n.tag in ("input", "select", "textarea"))
        names = " ".join(i.attrs.get("name", "") for i in inputs)
        if not any(i.attrs.get("type") == "checkbox" for i in inputs):
            warn("В форме нет согласия на обработку персональных данных")
        if "utm" not in names:
            warn("В форме нет скрытых полей UTM")
        visible = [i for i in inputs if i.attrs.get("type") not in ("hidden", "checkbox", "submit")]
        if len(visible) > 5:
            warn(f"В форме {len(visible)} видимых полей — оставь имя, контакт и до 2 квалифицирующих")

    # --- тексты ---
    body = root.find(lambda n: n.tag == "body")
    full = body[0].all_text() if body else root.all_text()
    low = full.lower()
    def in_quotes(i):
        return full[:i].count("«") > full[:i].count("»")

    for w in BANNED_WORDS:
        for m in re.finditer(w, low):
            if in_quotes(m.start()):
                continue
            ctx = full[max(0, m.start() - 25): m.end() + 25]
            warn(f"Слово-пустышка «{w}…»: «…{ctx}…»")
            break
    for pat, name in AI_PATTERNS:
        flags = re.I if "А-ЯЁ" not in pat else 0
        for m in re.finditer(pat, full, flags):
            if name.startswith("вопрос") and any(m.group(0) in d.all_text() for d in root.find(lambda n: n.tag == "details")):
                continue
            warn(f"Признак ИИ-текста {name}: «{m.group(0)[:70]}»")
            break
    caps = [n.all_text() for n in root.find(lambda n: n.tag not in SKIP_TAGS and n.text)
            if len([w for w in words(" ".join(n.text)) if w.isalpha() and len(w) >= 3]) >= 2
            and " ".join(n.text).isupper()]
    if caps:
        warn(f"Текст капсом: {caps[:3]}")
    if "!" in re.sub(r"<[^>]+>", "", " ".join(n.all_text() for n in sections)):
        warn("Восклицательные знаки в текстах")
    todo = re.findall(r"\[ПОДТВЕРДИТЬ[^\]]*\]", full)

    # --- изображения ---
    for img in root.find(lambda n: n.tag == "img"):
        if not img.attrs.get("alt"):
            warn(f"Картинка без alt: {img.attrs.get('src', '')[:60]}")

    # --- отчёт ---
    print(f"Файл: {path}\n")
    for n in notes:
        print("·", n)
    print("\nБлоки (слов):")
    for lab, n, kind in rows:
        mark = f" [{kind}]" if kind else ""
        print(f"  {lab:<22} {n:>4}{mark}")
    print(f"  {'итого без FAQ':<22} {page_words:>4}")
    print(f"\nМетки [ПОДТВЕРДИТЬ]: {len(todo)}")
    for t in todo:
        print("  -", t)
    print()
    if issues:
        print(f"Замечаний: {len(issues)}")
        for i in issues:
            print("  ⚠", i)
        sys.exit(1)
    print("✅ Автопроверка пройдена. Остальное — по checklist.md.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])
