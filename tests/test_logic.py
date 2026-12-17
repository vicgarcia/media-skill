"""Unit tests for the logic that needs no media tools. Run: python3 -m unittest discover tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "media", "scripts"))

import fit_size  # noqa: E402
import scrub  # noqa: E402
import silence  # noqa: E402
import tools  # noqa: E402
import transcribe  # noqa: E402
import video_edit as ve  # noqa: E402


class Versions(unittest.TestCase):
    def test_ffmpeg(self):
        cases = {
            "ffmpeg version 8.1.1 Copyright (c) 2000-2026": (8, 1, 1),
            "ffmpeg version 6.1.1-3ubuntu5 Copyright": (6, 1, 1),
            "ffmpeg version 5.1.9-0+deb12u1 Copyright": (5, 1, 9),
            "ffmpeg version n7.0 Copyright": (7, 0, 0),
            "ffmpeg version N-118000-gabcdef Copyright": (99, 0, 0),
        }
        for text, want in cases.items():
            self.assertEqual(tools._version_ffmpeg(text), want, text)

    def test_magick(self):
        self.assertEqual(tools._version_magick("Version: ImageMagick 7.1.2-22 Q16-HDRI aarch64"), (7, 1, 2))
        self.assertEqual(tools._version_magick("Version: ImageMagick 6.9.11-60 Q16 x86_64"), (6, 9, 11))
        self.assertIsNone(tools._version_magick("magick: command not found"))

    def test_generic(self):
        self.assertEqual(tools._version_generic("13.55"), (13, 55))
        self.assertEqual(tools._version_generic("pdftoppm version 24.02.0"), (24, 2, 0))


class Parsing(unittest.TestCase):
    def test_size(self):
        self.assertEqual(tools.parse_size("25MB"), 25000000)
        self.assertEqual(tools.parse_size("700kb"), 700000)
        self.assertEqual(tools.parse_size("1.5G"), 1500000000)
        with self.assertRaises(tools.MediaError):
            tools.parse_size("lots")

    def test_time(self):
        self.assertEqual(tools.parse_time(12.5), 12.5)
        self.assertEqual(tools.parse_time("1:02.5"), 62.5)
        self.assertEqual(tools.parse_time("1:00:03"), 3603)
        with self.assertRaises(tools.MediaError):
            tools.parse_time("soon")

    def test_fit_box(self):
        self.assertEqual(tools.fit_box(3840, 2160, 1920, 1920), (1920, 1080))
        self.assertEqual(tools.fit_box(1080, 1920, 1920, 1920), (1080, 1920))
        self.assertEqual(tools.fit_box(641, 361, 1920, 1920), (640, 360))


class SdrFilter(unittest.TestCase):
    def setUp(self):
        self._has = tools.has_filter

    def tearDown(self):
        tools.has_filter = self._has

    def test_sdr_input_needs_nothing(self):
        self.assertEqual(tools.sdr_filter({"hdr": None}), ("", None))

    def test_zscale_path(self):
        tools.has_filter = lambda n: True
        chain, note = tools.sdr_filter({"hdr": "HLG"})
        self.assertIn("tonemap", chain)
        self.assertIn("tin=arib-std-b67", chain)

    def test_colorspace_fallback(self):
        tools.has_filter = lambda n: n == "colorspace"
        chain, note = tools.sdr_filter({"hdr": "PQ"})
        self.assertIn("colorspace=", chain)
        self.assertIn("approximately", note)


class Timeline(unittest.TestCase):
    def test_offsets(self):
        starts, total = ve.timeline([3, 4, 2.5, 3, 2], [0, 0.5, 0, 1, 0.5])
        self.assertEqual(starts, [0, 2.5, 6.5, 8.0, 10.5])
        self.assertAlmostEqual(total, 12.5)

    def test_cuts_only(self):
        starts, total = ve.timeline([1, 2, 3], [0, 0, 0])
        self.assertEqual((starts, total), ([0, 1, 3], 6))

    def test_clip_too_short_for_transitions(self):
        with self.assertRaises(ve.SpecError) as e:
            ve.timeline([3, 1, 3], [0, 0.6, 0.6])
        self.assertIn("clip 2", str(e.exception))


class Spec(unittest.TestCase):
    def test_size(self):
        self.assertEqual(ve.parse_size("vertical"), (1080, 1920))
        self.assertEqual(ve.parse_size("1281x721"), (1280, 720))
        self.assertEqual(ve.parse_size([1920, 1080]), (1920, 1080))
        with self.assertRaises(ve.SpecError):
            ve.parse_size("huge")

    def test_transition(self):
        known = {"fade", "wipeleft"}
        self.assertEqual(ve.parse_transition(None, ("fade", 0.5), "x", known), ("fade", 0.5))
        self.assertEqual(ve.parse_transition("cut", ("fade", 0.5), "x", known), (None, 0.0))
        self.assertEqual(ve.parse_transition("wipeleft", ("fade", 0.7), "x", known), ("wipeleft", 0.7))
        self.assertEqual(ve.parse_transition({"type": "fade", "duration": 1}, None, "x", known), ("fade", 1.0))
        with self.assertRaises(ve.SpecError):
            ve.parse_transition("zigzag", None, "clip 2", known)

    def test_srt(self):
        cues = ve.parse_srt("1\n00:00:01,000 --> 00:00:02,500\n<i>Hello</i>\nworld\n\n"
                            "2\n00:01:00.000 --> 00:01:01.000\nBye\n")
        self.assertEqual(cues, [(1.0, 2.5, "Hello\nworld"), (60.0, 61.0, "Bye")])

    def test_positions(self):
        self.assertEqual(ve.position_expr("br", 20), ("main_w-overlay_w-20", "main_h-overlay_h-20"))
        self.assertEqual(ve.position_expr("c", 20), ("(main_w-overlay_w)/2", "(main_h-overlay_h)/2"))
        self.assertEqual(ve.position_expr([0.25, 0.75], 0)[0], "(main_w-overlay_w)*0.25")
        with self.assertRaises(ve.SpecError):
            ve.position_expr("middle-ish", 0)

    def test_kenburns_has_no_escaped_commas(self):
        # the expressions are single-quoted in the graph, where a backslash would be kept literally
        for mode in ve.KENBURNS:
            for expr in ve.kenburns_exprs(mode, 120):
                self.assertNotIn("\\", expr)

    def test_blur_labels_are_unique(self):
        a = ve.fit_chain("blur", 1920, 1080, "black", tag="fb1")
        b = ve.fit_chain("blur", 1920, 1080, "black", tag="fb2")
        self.assertIn("[fb1_bg]", a)
        self.assertNotIn("fb1", b)

    def test_colors(self):
        self.assertEqual(ve.color("fff000", "#000000"), "#fff000")
        self.assertEqual(ve.ff_color("#00000080"), "0x000000@0.50")
        with self.assertRaises(ve.SpecError):
            ve.color("rgb(1,2,3)", "#000000")


class FitSize(unittest.TestCase):
    def test_large_budget_keeps_resolution(self):
        p = fit_size.plan(60, 100e6, 1080, 16 / 9.0, 30, True)
        self.assertEqual(p["short_side"], 1080)
        self.assertEqual(p["audio_kbps"], 128)
        self.assertFalse(p["scaled"])

    def test_small_budget_scales_down_and_drops_fps(self):
        p = fit_size.plan(60, 8e6, 1080, 16 / 9.0, 60, True)
        self.assertLess(p["short_side"], 1080)
        self.assertEqual(p["fps"], 30)
        total = (p["video_kbps"] + p["audio_kbps"]) * 1000 * 60 / 8
        self.assertLess(total, 8e6)

    def test_impossible(self):
        with self.assertRaises(tools.MediaError):
            fit_size.plan(600, 1e6, 1080, 16 / 9.0, 30, True)

    def test_never_upscales(self):
        p = fit_size.plan(10, 50e6, 360, 16 / 9.0, 30, False)
        self.assertEqual(p["short_side"], 360)
        self.assertEqual(p["audio_kbps"], 0)


class Transcribe(unittest.TestCase):
    SAMPLE = {
        "result": {"language": "en"},
        "transcription": [
            {"offsets": {"from": 0, "to": 2000}, "text": " Today we talk about pricing.",
             "tokens": [
                 {"text": "[_BEG_]", "offsets": {"from": 0, "to": 0}},
                 {"text": " Today", "offsets": {"from": 0, "to": 400}},
                 {"text": " we", "offsets": {"from": 400, "to": 600}},
                 {"text": " talk", "offsets": {"from": 600, "to": 900}},
                 {"text": " about", "offsets": {"from": 900, "to": 1200}},
                 {"text": " pr", "offsets": {"from": 1200, "to": 1400}},
                 {"text": "icing", "offsets": {"from": 1400, "to": 1800}},
                 {"text": ".", "offsets": {"from": 1800, "to": 1900}},
                 {"text": "[_TT_100]", "offsets": {"from": 2000, "to": 2000}},
             ]},
        ],
    }

    def test_words_merge_subword_tokens(self):
        segs, words, lang = transcribe.parse_whisper_json(self.SAMPLE)
        self.assertEqual(lang, "en")
        self.assertEqual(segs, [{"start": 0.0, "end": 2.0, "text": "Today we talk about pricing."}])
        self.assertEqual([w["word"] for w in words], ["Today", "we", "talk", "about", "pricing."])
        self.assertEqual((words[4]["start"], words[4]["end"]), (1.2, 1.9))

    def test_find(self):
        segs, words, _ = transcribe.parse_whisper_json(self.SAMPLE)
        hits = transcribe.find({"segments": segs, "words": words}, "Pricing")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][:2], (1.2, 1.9))
        self.assertEqual(len(transcribe.find({"segments": segs, "words": words}, "talk about")), 1)
        self.assertEqual(transcribe.find({"segments": segs, "words": words}, "refunds"), [])

    def test_srt_time(self):
        self.assertEqual(transcribe.srt_time(3723.456), "01:02:03,456")

    def test_model_choice(self):
        orig = transcribe.has_gpu
        try:
            transcribe.has_gpu = lambda: False
            have = {"small": "/m/s", "large-v3-turbo": "/m/l", "base.en": "/m/b"}
            self.assertEqual(transcribe.pick_model(None, "auto", have)[0], "small")
            transcribe.has_gpu = lambda: True
            self.assertEqual(transcribe.pick_model(None, "auto", have)[0], "large-v3-turbo")
            with self.assertRaises(tools.MediaError):
                transcribe.pick_model(None, "auto", {})
            with self.assertRaises(tools.MediaError):
                transcribe.pick_model("base.en", "es", have)
        finally:
            transcribe.has_gpu = orig


class Scrub(unittest.TestCase):
    def test_classify(self):
        tags = {"GPS:GPSLatitude": 39.1, "IFD0:Make": "Acme", "IFD0:Model": "Cam", "ExifIFD:SerialNumber": "1",
                "ExifIFD:DateTimeOriginal": "2026:07:04 14:03:22", "IFD0:Copyright": "(c)",
                "ICC_Profile:ProfileDescription": "sRGB", "GPS:GPSVersionID": "2 3 0 0",
                "QuickTime:CreateDate": "0000:00:00 00:00:00", "IFD0:Orientation": 1}
        left = scrub.classify(tags, set())
        self.assertEqual(left, ["Copyright", "DateTimeOriginal", "GPSLatitude", "Make", "Model", "SerialNumber"])
        left = scrub.classify(tags, {"date", "copyright"})
        self.assertEqual(left, ["GPSLatitude", "Make", "Model", "SerialNumber"])


class Silence(unittest.TestCase):
    def test_keep_ranges(self):
        keep = silence.keep_ranges([0.0, 2.8, 7.7, 12.0], [1.0, 4.8, 9.2, 13.0], 13.0, pad=0.1)
        self.assertEqual(keep, [(0.9, 2.9), (4.7, 7.8), (9.1, 12.1)])

    def test_open_ended_silence(self):
        self.assertEqual(silence.keep_ranges([5.0], [], 8.0, pad=0), [(0.0, 5.0)])

    def test_no_silence(self):
        self.assertEqual(silence.keep_ranges([], [], 4.0, pad=0.1), [(0.0, 4.0)])


if __name__ == "__main__":
    unittest.main()
