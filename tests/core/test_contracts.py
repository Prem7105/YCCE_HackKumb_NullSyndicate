import unittest

from contracts import SERVER, parse_client, validate_mic


class ContractTests(unittest.TestCase):
    def test_starter_messages(self):
        self.assertEqual(parse_client('{"event":"speech_start","turn":1}').turn, 1)
        self.assertEqual(parse_client('{"event":"language","value":"mr-IN"}').value, "mr-IN")
        self.assertEqual(SERVER.validate_python({"kind": "pcm", "turn": 1, "audio": "AAA="}).audio, "AAA=")
        self.assertEqual(SERVER.validate_python({"kind": "ack"}).event, "terms")

    def test_invalid_messages(self):
        for payload in (
            '{"event":"speech_start","turn":0}', '{"event":"speech_end","turn":true}',
            '{"event":"language","value":"garbage"}', '{"event":"terms","terms":[78]}',
            '{"event":"playback.complete","turn":1,"clause":1,"frame":0}',
            '{"event":"speech_start","turn":1,"offset":4096}', " " * 16385,
        ):
            with self.subTest(payload=payload[:100]), self.assertRaises(ValueError):
                parse_client(payload)
        for data in (b"", b"x", bytes(32002)):
            with self.assertRaises(ValueError):
                validate_mic(data)

    def test_terms(self):
        self.assertEqual(parse_client('{"event":"terms","terms":[" BFS ","bfs"," "]}').terms, ["BFS"])
        with self.assertRaises(ValueError):
            SERVER.validate_python({"kind": "ack", "terms": ["x" * 65]})
        with self.assertRaises(ValueError):
            SERVER.validate_python({"kind": "ack", "terms": [str(n) for n in range(51)]})

    def test_receipts_and_scene(self):
        receipt = parse_client('{"event":"playback.start","session":"s","turn":2,"clause":1,"frame":320}')
        self.assertEqual(receipt.offset, 0)
        event = {"kind": "visual", "session": "s", "turn": 2, "clause": 1}
        scene = {"type": "array", "values": [1, 2], "title": "mid", "low": 0, "mid": 0, "high": 1}
        self.assertEqual(SERVER.validate_python({**event, "scene": scene}).scene.mid, 0)
        with self.assertRaises(ValueError):
            SERVER.validate_python({**event, "scene": {**scene, "mid": 2}})
