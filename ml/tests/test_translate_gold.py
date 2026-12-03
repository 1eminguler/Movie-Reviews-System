"""translate_gold: ağa çıkılmaz; çevirmenler sahte, HTTP katmanı enjekte edilir."""

import csv
import json
from collections import Counter

import pytest

import translate_gold as tg
from annotation_io import LABELS


def write_gold(path, counts=None):
    counts = counts or {"positive": 116, "negative": 115, "neutral": 69}
    rows, next_id = [], 1
    for label, n in counts.items():
        for _ in range(n):
            rows.append((next_id, label, "single", f"review {next_id} " + "x" * (next_id % 7)))
            next_id += 1
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id", "label", "source", "review_text"])
        writer.writerows(rows)
    return path


class FakeTranslator:
    def __init__(self, name="fake", errors=(), drop=()):
        self.name = name
        self.errors = list(errors)
        self.drop = set(drop)
        self.calls: list[list[int]] = []

    def translate(self, items):
        self.calls.append([i for i, _ in items])
        if self.errors:
            raise self.errors.pop(0)
        return {i: f"TR: {t}" for i, t in items if i not in self.drop}


def no_sleep(_seconds):
    pass


# --- Seçim ----------------------------------------------------------------------------


def test_class_quotas_largest_remainder():
    assert tg.class_quotas({"positive": 116, "negative": 115, "neutral": 69}, 100) == {
        "positive": 39,
        "negative": 38,
        "neutral": 23,
    }
    assert sum(tg.class_quotas({"positive": 1, "negative": 1, "neutral": 1}, 2).values()) == 2


def test_class_quotas_rejects_oversized_sample():
    with pytest.raises(ValueError):
        tg.class_quotas({"positive": 1, "negative": 1, "neutral": 0}, 3)


def test_selection_is_deterministic_and_order_independent(tmp_path):
    rows = tg.read_gold(write_gold(tmp_path / "gold.csv"))

    first = tg.select_sample(rows)
    second = tg.select_sample(list(reversed(rows)))

    assert [r.id for r in first] == [r.id for r in second]
    assert [r.id for r in first] == sorted(r.id for r in first)
    assert len({r.id for r in first}) == tg.SAMPLE_SIZE
    assert [r.id for r in tg.select_sample(rows, random_state=7)] != [r.id for r in first]


def test_selection_preserves_class_proportions(tmp_path):
    rows = tg.read_gold(write_gold(tmp_path / "gold.csv"))

    counts = Counter(r.label for r in tg.select_sample(rows))

    assert counts == {"positive": 39, "negative": 38, "neutral": 23}
    for label in LABELS:
        gold_share = sum(r.label == label for r in rows) / len(rows)
        assert abs(counts[label] / 100 - gold_share) < 0.01


def test_read_gold_skips_invalid_labels(tmp_path):
    path = tmp_path / "gold.csv"
    path.write_text(
        "id,label,source,review_text\n1,positive,single,a\n2,,single,b\n3,mixed,single,c\n",
        encoding="utf-8",
    )

    assert [r.id for r in tg.read_gold(path)] == [1]


# --- Çıktı ve main ---------------------------------------------------------------------


def run_main(tmp_path, translator, *extra):
    gold = write_gold(tmp_path / "gold.csv")
    output = tmp_path / "turkish_eval.csv"
    code = tg.main(["--gold", str(gold), "--output", str(output), *extra], translators=[translator])
    return code, gold, output


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(tg.time, "sleep", no_sleep)


