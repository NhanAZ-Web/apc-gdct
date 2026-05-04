from __future__ import annotations

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from teaching_notes import apply_teaching_notes


ROOT = Path(__file__).resolve().parents[1]
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def iter_paragraph_runs(path: Path):
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))

    for paragraph in root.findall(".//w:p", WORD_NS):
        runs = []
        for run in paragraph.findall(".//w:r", WORD_NS):
            text = "".join((node.text or "") for node in run.findall(".//w:t", WORD_NS))
            if not text:
                continue

            properties = run.find("w:rPr", WORD_NS)
            is_underlined = properties is not None and properties.find("w:u", WORD_NS) is not None
            runs.append((text, is_underlined))

        paragraph_text = "".join(text for text, _ in runs).strip()
        if paragraph_text:
            yield paragraph_text, runs


def detect_underlined_answer(runs: list[tuple[str, bool]]) -> str | None:
    underlined_text = "".join(text for text, is_underlined in runs if is_underlined).upper()
    match = re.search(r"[ABCD]", underlined_text)
    return match.group(0) if match else None


def strip_question_prefix(text: str) -> str:
    return re.sub(r"^Câu\s*\d+\s*[\.:]\s*", "", text, flags=re.IGNORECASE).strip()


def parse_dense_question(text: str) -> tuple[str, dict[str, str]]:
    matches = [
        (match.group(1), match.start(), match.end())
        for match in re.finditer(r"([ABCD])\.\s*", text)
    ]

    # Some source questions omit punctuation between options, e.g. "...sản xuấtB.".
    # Walk the expected A-D labels in order so abbreviations in the question such as
    # "C. Mác" are ignored before the first A option.
    option_marks = []
    search_from = 0
    for label in "ABCD":
        found = next((item for item in matches if item[0] == label and item[1] >= search_from), None)
        if found is None:
            option_marks = None
            break
        option_marks.append(found)
        search_from = found[2]

    if option_marks is None:
        raise ValueError(f"Không tìm thấy đủ lựa chọn A-D trong câu: {text[:120]}")

    question = strip_question_prefix(text[: option_marks[0][1]].strip())
    options: dict[str, str] = {}
    for index, (letter, _start, end) in enumerate(option_marks):
        next_start = option_marks[index + 1][1] if index + 1 < len(option_marks) else len(text)
        options[letter] = text[end:next_start].strip()

    return question, options


def parse_ktct(path: Path) -> list[dict]:
    questions = []
    current: dict | None = None

    for text, runs in iter_paragraph_runs(path):
        if re.match(r"^Câu\s*\d+\s*[\.:]", text, re.IGNORECASE):
            if current:
                questions.append(current)
            current = {
                "question": strip_question_prefix(text),
                "options": {},
                "answer": None,
                "topic": "Kinh tế chính trị",
            }
            continue

        option_match = re.match(r"^([abcdABCD])\s*\.\s*(.*)$", text, re.DOTALL)
        if option_match and current:
            key = option_match.group(1).upper()
            current["options"][key] = option_match.group(2).strip()
            if detect_underlined_answer(runs) == key:
                current["answer"] = key

    if current:
        questions.append(current)

    return questions


def parse_philosophy(path: Path) -> list[dict]:
    questions = []

    for text, runs in iter_paragraph_runs(path):
        if not re.match(r"^Câu\s*\d+\s*[\.:]", text, re.IGNORECASE):
            continue

        question, options = parse_dense_question(text)
        questions.append(
            {
                "question": question,
                "options": options,
                "answer": detect_underlined_answer(runs),
                "topic": "Triết học",
            }
        )

    return questions


def main() -> None:
    ktct_path = ROOT / "phan ktct.docx"
    philosophy_path = next(ROOT.glob("40*câu*triết*học.docx"))
    questions = parse_ktct(ktct_path) + parse_philosophy(philosophy_path)

    for index, question in enumerate(questions, start=1):
        question["id"] = index
    apply_teaching_notes(questions)

    invalid = [
        (index, question)
        for index, question in enumerate(questions, start=1)
        if set(question["options"]) != set("ABCD")
        or question["answer"] not in set("ABCD")
        or not question.get("explanation")
        or not question.get("example")
    ]
    if invalid:
        details = "\n".join(f"Câu {index}: {question}" for index, question in invalid[:10])
        raise ValueError(f"Có {len(invalid)} câu chưa parse đúng:\n{details}")

    data = {
        "title": "Ôn tập trắc nghiệm Giáo dục Chính trị",
        "subtitle": "Kinh tế chính trị & Triết học Mác - Lênin",
        "source": "Cao Đẳng Việt Mỹ",
        "questions": questions,
    }

    output_path = ROOT / "questions.json"
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {output_path} with {len(questions)} questions.")


if __name__ == "__main__":
    main()
