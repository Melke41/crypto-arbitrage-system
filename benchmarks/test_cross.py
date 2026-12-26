import tempfile
import unittest

from run import native_scan, python_scan


class TestScanner(unittest.TestCase):
    def test_decisions(self):
        # SOL price in cents, quantity in hundred-millionths. Both sides need 10 SOL.
        def book(t, venue, bid, ask, size=10**9):
            return (t, 4 + venue, ((bid, size),), ((ask, size),))

        events = [
            book(0, 0, 9999, 10000),
            book(250, 1, 10036, 10037),  # fresh at exactly 250 ms
            book(251, 1, 10036, 10037),
            book(252, 0, 9999, 10000),  # same trade from the other update direction
            book(253, 1, 10035, 10036),  # positive but below 15 bp net
            book(254, 1, 10020, 10021),
            book(255, 1, 10000, 10001),
            book(256, 1, 10100, 10101, 1),
            (257, 5, ((10100, 10**8), (9900, 10**9)), ((10101, 10**9),)),
        ]
        expected = bytearray([0, 6, 0, 6, 5, 4, 1, 2, 3])
        with tempfile.TemporaryDirectory() as tmp:
            run = native_scan(tmp, events)
            py = bytearray(len(events))
            cpp = bytearray(len(events))
            python_scan(events, 10, py)
            run(10, cpp)
            self.assertEqual(py, expected)
            self.assertEqual(cpp, expected)


if __name__ == "__main__":
    unittest.main()
