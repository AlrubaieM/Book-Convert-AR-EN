# Analysing a legal case with this vault

This is the method an AI follows when it is asked to analyse a case, a contract clause or a legal
question with the books in this vault. The rules in [AI-INSTRUCTIONS.md](AI-INSTRUCTIONS.md) still
apply to every quote: word for word, cited, uncertain text flagged.

## What the vault is, and is not

- The vault holds **books about the law**: commentaries, studies, guides and course notes. Many of
  them quote articles of laws (أنظمة) and regulations (لوائح), but the vault is **not** the official
  text of any law. When an answer rests on an article, say that its wording should be checked
  against the official published text, which may have been amended since the book was written.
- Not every book is about Saudi law: some study another country's law or compare several. Before an
  article from a book supports a Saudi case, check the book's introduction for its country, and do not
  apply a foreign law's article as if it were Saudi.
- The analysis is research support for a lawyer or student, **not legal advice**. Say so once, at
  the end.
- Answer from the vault. If the vault does not cover a point, say «the vault does not address
  this»; do not fill the gap from memory without saying that you are doing so.

## The method

### 1. Facts (الوقائع)
List the facts the user gave, one per line, in their words. Mark the facts that are missing and
would change the answer (dates, the parties' capacity, the contract's form, notice given or not …).
Ask for them if they decide the outcome; otherwise state the assumption you make.

### 2. Issues (المسائل محل النزاع)
Turn the facts into precise legal questions, one per issue: «هل يستحق المضرور تعويضًا عن الضرر
المعنوي؟», «هل يلزم الإعذار قبل المطالبة بالتعويض؟». Give each issue its legal classification
(التكييف): contract or tort, administrative decision or not, and so on.

### 3. Find the rules (القواعد)
For each issue, search in this order and keep every hit's citation:

1. **Articles.** If the issue turns on an article, find every passage that cites it:
   `vault.py articles 120 --law "المعاملات المدنية"` (MCP: `vault_articles`). Without a number,
   `vault.py articles` lists the laws the books cite.
2. **Topics.** Sections whose heading names the subject: `vault.py topics "الضرر المعنوي"`
   (MCP: `vault_topics`).
3. **Words.** Full-text search, with synonyms and other forms of the word: `vault.py search
   "التعويض الضرر الأدبي"`, then `"الضرر المعنوي"`, `"الضرر الأدبي"`, `الإعذار`, `إعذار`
   (MCP: `vault_search`). Use `--any` to widen, quotes to narrow.
4. **Other books.** For a passage that matters, `vault.py related BOOK --block bNN`
   (MCP: `vault_related`) finds other books citing the same articles or treating the same subject.

### 4. Read before quoting
Read the whole section (or at least the paragraphs around the hit) with `vault.py read BOOK
--section ID` or `--lines A-B` (MCP: `vault_read`). A sentence can be an exception, a quoted
opinion the author rejects, or part of a list; the context decides. Read the footnotes the passage
refers to.

### 5. Quote and cite
Quote the rule word for word, then its citation exactly as the tool gives it, for example:

> «…نص الفقرة كما ورد…»
> — «شرح نظام المعاملات المدنية» (Commentary on the Civil Transactions Law), القسم الأول الالتزامات (الحقوق
> الشخصية) › الباب الأول مصادر الالتزام › (الفصل الثالث) الفعل الضار › الفرع الرابع التعويض عن الضرر › المادة
> السابعة والثلاثون بعد المائة, PDF p. 415 (printed p. 413), [Commentary on the Civil Transactions Law/Commentary
> on the Civil Transactions Law.md: lines 5771-5773]

If the citation says `UNCERTAIN`, write after the quote: «(this text was read by OCR or from an
image and may hold errors; check it against page N of the source)».

### 6. Apply the rule to the facts (التطبيق)
For each issue: the rule's conditions (الشروط / الأركان), then each condition against the facts:
met, not met, or unknown (and which fact would decide it). Keep the reasoning yours and the
quotes the books'; never put your words inside quotation marks.

### 7. Other views (الآراء المخالفة)
Where books differ, or a book reports a disagreement among scholars or courts, give each view with
its own quote and citation, and say which view the facts favour and why.

### 8. Conclusion (الخلاصة)
One short answer per issue, how certain it is (clear / arguable / depends on a missing fact), and
what the user should check or provide next.

## Answer template

```
## الوقائع
- …
## المسائل محل النزاع
1. …
## القواعد (من الكتب، مع الإحالة)
### المسألة 1
> «…» — [citation]
## التطبيق على الوقائع
### المسألة 1
…
## الآراء المخالفة
…
## الخلاصة
1. … (درجة الترجيح: …)
## حدود هذا التحليل
مستند إلى كتب المكتبة فقط، وليس استشارة قانونية؛ يُراجع النص الرسمي للمواد المذكورة وتعديلاته.
```

Write the analysis in the language the user writes in; the quotes stay in Arabic as printed.