def test_main_writes_output_with_gold_labels(tmp_path):
    translator = FakeTranslator()

    code, gold, output = run_main(tmp_path, translator)

    assert code == 0
    gold_rows = {r.id: r for r in tg.read_gold(gold)}
    with open(output, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == tg.COLUMNS
        out = list(reader)
    assert len(out) == 100
    for row in out:
        source = gold_rows[int(row["id"])]
        assert row["label"] == source.label
        assert row["review_text"] == f"TR: {source.review_text}"
        assert int(row["source_text_len"]) == len(source.review_text)
    assert all(len(call) <= tg.GROUP_SIZE for call in translator.calls)
    assert len(translator.calls) == 20
    assert not tg.progress_path_for(output).exists()


def test_existing_complete_output_is_not_retranslated(tmp_path):
    run_main(tmp_path, FakeTranslator())
    again = FakeTranslator()

    code, _, _ = run_main(tmp_path, again)

    assert code == 0
    assert again.calls == []


def test_force_retranslates_and_discards_progress(tmp_path):
    run_main(tmp_path, FakeTranslator())
    progress = tg.progress_path_for(tmp_path / "turkish_eval.csv")
    progress.write_text(json.dumps({"translations": {"1": "eski"}}), encoding="utf-8")
    again = FakeTranslator()

    code, _, _ = run_main(tmp_path, again, "--force")

    assert code == 0
    assert sum(len(c) for c in again.calls) == 100


# --- Devam etme ------------------------------------------------------------------------


def test_interrupted_run_resumes_where_it_left_off(tmp_path):
    class FailsAfterThreeGroups(FakeTranslator):
        def translate(self, items):
            if len(self.calls) == 3:
                raise tg.TranslationError("kalıcı hata")
            return super().translate(items)

    code, _, output = run_main(tmp_path, FailsAfterThreeGroups())

    assert code == 2
    assert not output.exists()
    progress = tg.progress_path_for(output)
    saved = json.loads(progress.read_text(encoding="utf-8"))
    assert len(saved["translations"]) == 15
    done_ids = {int(i) for i in saved["translations"]}

    second = FakeTranslator()
    code, _, _ = run_main(tmp_path, second)

    assert code == 0
    retried = {i for call in second.calls for i in call}
    assert retried.isdisjoint(done_ids)
    assert len(retried) == 85
    assert not progress.exists()
    with open(output, encoding="utf-8", newline="") as f:
        assert len(list(csv.DictReader(f))) == 100


def test_missing_items_are_retried_on_next_run(tmp_path):
    gold = tg.read_gold(write_gold(tmp_path / "gold.csv"))
    dropped = tg.select_sample(gold)[0].id

    code, _, output = run_main(tmp_path, FakeTranslator(drop={dropped}))

    assert code == 2
    assert not output.exists()
    second = FakeTranslator()
    assert run_main(tmp_path, second)[0] == 0
    assert second.calls == [[dropped]]


def test_progress_ignores_ids_outside_sample(tmp_path):
    path = tmp_path / "p.json"
    tg.save_progress(path, {1: "a", 999: "b"}, {1: "gemini", 999: "groq"})

    assert tg.load_progress(path, [1, 2]) == ({1: "a"}, {1: "gemini"})


# --- Sağlayıcı zinciri -----------------------------------------------------------------


def test_gemini_rate_limit_switches_to_groq_for_rest_of_run(tmp_path):
    gemini = FakeTranslator("gemini", errors=[tg.RateLimitedError("429")])
    groq = FakeTranslator("groq")
    sample = tg.select_sample(tg.read_gold(write_gold(tmp_path / "gold.csv")))[:12]

    translations, providers = tg.translate_sample(
        sample, [gemini, groq], tmp_path / "p.json", sleep=no_sleep, log=lambda m: None
    )

    assert len(translations) == 12
    assert len(gemini.calls) == 1
    assert len(groq.calls) == 3
    assert set(providers.values()) == {"groq"}


def test_last_provider_rate_limit_waits_retry_after():
    waits = []
    groq = FakeTranslator("groq", errors=[tg.RateLimitedError("429", retry_after=7)])

    name, result = tg.translate_group([(1, "a")], [groq], waits.append, lambda m: None)

    assert (name, result) == ("groq", {1: "TR: a"})
    assert waits == [7]


def test_rate_limit_gives_up_after_retries():
    errors = [tg.RateLimitedError("429")] * (tg.RATE_LIMIT_RETRIES + 1)
    groq = FakeTranslator("groq", errors=errors)

    with pytest.raises(tg.RateLimitedError):
        tg.translate_group([(1, "a")], [groq], no_sleep, lambda m: None)


def test_transient_error_retries_then_falls_back_for_group_only():
    errors = [tg.TransientError("503")] * (len(tg.TRANSIENT_RETRY_DELAYS) + 1)
    gemini = FakeTranslator("gemini", errors=errors)
    groq = FakeTranslator("groq")
    active = [gemini, groq]

    name, _ = tg.translate_group([(1, "a")], active, no_sleep, lambda m: None)

    assert name == "groq"
    assert active == [gemini, groq]  # geçici hata Gemini'yi kalıcı olarak düşürmez
    assert len(gemini.calls) == len(tg.TRANSIENT_RETRY_DELAYS) + 1


def test_build_translators_without_gemini_key_uses_groq():
    translators = tg.build_translators({"GOOGLE_API_KEY": "", "GROQ_API_KEY": "k"})

    assert [t.name for t in translators] == ["groq"]
    assert translators[0].model == tg.DEFAULT_GROQ_MODEL


def test_build_translators_uses_backend_gemini_model():
    translators = tg.build_translators(
        {"GOOGLE_API_KEY": "g", "GEMINI_MODEL": "gemini-x", "GROQ_API_KEY": "k"}
    )

    assert [(t.name, t.model) for t in translators] == [
        ("gemini", "gemini-x"),
        ("groq", tg.DEFAULT_GROQ_MODEL),
    ]


def test_main_without_keys_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tg, "load_env", lambda: {})
    gold = write_gold(tmp_path / "gold.csv")

    code = tg.main(["--gold", str(gold), "--output", str(tmp_path / "o.csv")])

    assert code == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out


