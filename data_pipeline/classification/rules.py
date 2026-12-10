"""Resource-type rules. Edit here to tune classification; tests pin the behaviour.

Each rule lists English keywords (matched on word boundaries), Bangla keywords
(substring match), file extensions and MIME prefixes. Weights per field are
defined in :mod:`data_pipeline.classification.classifier`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TypeRule:
    resource_type: str
    keywords: tuple[str, ...] = ()
    bangla: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ()
    mime_prefixes: tuple[str, ...] = ()


TYPE_RULES: tuple[TypeRule, ...] = (
    TypeRule(
        "syllabus",
        ("syllabus", "syllabi", "curriculum", "course outline", "exam content outline"),
        ("সিলেবাস", "পাঠ্যসূচি", "শিক্ষাক্রম"),
    ),
    TypeRule("prospectus", ("prospectus", "admission brochure"), ("প্রসপেক্টাস",)),
    TypeRule(
        "admission_circular",
        (
            "admission circular",
            "admission notice",
            "admission announcement",
            "apply now",
            "admission test",
            "admission requirements",
            "admission",
        ),
        ("ভর্তি বিজ্ঞপ্তি", "ভর্তি সার্কুলার", "ভর্তি পরীক্ষা", "ভর্তি"),
    ),
    TypeRule(
        "exam_notice",
        (
            "exam schedule",
            "examination schedule",
            "exam routine",
            "admit card",
            "seat plan",
            "examination notice",
            "exam notice",
            "result",
            "results",
            "notice",
            "circular",
        ),
        ("পরীক্ষার সময়সূচি", "রুটিন", "প্রবেশপত্র", "নোটিশ", "বিজ্ঞপ্তি", "ফলাফল"),
    ),
    TypeRule(
        "past_paper",
        (
            "question paper",
            "question papers",
            "previous year question",
            "past paper",
            "past papers",
            "previous questions",
            "question bank",
        ),
        ("প্রশ্নপত্র", "বিগত বছরের প্রশ্ন", "প্রশ্ন ব্যাংক"),
    ),
    TypeRule(
        "sample_questions",
        (
            "sample question",
            "sample questions",
            "sample test",
            "sample tests",
            "practice test",
            "practice tests",
            "mock test",
            "sample paper",
            "specimen paper",
            "practice questions",
        ),
        ("নমুনা প্রশ্ন", "মডেল টেস্ট"),
    ),
    TypeRule(
        "marking_scheme",
        ("marking scheme", "mark scheme", "answer key", "answer keys", "model answers"),
        ("উত্তরমালা", "সমাধান"),
    ),
    TypeRule(
        "assessment_rubric",
        (
            "band descriptors",
            "band descriptor",
            "rubric",
            "rubrics",
            "assessment criteria",
            "scoring guide",
            "marking criteria",
        ),
    ),
    TypeRule(
        "exam_guide",
        (
            "test format",
            "exam format",
            "test specification",
            "about the test",
            "test taker",
            "test takers",
            "format of the test",
            "scoring",
            "test day",
            "exam structure",
        ),
    ),
    TypeRule("textbook", ("textbook", "textbooks", "open textbook"), ("পাঠ্যপুস্তক", "পাঠ্যবই")),
    TypeRule(
        "study_guide",
        (
            "study guide",
            "preparation guide",
            "preparation tips",
            "how to prepare",
            "tutorial",
            "lesson",
            "lessons",
            "course",
        ),
        ("প্রস্তুতি", "গাইড"),
    ),
    TypeRule(
        "research_paper",
        ("arxiv", "proceedings", "journal article", "research paper", "conference paper", "doi"),
    ),
    TypeRule(
        "statistical_dataset",
        (
            "statistics",
            "statistical",
            "indicator",
            "indicators",
            "census",
            "survey data",
            "time series",
            "gdp",
            "population data",
        ),
        ("পরিসংখ্যান", "জরিপ"),
        (".xlsx", ".xls"),
    ),
    TypeRule(
        "dataset",
        (
            "dataset",
            "datasets",
            "corpus",
            "corpora",
            "benchmark",
            "annotated data",
            "speech corpus",
        ),
        ("ডেটাসেট",),
        (".csv", ".jsonl", ".parquet", ".tsv"),
    ),
    TypeRule(
        "vocabulary_resource",
        ("vocabulary", "word list", "wordlist", "wordnet", "dictionary", "glossary", "lexicon"),
        ("শব্দভান্ডার", "অভিধান"),
    ),
    TypeRule("transcript", ("transcript", "transcripts", "subtitles"), (), (".srt", ".vtt")),
    TypeRule(
        "audio",
        ("audio", "podcast", "listening audio"),
        (),
        (".mp3", ".wav", ".ogg", ".flac", ".m4a"),
        ("audio/",),
    ),
    TypeRule("video", ("video", "videos", "webinar"), (), (".mp4", ".webm", ".mov"), ("video/",)),
    TypeRule(
        "image",
        ("image", "images", "photo"),
        (),
        (".png", ".jpg", ".jpeg", ".svg", ".webp"),
        ("image/",),
    ),
    TypeRule(
        "article",
        ("article", "news", "blog", "explainer", "learning english"),
        ("প্রবন্ধ", "সংবাদ"),
    ),
)

# Source categories that suggest a default type when nothing else matches.
CATEGORY_DEFAULT_TYPE: dict[str, str] = {
    "research_dataset": "dataset",
    "current_affairs": "article",
}
