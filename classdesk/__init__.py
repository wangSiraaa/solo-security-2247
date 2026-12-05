"""课务台：独立于复核台的跟读课排课、换机与断点续课演练。

The class desk owns its own state (班号、设备可用时间、已提交题目、本人改约)
under ``class-desk/`` and never writes into the review desk's ledger.  It
reuses the review desk only for read-only primitives (hashing, probes and
publisher-seal verification).
"""