# --- HTTP gövdeleri ve yanıt ayrıştırma -------------------------------------------------


def test_gemini_request_and_response():
    sent = {}

    def post(url, body, headers):
        sent.update(url=url, body=body, headers=headers)
        text = json.dumps([{"id": 1, "text": "Harika film"}, {"id": 2, "text": " "}])
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    translator = tg.GeminiTranslator("secret", "gemini-x", post=post)

    assert translator.translate([(1, "Great movie"), (2, "Meh")]) == {1: "Harika film"}
    assert "gemini-x:generateContent" in sent["url"]
    assert "secret" not in sent["url"]
    assert sent["headers"] == {"x-goog-api-key": "secret"}
    assert "Great movie" in sent["body"]["contents"][0]["parts"][0]["text"]
    assert sent["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_groq_request_and_response():
    sent = {}

    def post(url, body, headers):
        sent.update(body=body, headers=headers)
        content = json.dumps({"translations": [{"id": 1, "text": "Berbat"}]})
        return {"choices": [{"message": {"content": content}}]}

    translator = tg.GroqTranslator("secret", "qwen/qwen3.8-27b", post=post)

    assert translator.translate([(1, "Awful")]) == {1: "Berbat"}
    assert sent["body"]["response_format"] == {"type": "json_object"}
    assert sent["body"]["reasoning_effort"] == "none"
    assert sent["headers"] == {"Authorization": "Bearer secret"}


@pytest.mark.parametrize(
    "response",
    [{}, {"candidates": []}, {"candidates": [{"content": {"parts": [{"text": "nope"}]}}]}],
)
def test_gemini_invalid_response_is_translation_error(response):
    translator = tg.GeminiTranslator("k", "m", post=lambda *a: response)

    with pytest.raises(tg.TranslationError) as info:
        translator.translate([(1, "a")])
    assert type(info.value) is tg.TranslationError


@pytest.mark.parametrize(
    ("status", "headers", "error", "retry_after"),
    [
        (429, {"retry-after": "12"}, tg.RateLimitedError, 12.0),
        (429, {}, tg.RateLimitedError, None),
        (503, {}, tg.TransientError, None),
        (408, {}, tg.TransientError, None),
        (400, {}, tg.TranslationError, None),
    ],
)
def test_http_errors_are_mapped_without_leaking_headers(
    monkeypatch, status, headers, error, retry_after
):
    import email.message
    import urllib.error

    def fake_urlopen(request, timeout):
        message = email.message.Message()
        for key, value in headers.items():
            message[key] = value
        raise urllib.error.HTTPError(request.full_url, status, "err", message, None)

    monkeypatch.setattr(tg.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(error) as info:
        tg.http_post_json("https://example.invalid", {}, {"Authorization": "Bearer secret"})

    assert type(info.value) is error
    assert "secret" not in str(info.value)
    if error is tg.RateLimitedError:
        assert info.value.retry_after == retry_after


def test_network_error_is_transient(monkeypatch):
    import urllib.error

    def fake_urlopen(request, timeout):
        raise urllib.error.URLError("yok")

    monkeypatch.setattr(tg.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(tg.TransientError):
        tg.http_post_json("https://example.invalid", {}, {})


def test_parse_translations_skips_unwanted_and_duplicates():
    payload = {
        "translations": [
            {"id": 1, "text": " bir "},
            {"id": 2, "text": "iki"},
            {"id": 2, "text": "iki yine"},
            {"id": 9, "text": "dokuz"},
            {"id": "3", "text": "üç"},
            "bozuk",
        ]
    }

    assert tg.parse_translations(payload, [1, 2, 3]) == {1: "bir"}
    with pytest.raises(tg.TranslationError):
        tg.parse_translations({"x": 1}, [1])
