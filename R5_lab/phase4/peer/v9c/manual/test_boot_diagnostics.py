"""Synthetic negative and positive controls for the offline decoder."""
import io
from types import SimpleNamespace
import unittest
from osd_wait import active_tail, exchanges, tail_requests, unread_tail, PEER, AV
from power_path import wiring


def msg(seq, src, dst, op, *, read=True):
    size = 32 if src == PEER else 8
    return dict(seq=seq, src=src, dst=dst, t=seq * 100, n=size,
                read=seq * 100 + 2 if read else None, ret=seq * 100 + 9, rc=0,
                side="cp" if src == PEER else "ap",
                data=op.to_bytes(size, "little").hex() if read else "")


class DiagnosticTests(unittest.TestCase):
    queue = 0x828061d2

    def test_acked_request_is_not_a_reply(self):
        pending = [msg(1, self.queue, PEER, 0x2001)]
        pairs, unmatched = exchanges(pending)
        self.assertEqual(len(unmatched), 0)
        self.assertNotIn("reply", pairs[0])
        self.assertEqual(tail_requests(pending)[0]["seq"], 1)

    def test_wrong_queue_and_end(self):
        rows = [msg(1, self.queue, PEER, 0x2001),
                msg(2, PEER, self.queue+1, 0x7001),
                msg(3, AV, PEER, 0x2002)]
        pairs, unmatched = exchanges(rows)
        self.assertNotIn("reply", pairs[0])
        self.assertEqual(len(unmatched), 2)

    def test_duplicate_and_reuse(self):
        rows = [msg(1, self.queue, PEER, 0x2001),
                msg(2, PEER, self.queue, 0x7001),
                msg(3, PEER, self.queue, 0x7001),
                msg(4, AV, PEER, 0x2002),
                msg(5, self.queue, PEER, 0x2001),
                msg(6, PEER, self.queue, 0x7001),
                msg(7, AV, PEER, 0x2002)]
        pairs, unmatched = exchanges(rows)
        self.assertEqual([p["end"]["seq"] for p in pairs], [4, 7])
        self.assertEqual(unmatched[0]["reply"]["seq"], 3)
        self.assertEqual(pairs[0]["request_to_reply_us"], 100)
        self.assertEqual(pairs[0]["reply_to_end_us"], 200)
        self.assertEqual(tail_requests(rows), [])

    def test_interrupted_pair(self):
        rows = [msg(1, self.queue, PEER, 0x2001),
                msg(2, self.queue+1, PEER, 0x2001),
                msg(3, PEER, self.queue, 0x7001),
                msg(4, PEER, self.queue+1, 0x7001),
                msg(5, AV, PEER, 0x2002)]
        pairs, unmatched = exchanges(rows)
        self.assertEqual(pairs[0]["superseded_by"], 2)
        self.assertNotIn("reply", pairs[0])
        self.assertEqual(unmatched[0]["reply"]["seq"], 3)
        self.assertEqual(pairs[1]["reply"]["seq"], 4)

    def test_unread_packet_is_unclassified(self):
        pairs, unmatched = exchanges([msg(1, self.queue, PEER, 0x2001, read=False)])
        self.assertFalse(pairs)
        self.assertEqual(unmatched[0]["other"]["seq"], 1)

    def test_link_keeps_running_after_descriptor_stall(self):
        data = b"123 W 00\n345 edge 1\n" + 3000*b"600 disconnect\n"
        path = SimpleNamespace(open=lambda mode: io.BytesIO(data))
        self.assertEqual(active_tail(path), 345)
        ack = msg(1, self.queue, PEER, 0x2001)
        stalled = dict(msg(2, self.queue, PEER, 0x2001, read=False), ret=0)
        self.assertEqual(unread_tail([ack, stalled])["first_seq"], 2)
        self.assertIsNone(unread_tail([stalled, ack]))

    def test_factory_contacts(self):
        rows, idle = wiring()
        self.assertEqual(idle, 0x0601)
        self.assertEqual([i["key"] for i in rows if i["inactive"]], ["2", "7094", "70f2"])
        self.assertEqual([i["key"] for i in rows if i["bit"] == 2], ["1ab"])


if __name__ == "__main__":
    unittest.main()
