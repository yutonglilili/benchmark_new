import unittest

from capx.utils.response_parser import extract_code, parse_multi_turn_decision


class ResponseParserTests(unittest.TestCase):
    def test_finish_requires_explicit_decision(self):
        self.assertEqual(parse_multi_turn_decision(" FINISH\n")[0], "finish")
        for text in ("", None, "not FINISH", "print('FINISH')", "```python\nx=1\n```"):
            self.assertEqual(parse_multi_turn_decision(text)[0], "regenerate")

    def test_only_strip_leading_marker(self):
        for prefix in ("REGENERATE\n", "", "regenerate: "):
            self.assertEqual(parse_multi_turn_decision(prefix + "print('REGENERATE')"),
                             ("regenerate", "print('REGENERATE')"))

    def test_fences(self):
        self.assertEqual(extract_code("Intro\n```python\n```python\nx=1\n```\n```"), ["x=1"])
        self.assertEqual(extract_code("```py\nx=1\n```\nThen\n```python\ny=2\n```"), ["x=1", "y=2"])
        self.assertEqual(extract_code("x=1\n```"), ["x=1"])

    def test_transport_noise(self):
        for suffix in ("</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>", "</br>\n```\nprose", "</output>"):
            self.assertEqual(extract_code("print(1)" + suffix), ["print(1)"])
        self.assertEqual(extract_code("print('</output>')"), ["print('</output>')"])

    def test_corrected_restart(self):
        body = "\nprint(1)" * 5
        self.assertEqual(extract_code("x=1" + body + "x=2" + body), ["x=2" + body])
